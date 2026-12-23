"""Danh mục và chuẩn hoá dữ liệu tag. Việc phân tích ảnh do Claude Code làm ở máy local (xem CLAUDE.md)."""

CATEGORIES = [
    "hài hước", "động vật", "phim ảnh", "anime", "game", "thể thao",
    "chính trị", "công việc", "học tập", "tình yêu", "gia đình",
    "công nghệ", "lập trình", "đồ ăn", "người nổi tiếng", "reaction",
    "wholesome", "dark humor", "khác",
]


def normalize(result: dict) -> dict:
    """Chuẩn hoá JSON Claude viết: điền trường thiếu, bỏ từ khóa lặp."""
    out = {}
    for k in ("title", "description", "ocr_text", "template", "language"):
        out[k] = str(result.get(k) or "")
    cat = str(result.get("category") or "").lower().strip()
    out["category"] = cat if cat in CATEGORIES else "khác"
    out["nsfw"] = bool(result.get("nsfw"))
    for key in ("keywords_vi", "keywords_en", "emotions", "characters", "appearance", "use_cases"):
        items = result.get(key) or []
        if isinstance(items, str):
            items = items.split(",")
        seen, lst = set(), []
        for kw in items:
            k = str(kw).strip()
            if key.startswith("keywords") or key in ("emotions", "appearance"):
                k = k.lower()
            if k and k.lower() not in seen:
                seen.add(k.lower())
                lst.append(k)
        out[key] = lst
    return out
