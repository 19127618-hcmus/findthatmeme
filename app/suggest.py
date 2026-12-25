"""Danh sách từ khóa công khai cho extension Chrome bản 1.0, bản mới tìm qua /api/memes. Bản 1.0 tải /suggest.json về rồi tự dò chữ người dùng đang gõ ngay trên máy,
nên nội dung tin nhắn không bao giờ gửi lên máy chủ. Phần dò và chấm điểm nằm trong extension bản đó."""

from . import ranking, semantic, storage
from .db import words

# Từ quá thường gặp trong câu chat, đứng một mình thì không gợi ý gì
COMMON = set("tôi tao mày mình bạn anh em chị cậu tớ nó họ ai có không được đi cho với mà thì cũng đã sẽ làm gì nào sao đâu lại ra vào lên xuống "
             "về ở từ trong ngoài trên dưới nếu vì nên hay hoặc như những các mọi mỗi hôm nay mai qua giờ lúc nữa còn chỉ đến tới biết nói "
             "thấy muốn phải cần xong rồi để người nhà việc hai ba bốn năm to nhỏ tay chân mắt miệng tom the a an of to in is it i you me my".split())


def _weights(m: dict) -> dict[tuple, float]:
    """{cụm từ: độ nặng} của một ảnh, từ khóa đứng trước nặng hơn giống app/ranking.py."""
    out: dict[tuple, float] = {}
    for field in ("tags", "keywords_vi", "keywords_en"):
        items = m[field]
        for pos, tag in enumerate(items):
            w = min(ranking.WEIGHTS[field], 1.0)
            if field == "tags":
                w *= semantic.strength(items[tag])
            else:
                w *= 1 - (1 - ranking.LAST_KEYWORD) * pos / len(items)
            if key := words(tag):
                out[key] = max(out.get(key, 0.0), w)
    return out


def _groups(m: dict, weights: dict[tuple, float]) -> dict[str, float]:
    """{nhóm nghĩa: độ chắc}. Ảnh có con gì thì xem ở tiêu đề, nhân vật và tag gọi thẳng tên con đó; biệt danh trong tag dễ mang nghĩa khác
    ("hoàng thượng" là mèo, nhưng ở ảnh phim cung đấu là vua)."""
    table, out = semantic.table(), {}
    for tag, w in weights.items():
        for g, sure in table.tag(" ".join(tag)).items():
            if g in semantic.SUBJECTS and g not in tag:
                continue
            out[g] = max(out.get(g, 0.0), w * sure)
    for text in [m["title"] or "", *m["characters"]]:
        for g in table.tag(text):
            if g in semantic.SUBJECTS:
                out[g] = max(out.get(g, 0.0), semantic.IN_TITLE)
    return out


def build(memes: list[dict]) -> dict:
    """memes: ảnh công khai, dict từ db.row_to_dict. tags và groups trỏ tới ảnh bằng vị trí trong memes: [vị trí, điểm x100, ...]."""
    table = semantic.table()
    names = {name: i for i, name in enumerate(table.near)}
    tags: dict[str, list[int]] = {}
    groups: list[list[int]] = [[] for _ in names]
    for i, m in enumerate(memes):
        weights = _weights(m)
        for tag, w in weights.items():
            if len(tag) > 1 or tag[0] not in COMMON | semantic.FILLER:
                tags.setdefault(" ".join(tag), []).extend((i, round(w * 100)))
        for g, w in _groups(m, weights).items():
            groups[names[g]].extend((i, round(w * 100)))
    return {
        "memes": [{"id": m["id"], "url": m["url"], "title": m["title"], "duration": m["duration"],
                   "thumb": storage.still_name(m["url"]) if storage.has_still(m["url"]) else m["thumb"]} for m in memes],
        "tags": tags,
        # Cụm không thuộc nhóm nào (IGNORE) vẫn phải có mặt: nó chặn các từ bên trong bị hiểu sai nghĩa
        "terms": {" ".join(term): sorted(names[g] for g in gs) for term, gs in table.terms.items()},
        "groups": groups,
        "subjects": sorted(names[g] for g in semantic.SUBJECTS),
        "skip": sorted(COMMON | semantic.FILLER),
    }
