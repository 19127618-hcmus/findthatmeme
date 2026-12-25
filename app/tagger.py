"""50 tag cố định và chuẩn hoá dữ liệu Claude viết. Việc phân tích ảnh do Claude Code làm ở máy local (xem CLAUDE.md)."""

# Tag duy nhất của hệ thống: {tên: (khi nào gắn, các nhóm nghĩa trong app/meanings.py mà tag này gom lại)}.
# Tên tag phải là một cụm có trong bảng nghĩa. Đổi tên thì phải đổi cả trong bảng meme_tags.
TAGS = {
    "vui": ("vui vẻ, phấn khích, hớn hở", "vui vẻ, hào hứng, hạnh phúc, ăn mừng, thích thú"),
    "buồn cười": ("cười to, cười nắc nẻ", "buồn cười, cười"),
    "buồn": ("buồn rầu, thất vọng", "buồn, thất vọng"),
    "khóc": ("khóc, rưng rưng, mếu", "khóc"),
    "đau lòng": ("thất tình, tổn thương", "đau lòng, thất tình"),
    "cô đơn": ("một mình, ế, bị bỏ rơi", "cô đơn, bị bỏ rơi, độc thân"),
    "tủi thân": ("đáng thương, ấm ức", "tủi thân, uất ức"),
    "tức giận": ("nổi điên, quát, chửi", "tức giận, chửi, mắng"),
    "khó chịu": ("bực mình, cau có", "khó chịu, cau mày, ghét"),
    "giận dỗi": ("dỗi, hờn, phụng phịu", "giận dỗi"),
    "cay cú": ("ghen tị, ghen tuông, không phục", "cay cú, ghen, ghen tị"),
    "sợ hãi": ("hoảng hốt, hoảng loạn, kêu cứu", "sợ hãi, giật mình, cầu cứu"),
    "lo lắng": ("căng thẳng, run", "lo lắng, căng thẳng"),
    "bất ngờ": ("sốc, kinh ngạc, há hốc mồm", "bất ngờ, giật mình, khó tin"),
    "khó hiểu": ("thắc mắc, hoang mang, hả", "khó hiểu, thắc mắc, hoang mang"),
    "ngơ ngác": ("đơ, não đang tải", "ngơ ngác, đơ"),
    "nghi ngờ": ("không tin, dò xét", "nghi ngờ, khó tin, dò hỏi"),
    "khinh bỉ": ("coi thường, lườm", "khinh thường"),
    "chê bai": ("chê, phán xét", "chê bai, phán xét"),
    "ghê tởm": ("buồn nôn, kinh tởm", "ghê tởm"),
    "cà khịa": ("trêu, mỉa mai, lêu lêu", "cà khịa, trêu chọc, mỉa mai, khiêu khích"),
    "gian xảo": ("cười đểu, mưu mô, lén lút", "gian xảo, chơi khăm, lén lút"),
    "đắc ý": ("vênh, hả hê, tự mãn", "đắc ý, hả hê, kiêu ngạo"),
    "tự tin": ("tự tin, thể hiện", "tự tin, khoe khoang"),
    "ngầu": ("chất, đại ca", "ngầu"),
    "bất lực": ("hết cách, tuyệt vọng", "bất lực, tuyệt vọng, bỏ cuộc, thất bại"),
    "cạn lời": ("không còn gì để nói", "cạn lời"),
    "cam chịu": ("chịu trận, cắn răng chịu", "chịu đựng"),
    "mệt mỏi": ("kiệt sức, phờ phạc", "mệt mỏi"),
    "chán nản": ("chán đời, chán chường", "chán nản"),
    "buồn ngủ": ("ngủ, ngáp, thiếu ngủ", "buồn ngủ, ngủ, thức khuya"),
    "lười": ("lười biếng, nằm ườn", "lười, trì hoãn, nghỉ ngơi"),
    "ngại ngùng": ("xấu hổ, khó xử, chột dạ", "xấu hổ, bối rối, chột dạ"),
    "gượng cười": ("cười gượng, giả vờ ổn", "gượng cười, kìm nén"),
    "xin lỗi": ("hối lỗi, nhận sai", "xin lỗi, hối hận"),
    "bất cần": ("kệ, tỉnh bơ, lạnh lùng", "bất cần, phớt lờ, lạnh lùng, bình tĩnh"),
    "trầm tư": ("suy nghĩ, ngẫm đời", "trầm tư"),
    "đáng yêu": ("dễ thương, nũng nịu", "đáng yêu, làm nũng"),
    "cầu xin": ("năn nỉ, van xin, khấn", "cầu xin, cầu nguyện"),
    "yêu thương": ("yêu, ôm, hôn, quan tâm", "yêu thương, yêu đương, cặp đôi, ôm, hôn"),
    "thả thính": ("tán tỉnh, si mê", "thả thính, tán tỉnh, si tình, tỏ tình"),
    "thèm thuồng": ("đói, thèm, ăn uống", "thèm, đói, ăn, ngon"),
    "đồng tình": ("ok, like, khen, bái phục", "đồng ý, khen, giơ ngón cái"),
    "từ chối": ("không, cản lại, bắt im", "từ chối, phản đối, ngăn cản"),
    "hóng hớt": ("tò mò, nhìn trộm, hóng chuyện", "hóng chuyện, tò mò, rình"),
    "đánh nhau": ("đánh, tát, cắn, vật nhau", "đánh nhau, đánh, bắt nạt"),
    "doạ nạt": ("đe doạ, thách thức, cầm vũ khí", "doạ nạt, thách thức"),
    "chào hỏi": ("xin chào, chào kiểu sư, chào cờ", "chào hỏi, chào cờ"),
    "công việc": ("đi làm, deadline, code, học bài", "công việc, deadline, áp lực, lập trình, học tập"),
    "lầy lội": ("hài nhảm, ngáo, khó đỡ", "lầy lội, điên khùng, ngốc nghếch"),
}
MAX_TAGS = 5            # mỗi ảnh 1..5 tag
MAX_WEIGHT = 10
# Thang trọng số: tag nói đúng ảnh tới mức nào
WEIGHTS = {"9-10": "nhìn là thấy ngay, nghĩa chính của ảnh", "7-8": "thấy rõ", "5-6": "ý phụ, hoặc chỉ một nhân vật phụ mang",
           "3-4": "thoáng qua, phải để ý mới thấy", "1-2": "suy diễn, gần như không thấy"}


def tags(raw) -> dict[str, int]:
    """{tag: trọng số}, nặng nhất đứng đầu. Ném ValueError nếu có tag ngoài TAGS, thiếu trọng số hoặc sai số lượng."""
    if not isinstance(raw, dict):
        raise ValueError('Tag phải kèm trọng số, dạng {"buồn": 9, "bất lực": 6}')
    out = {}
    for name, weight in raw.items():
        name = str(name).strip().lower()
        if name not in TAGS:
            raise ValueError(f"Không có tag '{name}'. Chỉ dùng: {', '.join(TAGS)}")
        if type(weight) is not int or not 1 <= weight <= MAX_WEIGHT:
            raise ValueError(f"Trọng số của tag '{name}' phải là số nguyên từ 1 đến {MAX_WEIGHT}")
        out[name] = weight
    if not 1 <= len(out) <= MAX_TAGS:
        raise ValueError(f"Mỗi ảnh cần từ 1 đến {MAX_TAGS} tag")
    return dict(sorted(out.items(), key=lambda x: -x[1]))


def normalize(result: dict) -> dict:
    """Chuẩn hoá JSON Claude viết: kiểm tra tag, điền trường thiếu, bỏ từ lặp. Ném ValueError nếu tag không hợp lệ."""
    out = {k: str(result.get(k) or "") for k in ("title", "description", "ocr_text", "template", "language")}
    out["nsfw"] = bool(result.get("nsfw"))
    out["tags"] = tags(result.get("tags"))
    for key in ("keywords_vi", "keywords_en", "characters", "use_cases"):
        items = result.get(key) or []
        if isinstance(items, str):
            items = items.split(",")
        seen, lst = set(), []
        for kw in items:
            k = str(kw).strip()
            if key.startswith("keywords"):
                k = k.lower()
            if k and k.lower() not in seen:
                seen.add(k.lower())
                lst.append(k)
        out[key] = lst
    return out
