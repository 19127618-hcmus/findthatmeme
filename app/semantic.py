"""Tìm nâng cao: tìm theo nghĩa. Tìm thường chỉ dùng bảng nghĩa (table) để xếp hạng, không chạy model.

1. Câu tìm được tách thành các cụm có trong bảng nhóm nghĩa (app/meanings.py).
2. Không cụm nào có trong bảng thì model nhỏ (app/model, chạy ngay trên máy chủ) đoán nhóm gần nhất.
3. Tag của từng ảnh cũng được tách theo bảng đó; ảnh có tag cùng nhóm hoặc nhóm lân cận là ảnh gần nghĩa.
Không lưu gì trong DB, nên ảnh vừa `save` hoặc vừa sửa tag là tìm được ngay.
"""

from functools import lru_cache

from . import meanings
from .db import fold, words

SAME, NEIGHBOR = 1.0, 0.5   # tag cùng nhóm / tag ở nhóm lân cận với câu tìm
PARTIAL = 0.8               # tag chỉ chứa cụm đó ("mèo buồn" chứa "buồn")
STRONG = 1.1                # tag cảm xúc và tag admin gắn nói rõ nghĩa hơn từ khóa thường
MIN_TAGS = 2                # ảnh chỉ dính nhóm lân cận qua từ khóa thường thì phải có ít nhất ngần này tag, một tag lẻ dễ là vô can
# Từ đệm trong câu tìm, bỏ qua được
FILLER = set("quá lắm vãi vl rất thật đang bị là và khi của con cái mặt vẻ kiểu ảnh hình meme cảm thấy một người này đó nhé à ạ".split())


class Table:
    def __init__(self, text: str = meanings.GROUPS, ignore: str = meanings.IGNORE):
        self.terms: dict[tuple, set[str]] = {}      # cụm -> các nhóm
        self.near: dict[str, set[str]] = {}         # nhóm -> nhóm lân cận
        for line in text.strip().splitlines():
            head, _, body = line.partition(":")
            name, _, near = head.partition("~")
            name = name.strip()
            self.near.setdefault(name, set())
            for other in filter(None, map(str.strip, near.split(","))):
                self.near[name].add(other)
                self.near.setdefault(other, set()).add(name)
            for term in [name, *body.split(",")]:
                if words(term):
                    self.terms.setdefault(words(term), set()).add(name)
        for term in ignore.replace("\n", " ").split(","):
            self.terms.setdefault(words(term), set())
        self.max_len = max(map(len, self.terms))
        self.folded: dict[tuple, set[str]] = {}     # cho câu tìm gõ không dấu
        for term, groups in self.terms.items():
            self.folded.setdefault(tuple(fold(" ".join(term)).split()), set()).update(groups)

    def split(self, toks: tuple, terms: dict | None = None) -> tuple[list[tuple[tuple, set[str]]], list[str]]:
        """Tách theo cụm dài nhất trước. Trả về ([(cụm, nhóm)], [từ không có trong bảng])."""
        terms = self.terms if terms is None else terms
        found, rest, i = [], [], 0
        while i < len(toks):
            for n in range(min(self.max_len, len(toks) - i), 0, -1):
                if toks[i:i + n] in terms:
                    found.append((toks[i:i + n], terms[toks[i:i + n]]))
                    i += n
                    break
            else:
                rest.append(toks[i])
                i += 1
        return found, rest

    @lru_cache(maxsize=8192)
    def tag(self, tag: str) -> dict[str, float]:
        """Các nhóm nghĩa của một tag, kèm độ chắc."""
        toks = words(tag)
        return {g: 1.0 if len(term) == len(toks) else PARTIAL
                for term, groups in self.split(toks)[0] for g in groups}

    def expand(self, groups) -> dict[str, float]:
        out = {n: NEIGHBOR for g in groups for n in self.near[g]}
        return out | {g: SAME for g in groups}


@lru_cache(maxsize=1)
def table() -> Table:
    return Table()


def understand(q: str, guess=None) -> tuple[list[dict[str, float]], list[str]]:
    """Câu tìm -> (mỗi ý là {nhóm: trọng số}, các từ còn lại phải khớp chữ)."""
    t, toks = table(), words(q)
    found, rest = t.split(toks)
    if not any(g for _, g in found) and " ".join(toks) == fold(q):  # gõ không dấu
        found, rest = t.split(toks, t.folded)
    ideas = [t.expand(g) for _, g in found if g]
    rest = [w for w in rest if w not in FILLER]
    if not ideas and toks and guess:
        groups = guess(" ".join(toks))
        if groups:
            return [t.expand(groups)], []
    return ideas, rest


def rank(q: str, memes: list[dict], guess=None) -> dict[int, tuple[list[str], float]]:
    """{id: (các tag gần nghĩa, độ gần 0..1)}, app/ranking.py dùng để xếp hạng. memes: dict có id, emotions, keywords_vi, user_tags."""
    ideas, rest = understand(q, guess)
    if not ideas:
        return {}
    t, out = table(), []
    for m in memes:
        tags = {k: 1.0 for k in m["keywords_vi"]} | {k: STRONG for k in m["emotions"] + m["user_tags"]}
        total, hit, near = 0.0, 0, {}
        for idea in ideas:
            scores = {k: s for k, w in tags.items()
                      if (s := w * max((idea.get(g, 0) * sure for g, sure in t.tag(k).items()), default=0))}
            if scores and (max(scores.values()) >= NEIGHBOR * STRONG or len(scores) >= MIN_TAGS):
                hit += 1
                total += max(scores.values()) + 0.1 * min(sum(scores.values()), 5)
                near |= {k: max(s, near.get(k, 0)) for k, s in scores.items()}
        if hit:
            text = set(fold(" ".join(tags)).split())
            hit += sum(fold(w) in text for w in rest)
            out.append((hit, total, m["id"], sorted(near, key=lambda k: -near[k])[:3]))
    # Ưu tiên ảnh khớp đủ mọi ý ("mèo lo lắng"); không ảnh nào đủ thì lấy ảnh khớp được nhiều ý nhất
    best = max((h for h, *_ in out), default=0)
    top = len(ideas) * (STRONG + 0.5)  # điểm cao nhất có thể
    return {i: (near, min(s / top, 1.0)) for h, s, i, near in out if h == best}
