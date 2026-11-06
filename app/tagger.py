"""Phân tích meme bằng Claude Vision: OCR chữ trên ảnh, nhận diện template,
phân loại, và sinh toàn bộ từ khóa (tiếng Việt + tiếng Anh) để tìm kiếm."""

import base64
import io
import json
import os
import re

import anthropic
import httpx
from PIL import Image

MODEL = "claude-opus-5-5"

CATEGORIES = [
    "hài hước", "động vật", "phim ảnh", "anime", "game", "thể thao",
    "chính trị", "công việc", "học tập", "tình yêu", "gia đình",
    "công nghệ", "lập trình", "đồ ăn", "người nổi tiếng", "reaction",
    "wholesome", "dark humor", "khác",
]

SYSTEM_PROMPT = f"""Bạn là chuyên gia văn hoá meme Việt Nam và quốc tế, làm nhiệm vụ lập chỉ mục cho một thư viện meme.
Người dùng sẽ tìm meme bằng cách gõ từ khóa theo Ý NGHĨA và CẢM XÚC họ muốn bày tỏ (vd "cười gian", "cạn lời", "hả",
"deadline"), chứ hiếm khi tả ngoại hình ảnh. Mục tiêu: từ khóa phải khớp với những gì người thật sẽ gõ.

## Bước 1 - analysis (làm TRƯỚC mọi trường khác)
Quan sát thật kỹ rồi viết 2-4 câu:
- Mắt (mở to / híp / liếc / rưng rưng / nhắm), miệng (cười tươi / nhếch mép / mếu / há hốc / mím), tư thế tay, hướng nhìn.
- Hành động và tương tác giữa các nhân vật (ai làm gì với ai).
- Từ đó suy ra cảm xúc CHÍNH XÁC. Phân biệt các cảm xúc dễ nhầm: vui vẻ ≠ đắc ý/gian xảo ≠ điên loạn;
  ngạc nhiên ≠ khó hiểu/ngơ ngác ≠ sợ hãi; buồn ≠ cạn lời ≠ thất vọng; an ủi ≠ ngăn cản ≠ đe doạ.
- Meme này được dùng để nói điều gì khi gửi trong chat?

## Các trường còn lại
- title: tên ngắn, thể hiện ý nghĩa meme (không chỉ tả ngoại hình).
- description: 1-3 câu: nội dung + ý nghĩa + khi nào dùng.
- ocr_text: chép NGUYÊN VĂN mọi chữ trên ảnh, kể cả từ tục/teencode/không dấu, giữ xuống dòng. Không có chữ thì "".
- template: tên phổ biến của mẫu meme/nhân vật meme nếu bạn CHẮC CHẮN nhận ra (vd "Drake Hotline Bling", "Pepe the Frog",
  "Distracted Boyfriend", "Mèo Ăn Bánh Mì"). Không chắc thì để "" - tuyệt đối không tự bịa tên.
- characters: nhân vật/người nổi tiếng/con vật, kèm tên tiếng Việt thường gọi nếu có (vd "Pepe", "ếch xanh").
- category: 1 trong: {", ".join(CATEGORIES)}. Ảnh động vật/nhân vật dùng để bày tỏ cảm xúc thì ưu tiên "reaction".
- emotions: 3-6 cảm xúc chính xác theo phần analysis.
- keywords_vi: 15-25 từ khóa tiếng Việt, ưu tiên theo thứ tự:
  1. ý nghĩa và cảm xúc (vd "cười gian", "bất lực", "khó hiểu", "im lặng đi");
  2. tiếng lóng/cách nói mạng mà người Việt hay dùng cho đúng cảm xúc này (vd "cạn lời", "toang", "hóng", "cay", "xỉu",
     "ét o ét", "hả", "j zậy", "khum") - chỉ dùng từ thật sự phù hợp;
  3. cụm từ chính trong ocr_text (nếu có);
  4. đối tượng/nhân vật/template;
  5. tình huống đời thường liên quan (vd "deadline", "sếp", "crush", "thi cử").
- keywords_en: 10-15 từ khóa tiếng Anh tương ứng, gồm tên template và slang tiếng Anh (vd "smug", "confused", "shush").
- use_cases: 3-5 tình huống CỤ THỂ để gửi meme này (vd "khi bạn hỏi câu ngớ ngẩn", "khi sắp troll ai đó").

## Quy tắc chất lượng
- Mỗi từ khóa 1-4 từ, viết thường, đúng chính tả tiếng Việt có dấu.
- Không lặp kiểu "<nhân vật> + <tính từ>": tối đa 3 từ khóa chứa tên nhân vật. Không đưa từ chung chung vô nghĩa
  như "meme", "hình ảnh", "biểu tượng meme", "reaction image".
- Không bịa chi tiết không có trong ảnh."""

SCHEMA = {
    "type": "object",
    "properties": {
        "analysis": {"type": "string", "description": "Quan sát biểu cảm, hành động, ý nghĩa (viết trước)"},
        "title": {"type": "string", "description": "Tiêu đề ngắn gọn cho meme"},
        "description": {"type": "string", "description": "Mô tả 1-3 câu nội dung và ý nghĩa"},
        "ocr_text": {"type": "string"},
        "template": {"type": "string"},
        "category": {"type": "string", "enum": CATEGORIES},
        "characters": {"type": "array", "items": {"type": "string"}},
        "emotions": {"type": "array", "items": {"type": "string"}},
        "keywords_vi": {"type": "array", "items": {"type": "string"}},
        "keywords_en": {"type": "array", "items": {"type": "string"}},
        "use_cases": {"type": "array", "items": {"type": "string"}},
        "language": {"type": "string", "description": "Ngôn ngữ chữ trên ảnh: vi, en, ... hoặc none"},
        "nsfw": {"type": "boolean"},
    },
    "required": [
        "analysis", "title", "description", "ocr_text", "template", "category", "characters",
        "emotions", "keywords_vi", "keywords_en", "use_cases", "language", "nsfw",
    ],
    "additionalProperties": False,
}

_client = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()  # đọc ANTHROPIC_API_KEY từ môi trường
    return _client


def prepare_image(path: str) -> tuple[str, str]:
    """Thu nhỏ ảnh (cạnh dài tối đa 1568px), lấy frame đầu nếu là GIF, trả về (media_type, base64)."""
    with Image.open(path) as im:
        im.seek(0)
        im = im.convert("RGB")
        im.thumbnail((1568, 1568))
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=88)
    return "image/jpeg", base64.standard_b64encode(buf.getvalue()).decode()


class TaggingError(Exception):
    pass


ENV_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")


def _load_env() -> None:
    """Đọc lại .env mỗi lần phân tích -> sửa key không cần khởi động lại server."""
    if not os.path.exists(ENV_FILE):
        return
    with open(ENV_FILE, encoding="utf-8") as f:
        for line in f:
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ[k.strip()] = v.strip().strip('"').strip("'")


def analyze(path: str) -> dict:
    _load_env()
    media_type, data = prepare_image(path)
    provider = os.environ.get("AI_PROVIDER", "openrouter").lower()
    result = _openrouter(media_type, data) if provider == "openrouter" else _anthropic(media_type, data)
    return _normalize(result)


def _extract_json(text: str) -> dict:
    """Model miễn phí đôi khi bọc JSON trong ```json ... ``` hoặc thêm chữ thừa."""
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise TaggingError("Model không trả về JSON hợp lệ")
        return json.loads(m.group(0))


def _openrouter(media_type: str, data: str) -> dict:
    key = os.environ.get("OPENROUTER_API_KEY", "").strip()
    if not key or key.startswith("sk-or-v1-xxx"):
        raise TaggingError("Chưa điền OPENROUTER_API_KEY trong file .env")
    # OPENROUTER_MODEL có thể là danh sách cách nhau bởi dấu phẩy: lỗi 429/5xx thì thử model kế tiếp
    models = [m.strip() for m in os.environ.get("OPENROUTER_MODEL", DEFAULT_MODELS).split(",") if m.strip()]
    last_err = None
    for model in models:
        try:
            return _openrouter_call(key, model, media_type, data)
        except _Retryable as e:
            last_err = e
    raise TaggingError(f"Tất cả model miễn phí đang bận ({last_err}), thử lại sau")


DEFAULT_MODELS = "google/gemini-3.1-flash-lite,nvidia/nemotron-3.5-super-vl:free"


class _Retryable(Exception):
    pass


def _openrouter_call(key: str, model: str, media_type: str, data: str) -> dict:
    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT + "\n\nChỉ trả về MỘT object JSON đúng schema sau, không thêm chữ nào khác:\n"
                + json.dumps(SCHEMA, ensure_ascii=False)},
            {"role": "user", "content": [
                {"type": "image_url", "image_url": {"url": f"data:{media_type};base64,{data}"}},
                {"type": "text", "text": "Phân tích meme này và trả về JSON."},
            ]},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.2,
    }
    headers = {"Authorization": f"Bearer {key}", "X-Title": "Kho Meme"}
    try:
        r = httpx.post("https://openrouter.ai/api/v1/chat/completions", json=body, headers=headers, timeout=120)
        if r.status_code == 400 and "response_format" in r.text:
            body.pop("response_format")
            r = httpx.post("https://openrouter.ai/api/v1/chat/completions", json=body, headers=headers, timeout=120)
    except httpx.HTTPError as e:
        raise TaggingError(f"Không kết nối được OpenRouter: {e}") from e
    if r.status_code == 401:
        raise TaggingError("OPENROUTER_API_KEY không hợp lệ")
    if r.status_code == 429 or r.status_code >= 500:
        raise _Retryable(f"{model}: {r.status_code}")
    if r.status_code >= 400:
        raise TaggingError(f"Lỗi OpenRouter ({r.status_code}): {r.text[:300]}")
    payload = r.json()
    if "error" in payload:
        raise _Retryable(f"{model}: {payload['error'].get('message', payload['error'])}")
    content = (payload.get("choices") or [{}])[0].get("message", {}).get("content") or ""
    if not content.strip():
        raise _Retryable(f"{model}: trả về rỗng")
    try:
        return _extract_json(content)
    except (TaggingError, json.JSONDecodeError) as e:
        raise _Retryable(f"{model}: JSON lỗi") from e


def _normalize(result: dict) -> dict:
    """Điền giá trị mặc định cho trường thiếu (model miễn phí không bị ép schema chặt)."""
    out = {}
    for k in ("title", "description", "ocr_text", "template", "language"):
        out[k] = str(result.get(k) or "")
    cat = str(result.get("category") or "").lower().strip()
    out["category"] = cat if cat in CATEGORIES else "khác"
    out["nsfw"] = bool(result.get("nsfw"))
    for key in ("keywords_vi", "keywords_en", "emotions", "characters", "use_cases"):
        items = result.get(key) or []
        if isinstance(items, str):
            items = items.split(",")
        seen, lst = set(), []
        for kw in items:
            k = str(kw).strip()
            if key.startswith("keywords") or key == "emotions":
                k = k.lower()
            if k and k.lower() not in seen:
                seen.add(k.lower())
                lst.append(k)
        out[key] = lst
    return out


def _anthropic(media_type: str, data: str) -> dict:
    try:
        response = client().beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            # Nếu bộ lọc an toàn từ chối, API tự chạy lại trên model dự phòng phù hợp
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={
                "effort": "low",
                "format": {"type": "json_schema", "schema": SCHEMA},
            },
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": data}},
                    {"type": "text", "text": "Phân tích meme này và trả về JSON theo schema."},
                ],
            }],
        )
    except anthropic.AuthenticationError as e:
        raise TaggingError("API key không hợp lệ hoặc chưa đặt ANTHROPIC_API_KEY") from e
    except anthropic.RateLimitError as e:
        raise TaggingError("Bị giới hạn tốc độ, thử lại sau") from e
    except anthropic.APIStatusError as e:
        raise TaggingError(f"Lỗi API ({e.status_code}): {e.message}") from e
    except anthropic.APIConnectionError as e:
        raise TaggingError("Không kết nối được tới Anthropic API") from e

    if response.stop_reason == "refusal":
        raise TaggingError("Model từ chối phân tích ảnh này")
    if response.stop_reason == "max_tokens":
        raise TaggingError("Kết quả bị cắt ngắn (max_tokens)")

    text = next((b.text for b in response.content if b.type == "text"), None)
    if not text:
        raise TaggingError("Không nhận được kết quả")
    return json.loads(text)
