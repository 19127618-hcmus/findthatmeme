"""Xếp hạng kết quả tìm kiếm. DB chỉ lọc ra ảnh có đủ các từ (db.search_sql), điểm được chấm ở đây nên
SQLite và Postgres cho cùng một thứ tự.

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
SCATTERED = 0.85        # các từ khớp ở nhiều chỗ khác nhau thay vì liền cụm
EXTRA = 0.12            # phần cộng thêm từ mỗi trường khác cũng khớp
MEANING_BOOST = 0.15    # tìm nâng cao: ảnh khớp chữ mà cũng đúng nghĩa thì được cộng thêm
MEANING_ONLY = 0.8      # tìm nâng cao: ảnh chỉ gần nghĩa, đứng dưới ảnh có tag đúng chữ, trên ảnh chỉ nhắc thoáng qua

_fold = lru_cache(maxsize=16384)(fold)


class Query:
    def __init__(self, q: str):
        self.words = words(q)
        self.folded = tuple(map(_fold, self.words))
        self.toned = self.words != self.folded
        self.table = semantic.table()

    def compound(self, start: int, n: int, tokens: tuple, at: int) -> float:
        """Hạ điểm nếu n từ khớp ở tokens[at:] chỉ là một mẩu của cụm dài hơn thuộc nhóm nghĩa khác."""
        terms = self.table.terms
        mine = terms.get(self.words[start:start + n])
        if not mine:
            return 1.0
        for size in range(n + 1, self.table.max_len + 1):
            for a in range(max(0, at + n - size), min(at, len(tokens) - size) + 1):
                other = terms.get(tokens[a:a + size])
                if other and not other & mine:
                    return OTHER_MEANING
        return 1.0

    def word(self, i: int, token: str) -> float:
        """Từ thứ i của câu tìm khớp token này tới mức nào (0 = không khớp)."""
        f, want = _fold(token), self.folded[i]
        if f == want:
            return 1.0 if not self.toned or token == self.words[i] else WRONG_TONE
        if len(want) >= 3 and f.startswith(want):  # cùng quy tắc với db.search_sql
            return PREFIX * (1.0 if not self.toned or token.startswith(self.words[i]) else WRONG_TONE)
        return 0.0


def _phrase(q: Query, tokens: tuple, start: int, n: int) -> float:
    """Độ khớp của n từ trong câu tìm, tính từ từ thứ start, khi chúng nằm liền nhau trong tokens."""
    best = 0.0
    for at in range(len(tokens) - n + 1):
        hit = min(q.word(start + i, tokens[at + i]) for i in range(n))
        if hit > best:
            best = max(best, hit * q.compound(start, n, tokens, at))
    return best


def _tightness(field: str, matched: int, length: int) -> float:
    if field in TEXTS:  # câu dài hay ngắn không quan trọng, khớp càng nhiều từ liền nhau càng chắc
        return 0.6 + 0.1 * min(matched, 4)
    return 0.3 + 0.7 * matched / length


def score(q: Query, meme: dict) -> float:
    """Điểm khớp chữ (0 = không khớp). meme: dict từ db.row_to_dict."""
    n = len(q.words)
    if not n:
        return 0.0
    phrase: dict[str, float] = {}   # trường -> điểm khớp liền cụm
    single = [0.0] * n              # từ -> điểm khớp tốt nhất ở bất kỳ đâu
    for field, weight in WEIGHTS.items():
        value = meme.get(field) or []
        items = [value] if isinstance(value, str) else value
        for pos, item in enumerate(items):
            tokens = words(item)
            if not tokens:
                continue
            w = weight
            if field in ("keywords_vi", "keywords_en"):
                w *= 1 - (1 - LAST_KEYWORD) * pos / len(items)
            if hit := _phrase(q, tokens, 0, n):
                phrase[field] = max(phrase.get(field, 0.0), w * hit * _tightness(field, n, len(tokens)))
            if n > 1:
                near = w * _tightness(field, 1, len(tokens))
                for i in range(n):
                    single[i] = max(single[i], near * _phrase(q, tokens, i, 1))
    ranked = sorted(phrase.values(), reverse=True)
    whole = ranked[0] + EXTRA * sum(ranked[1:]) if ranked else 0.0
    return max(whole, SCATTERED * sum(single) / n)


def order(q: str, memes: list[dict], meaning: dict[int, float] | None = None) -> list[dict]:
    """Sắp memes từ hợp nhất đến kém nhất, bằng điểm thì ảnh mới trước.
    meaning (tìm nâng cao): {id: độ gần nghĩa 0..1}; ảnh không khớp chữ chỉ được tính điểm nghĩa."""
    query, meaning = Query(q), meaning or {}

    def total(m: dict) -> float:
        text, sense = score(query, m), meaning.get(m["id"], 0.0)
        return max(text + MEANING_BOOST * sense, MEANING_ONLY * sense)

    return sorted(memes, key=lambda m: (-total(m), -m["id"]))
