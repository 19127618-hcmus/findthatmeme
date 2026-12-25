"""Bảng nghĩa: phần "gần nghĩa" do người soạn của tìm kiếm hybrid, đi cùng vector (app/vectors.py) và khớp chữ (app/ranking.py).

1. Câu tìm được tách thành các cụm có trong bảng nhóm nghĩa (app/meanings.py).
2. Tag, tiêu đề, nhân vật của từng ảnh cũng được tách theo bảng đó; ảnh cùng nhóm hoặc nhóm lân cận là ảnh gần nghĩa.
Bảng hiểu tiếng lóng tốt hơn model; từ không có trong bảng thì vector lo. Không lưu gì trong DB nên sửa bảng là có hiệu lực ngay.
"""

from functools import lru_cache

from . import meanings, tagger
from .db import fold, words

SAME, NEIGHBOR = 1.0, 0.5   # tag cùng nhóm / tag ở nhóm lân cận với câu tìm
PARTIAL = 0.8               # tag chỉ chứa cụm đó ("mèo buồn" chứa "buồn")
STRONG = 1.1                # tag nói rõ nghĩa hơn từ khóa thường
IN_TITLE = 0.9              # tiêu đề và nhân vật: nhờ đó "mèo giận" hiểu được ảnh chỉ nhắc mèo ở tiêu đề
SUBJECTS = {"mèo", "chó"}   # nhóm chỉ con vật trong ảnh, không phải cảm xúc hay tình huống
MIN_TAGS = 2                # ảnh chỉ dính nhóm lân cận qua từ khóa thường thì phải có ít nhất ngần này tag, một tag lẻ dễ là vô can
# Từ đệm trong câu tìm, bỏ qua được
FILLER = set("quá lắm vãi vl rất thật đang bị là và khi của con cái mặt vẻ kiểu ảnh hình meme cảm thấy một người này đó nhé à ạ "
             "rồi nha nhỉ nè thôi vậy luôn ơi cứ".split())

LIGHTEST = 0.7              # tag trọng số 0 còn chừng này điểm, trọng số 10 được trọn điểm
UNTAGGED = 0.9              # từ khóa thuộc một tag mà ảnh không được gắn


def strength(weight: int) -> float:
    """Trọng số 1..10 của tag -> phần điểm tìm kiếm được giữ lại."""
    return LIGHTEST + (1 - LIGHTEST) * weight / tagger.MAX_WEIGHT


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
        self.plain = {t: g for t, g in self.folded.items() if len(t) > 1} | self.terms
        self.members: dict[str, set[tuple]] = {}    # nhóm -> các cụm đã bỏ dấu
        for term, groups in self.folded.items():
            for g in groups:
                self.members.setdefault(g, set()).add(term)
        self.covers: dict[str, list[str]] = {}      # nhóm -> các tag gom nhóm đó
        for name, (_, covered) in tagger.TAGS.items():
            for g in map(str.strip, covered.split(",")):
                self.covers.setdefault(g, []).append(name)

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

    def units(self, toks: tuple) -> list[tuple[tuple, set[str]]]:
        """Câu tìm -> [(cụm, nhóm nghĩa)], bỏ từ đệm. Từ không có trong bảng thành một ý riêng với nhóm rỗng.
        "con mèo đang ngủ" -> mèo, ngủ; "ngại quá" -> ngại; nhưng "bị đánh" giữ nguyên vì khác nghĩa với "đánh"."""
        terms = self.terms
        if fold(" ".join(toks)) == " ".join(toks):  # gõ không dấu; "khoe rang" là "khoe răng" dù "khoe" tự nó đã có nghĩa
            terms = self.plain if any(g for _, g in self.split(toks)[0]) else self.folded
        out, i = [], 0
        while i < len(toks):
            for n in range(min(self.max_len, len(toks) - i), 0, -1):
                # "chó cười" có sẵn trong bảng như một cách cười, nhưng ở câu tìm thì "chó" là một ý riêng
                apart = n > 1 and not terms.get(toks[i:i + 1], set()).isdisjoint(SUBJECTS) and terms.get(toks[i + 1:i + n])
                if toks[i:i + n] in terms and not apart:
                    break
            term = toks[i:i + n]
            groups = terms.get(term, set())
            short = tuple(w for w in term if w not in FILLER or w == "bị" and n > 1)
            if short and groups and groups <= terms.get(short, set()):
                term = short
            if groups or short:
                out.append((term, groups))
            i += n
        return out or [((w,), set()) for w in toks]

    def related(self, mine: set[str]) -> set[str]:
        return mine.union(*(self.near[g] for g in mine))

    def synonyms(self, toks: tuple) -> set[tuple]:
        """Các cụm (đã bỏ dấu) cùng nhóm hoặc nhóm lân cận với câu tìm, để DB lọc thô khỏi bỏ sót ảnh chỉ mang từ đồng nghĩa."""
        groups = set().union(*(g for _, g in self.units(toks)))
        return set().union(*(self.members.get(g, ()) for g in self.related(groups)))

    def tags_near(self, toks: tuple) -> list[str]:
        """Các tag cùng nghĩa hoặc gần nghĩa với câu tìm."""
        near = self.related(set().union(*(g for _, g in self.units(toks))))
        return [t for t in tagger.TAGS if not near.isdisjoint(self.tag(t))]

    def expand(self, groups) -> dict[str, float]:
        out = {n: NEIGHBOR for g in groups for n in self.near[g]}
        return out | {g: SAME for g in groups}


@lru_cache(maxsize=16384)
def covering(keyword: str) -> tuple[str, ...]:
    """Các tag mà từ khóa này thuộc về: "tủi thân" -> buồn."""
    return tuple({t for g in table().tag(keyword) for t in table().covers.get(g, ())})


def keyword_strength(m: dict, keyword: str) -> float:
    """Từ khóa nặng theo tag bao nó: "tủi thân" ở ảnh có buồn 9 đứng trên ở ảnh chỉ buồn 3. Từ không thuộc tag nào thì trọn điểm."""
    if not (tags := covering(keyword)):
        return 1.0
    return max((strength(m["tags"][t]) for t in tags if t in m["tags"]), default=UNTAGGED)


@lru_cache(maxsize=1)
def table() -> Table:
    return Table()


def meaning(groups: set[str], m: dict) -> tuple[float, dict[str, float]]:
    """(độ gần nghĩa 0..1, {tag: điểm}) giữa một ý trong câu tìm và ảnh m (dict từ db.row_to_dict)."""
    t = table()
    idea = t.expand(groups)
    texts = {k: IN_TITLE for k in [m["title"] or "", *m["characters"]] if k}
    tags = {k: keyword_strength(m, k) for k in m["keywords_vi"]} | {k: STRONG * strength(w) for k, w in m["tags"].items()}
    scores = {k: s for k, w in (texts | tags).items()
              if (s := w * max((idea.get(g, 0) * sure for g, sure in t.tag(k).items()), default=0))}
    if not scores or max(scores.values()) < NEIGHBOR * STRONG and len(scores) < MIN_TAGS:
        return 0.0, {}
    total = max(scores.values()) + 0.1 * min(sum(scores.values()), 5)
    return min(total / (STRONG + 0.5), 1.0), {k: v for k, v in scores.items() if k in tags}
