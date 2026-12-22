"""Lọc và xếp hạng kết quả tìm kiếm. DB chỉ lọc thô ra ảnh có ít nhất một từ (db.search_sql), còn lại làm ở đây nên
SQLite và Postgres cho cùng một thứ tự.

Câu tìm được tách thành các ý (semantic.Table.units): "con mèo đang ngủ" -> "mèo" + "ngủ".
- Khớp chặt: ý nào cũng có trong ảnh, đúng dấu, đủ từ, các từ của một ý nằm liền nhau ("cố lên" không khớp "cố ... lên").
- Khớp lỏng: đủ các từ nhưng nằm rải rác, sai dấu, hoặc mới gõ nửa từ. Chỉ dùng khi có quá ít ảnh khớp chặt, xếp phía dưới.

Điểm một ảnh = chỗ khớp tốt nhất + một phần nhỏ của những chỗ khớp khác. Mỗi chỗ khớp tính theo:
- Khớp ở đâu: cảm xúc, tiêu đề, từ khóa nói đúng nghĩa ảnh hơn là chữ nhắc thoáng qua trong mô tả (WEIGHTS).
- Khớp gọn hay lẫn trong cụm dài: gõ "buồn" thì tag "buồn" hơn "buồn ngủ".
- Từ khóa đứng đầu danh sách hơn từ khóa cuối, vì người gắn tag xếp nghĩa mạnh nhất lên trước.
- Đúng dấu hơn sai dấu (chỉ xét khi người tìm có gõ dấu), đúng cả từ hơn mới khớp phần đầu của từ.
- Các từ nằm liền cụm hơn nằm rời nhau.
- Từ nằm trong từ ghép khác nghĩa bị hạ điểm: "buồn ngủ", "buồn cười" không phải là "buồn" (theo bảng app/meanings.py).
"""

from functools import lru_cache

from . import semantic  # chỉ dùng bảng nghĩa, không nạp model
from .db import fold, words

WEIGHTS = {"user_tags": 1.05, "emotions": 1.0, "title": 1.0, "keywords_vi": 0.95, "ocr_text": 0.9, "template": 0.9,
           "characters": 0.85, "keywords_en": 0.8, "category": 0.5, "use_cases": 0.4, "description": 0.35}
TEXTS = {"title", "ocr_text", "use_cases", "description"}  # câu văn; các trường còn lại là tag ngắn
LAST_KEYWORD = 0.8      # từ khóa cuối danh sách còn chừng này so với từ khóa đầu
WRONG_TONE = 0.35       # "cho" hoặc "chờ" khi người dùng gõ "chó"
PREFIX = 0.6            # gõ "dead" khớp "deadline"
OTHER_MEANING = 0.4     # "buồn" trong "buồn ngủ"
SCATTERED = 0.85        # các ý khớp ở nhiều chỗ khác nhau thay vì liền cụm
LOOSE = 0.3             # khớp lỏng
EXTRA = 0.12            # phần cộng thêm từ mỗi trường khác cũng khớp
MEANING_BOOST = 0.15    # ảnh khớp chữ mà cũng đúng nghĩa thì được cộng thêm
MEANING_ONLY = 0.8      # ảnh chỉ gần nghĩa: đứng dưới ảnh có tag đúng chữ, trên ảnh chỉ nhắc thoáng qua
MISSING = 0.45          # ảnh thiếu một ý trong câu tìm, chỉ thêm vào khi có quá ít ảnh đủ ý
FEW = 8                 # dưới ngần này ảnh là quá ít

_fold = lru_cache(maxsize=16384)(fold)


class Query:
    def __init__(self, q: str):
        self.words = words(q)
        self.folded = tuple(map(_fold, self.words))
        self.toned = self.words != self.folded
        self.table = semantic.table()
        self.units = self.table.units(self.words)      # [(cụm, nhóm nghĩa)]
        self.seen: dict[str, tuple[float, ...] | None] = {}

    def compound(self, part: tuple, tokens: tuple, at: int) -> float:
        """Hạ điểm nếu cụm part khớp ở tokens[at:] chỉ là một mẩu của cụm dài hơn thuộc nhóm nghĩa khác hẳn."""
        terms, n = self.table.terms, len(part)
        mine = terms.get(part)
        if not mine:
            return 1.0
        related = self.table.related(mine)
        for size in range(n + 1, self.table.max_len + 1):
            for a in range(max(0, at + n - size), min(at, len(tokens) - size) + 1):
                other = terms.get(tokens[a:a + size])
                if other and not other & related:
                    return OTHER_MEANING if mine.isdisjoint(semantic.SUBJECTS) else 0.0  # "cơm chó" không phải ảnh chó
        return 1.0

    def hits(self, token: str) -> dict[str, float]:
        """{từ trong câu tìm: mức khớp với token}, chỉ gồm từ có khớp. Nhớ lại trong một lượt tìm vì các ảnh dùng chung nhiều từ."""
        if token not in self.seen:
            self.seen[token] = {w: h for w, f in zip(self.words, self.folded) if (h := self.word(w, f, token))}
        return self.seen[token]

    def word(self, want: str, folded: str, token: str) -> float:
        f = _fold(token)
        if f == folded:
            return 1.0 if not self.toned or token == want else WRONG_TONE
        if len(folded) >= 3 and f.startswith(folded):  # cùng quy tắc với db.search_sql
            return PREFIX * (1.0 if not self.toned or token.startswith(want) else WRONG_TONE)
        return 0.0


def _phrase(q: Query, tokens: tuple, hits: list, part: tuple, strict: bool) -> float:
    """Độ khớp của cụm part khi các từ nằm liền nhau trong tokens. hits[k] = q.hits(tokens[k])."""
    best, n = 0.0, len(part)
    for at in range(len(tokens) - n + 1):
        hit = 1.0
        for i in range(n):
            hit = min(hit, hits[at + i].get(part[i], 0.0))
            if hit < 1 and strict or not hit:
                break
        else:
            if hit > best:
                best = max(best, hit * q.compound(part, tokens, at))
    return best


def _tightness(field: str, matched: int, length: int) -> float:
    if field in TEXTS:  # câu dài hay ngắn không quan trọng, khớp càng nhiều từ liền nhau càng chắc
        return 0.6 + 0.1 * min(matched, 4)
    return 0.3 + 0.7 * matched / length


def _items(q: Query, meme: dict) -> list[tuple]:
    """Các dòng chữ của ảnh có dính ít nhất một từ trong câu tìm: (trường, độ nặng, tokens, hits)."""
    out = []
    for field, weight in WEIGHTS.items():
        value = meme.get(field) or []
        items = [value] if isinstance(value, str) else value
        for pos, item in enumerate(items):
            tokens = words(item)
            hits = [q.hits(t) for t in tokens]
            if any(hits):
                w = weight
                if field in ("keywords_vi", "keywords_en"):
                    w *= 1 - (1 - LAST_KEYWORD) * pos / len(items)
                out.append((field, w, tokens, hits))
    return out


def _find(q: Query, items: list[tuple], part: tuple, strict: bool) -> float:
    """Điểm của cụm part trong cả ảnh: chỗ khớp tốt nhất + một phần nhỏ từ các trường khác."""
    fields: dict[str, float] = {}
    for field, w, tokens, hits in items:
        if hit := _phrase(q, tokens, hits, part, strict):
            fields[field] = max(fields.get(field, 0.0), w * hit * _tightness(field, len(part), len(tokens)))
    ranked = sorted(fields.values(), reverse=True)
    return ranked[0] + EXTRA * sum(ranked[1:]) if ranked else 0.0


def literal(q: Query, meme: dict) -> tuple[float, list[float], float]:
    """(điểm khớp cả câu liền nhau, điểm khớp chặt của từng ý, điểm khớp lỏng), 0 = không khớp. meme: dict từ db.row_to_dict."""
    items = _items(q, meme)
    if not items:
        return 0.0, [0.0] * len(q.units), 0.0
    whole = _find(q, items, q.words, True)
    parts = [whole if u == q.words else _find(q, items, u, True) for u, _ in q.units]
    if whole or all(parts):
        return whole, parts, 0.0
    singles = [_find(q, items, (w,), False) for u, _ in q.units for w in u]
    if not all(singles):
        return 0.0, parts, 0.0
    return 0.0, parts, LOOSE * max(_find(q, items, q.words, False), SCATTERED * sum(singles) / len(singles))


def _average(q: Query, parts: list[float]) -> float:
    """Con vật chỉ cần có hay không: ảnh có nhiều chữ "mèo" không phải là hợp với "mèo khóc" hơn."""
    rest = [p for p, (_, g) in zip(parts, q.units) if g.isdisjoint(semantic.SUBJECTS)] or parts
    return sum(rest) / len(rest) * (SCATTERED if len(parts) > 1 else 1.0)


def search(q: str, memes: list[dict], smart: bool = False, guess=None, everything=None) -> list[dict]:
    """Lọc và sắp memes từ hợp nhất đến kém nhất, bằng điểm thì ảnh mới trước.
    Ảnh gần nghĩa (kèm "near" = các tag gần nghĩa) được thêm khi smart, hoặc khi tìm thường ra quá ít ảnh. Chữ và nghĩa được
    xét theo từng ý: "chó cười" ra ảnh Doge (chó theo nghĩa) cười gượng (cười theo chữ).
    guess: hàm đoán nhóm nghĩa cho từ lạ, chỉ truyền khi smart vì phải chạy model.
    everything: hàm lấy cả kho, chỉ gọi khi memes mới là ảnh đã lọc thô mà có quá ít ảnh khớp chặt."""
    query = Query(q)
    if not query.words:
        return []
    texts = [literal(query, m) for m in memes]
    exact = sum(bool(whole or all(parts)) for whole, parts, _ in texts)
    use_meaning = smart or exact < FEW
    if use_meaning and everything:
        return search(q, everything(), smart, guess)
    guessed = guess(" ".join(query.words)) if guess and not any(g for _, g in query.units) else set()
    full, partial = [], []
    for m, (whole, parts, loose) in zip(memes, texts):
        near: dict[str, float] = {}
        strict = bool(whole or all(parts))
        total = max(whole, _average(query, parts) if all(parts) else 0.0)
        if use_meaning:
            mixed, best = [], 0.0
            for part, (_, groups) in zip(parts, query.units):
                sense, tags = semantic.meaning(groups, m) if groups else (0.0, {})
                mixed.append(part + MEANING_BOOST * sense if part >= MEANING_ONLY * sense - MEANING_BOOST * sense
                             else MEANING_ONLY * sense)
                if groups.isdisjoint(semantic.SUBJECTS):
                    near |= tags
            if guessed:
                sense, near = semantic.meaning(guessed, m)
                best = MEANING_ONLY * sense
            if all(mixed):
                total = max(total + (MEANING_BOOST if total else 0) * min(mixed), _average(query, mixed))
            elif not total and _worth(query, mixed):
                partial.append((MISSING * _average(query, mixed), m, near))
            total = max(total, best, loose if exact < FEW else 0.0)
        if total:
            full.append((total, m, {} if strict else near))
    if len(full) < FEW:
        full += sorted(partial, key=lambda x: -x[0])[:FEW]
    full.sort(key=lambda x: (-x[0], -x[1]["id"]))
    return [m | {"near": sorted(near, key=lambda k: -near[k])[:3]} if near else m for _, m, near in full]


def _worth(q: Query, mixed: list[float]) -> bool:
    """Ảnh thiếu ý có đáng hiện không: chỉ được thiếu một ý, và câu có con vật thì ý đó phải là con vật."""
    lost = [g for p, (_, g) in zip(mixed, q.units) if not p]
    if len(lost) != 1:
        return False
    animals = any(not g.isdisjoint(semantic.SUBJECTS) for _, g in q.units)
    return not lost[0].isdisjoint(semantic.SUBJECTS) if animals else len(mixed) > 1
