"""Lưu ảnh: ổ đĩa (local) hoặc Supabase Storage (cloud)."""

from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from . import config

if TYPE_CHECKING:
    import httpx

BUCKET = "memes"
THUMB_WIDTH = 640           # đủ nét cho một cột của lưới trên màn hình retina
THUMB_WIDTH_ANIMATED = 480
MAX_ANIMATED_PIXELS = 1_000_000_000      # tổng điểm ảnh phải giải mã, chống GIF nhỏ mà bung ra rất lớn
MAX_ANIMATED_BYTES = 200 * 1024 * 1024  # tổng các khung hình đã giải nén; Vercel ít RAM nên ảnh động lớn hơn thì thôi


@lru_cache(maxsize=1)
def _http() -> httpx.Client:
    import httpx  # chỉ nạp khi đăng/xoá/tải ảnh, xem và tìm kiếm không cần
    return httpx.Client(timeout=60, transport=httpx.HTTPTransport(retries=2))


def _api(method: str, path: str, headers: dict | None = None, **kw) -> httpx.Response:
    key = config.SUPABASE_KEY
    auth = {"apikey": key}
    if key.startswith("eyJ"):  # key service_role kiểu cũ là JWT; key sb_secret_ mới chỉ gửi qua apikey
        auth["Authorization"] = f"Bearer {key}"
    r = _http().request(method, f"{config.SUPABASE_URL}/storage/v1/{path}", headers=auth | (headers or {}), **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"Supabase Storage lỗi {r.status_code}: {r.text[:200]}")
    return r


def setup_bucket() -> None:
    """Tạo bucket công khai, hoặc cập nhật loại file được nhận nếu đã có."""
    rules = {"public": True, "file_size_limit": 20 * 1024 * 1024, "allowed_mime_types": sorted({*config.ALLOWED.values(), *config.VIDEO.values()})}
    if BUCKET in {b["id"] for b in _api("GET", "bucket/").json()}:
        _api("PUT", f"bucket/{BUCKET}", json=rules)
    else:
        _api("POST", "bucket/", json={"id": BUCKET, "name": BUCKET, **rules})


def thumb_name(filename: str) -> str:
    """Ảnh thu nhỏ của "abc.png" là "thumb/abc.webp"; dùng được cho cả tên file lẫn URL."""
    folder, slash, name = filename.rpartition("/")
    return f"{folder}{slash}thumb/{Path(name).stem}.webp"


def still_name(filename: str) -> str:
    """Một khung hình của GIF, "thumb/abc.still.webp": lưới hiện bản này, vì nhiều GIF cùng chạy làm nóng máy."""
    return thumb_name(filename).removesuffix(".webp") + ".still.webp"


def has_still(filename: str) -> bool:
    return filename.lower().endswith(".gif")


def make_still(data: bytes) -> bytes:
    """Xét ba khung ở 1/4, 1/2, 3/4 GIF, lấy khung nén ra nặng nhất: khung nhoè hay trống thì nhẹ. Khung đầu thường chưa có gì xảy ra."""
    from PIL import Image
    shots = []
    with Image.open(io.BytesIO(data)) as im:
        n = getattr(im, "n_frames", 1)
        for i in sorted({n // 4, n // 2, n * 3 // 4}):
            im.seek(i)
            frame = im.convert("RGBA" if im.has_transparency_data else "RGB")
            frame.thumbnail((THUMB_WIDTH_ANIMATED, frame.height))
            out = io.BytesIO()
            frame.save(out, "WEBP", quality=75)
            shots.append(out.getvalue())
    return max(shots, key=len)


def make_thumb(data: bytes) -> bytes | None:
    """Bản WebP thu nhỏ cho lưới; ảnh động vẫn động. None nếu ảnh động quá lớn để xử lý."""
    from PIL import Image, ImageOps
    out = io.BytesIO()
    with Image.open(io.BytesIO(data)) as im:
        frames = getattr(im, "n_frames", 1)
        if frames == 1:
            im = ImageOps.exif_transpose(im)
            im = im.convert("RGBA" if im.has_transparency_data else "RGB")
            im.thumbnail((THUMB_WIDTH, im.height))
            im.save(out, "WEBP", quality=75)
            return out.getvalue()
        scale = min(1, THUMB_WIDTH_ANIMATED / im.width)
        if im.width * im.height * scale * scale * 4 * frames > MAX_ANIMATED_BYTES or im.width * im.height * frames > MAX_ANIMATED_PIXELS:
            return None
        images, durations = [], []
        for i in range(frames):
            im.seek(i)
            frame = im.convert("RGBA")
            frame.thumbnail((THUMB_WIDTH_ANIMATED, frame.height))
            images.append(frame)
            durations.append(im.info.get("duration") or 100)
        images[0].save(out, "WEBP", save_all=True, append_images=images[1:], duration=durations, loop=0, quality=60, method=2)
        return out.getvalue()


def put_thumb(filename: str, data: bytes) -> bool:
    """Tạo và lưu ảnh thu nhỏ (GIF thì thêm bản tĩnh). Lỗi thì chỉ báo: web tự dùng ảnh gốc khi thiếu ảnh thu nhỏ."""
    still = put_still(filename, data) if has_still(filename) else True
    return _put_small(filename, thumb_name(filename), make_thumb, data) and still


def put_still(filename: str, data: bytes) -> bool:
    return _put_small(filename, still_name(filename), make_still, data)


def _put_small(filename: str, name: str, make, data: bytes) -> bool:
    try:
        small = make(data)
        if not small:
            return False
        if config.CLOUD:
            _upload(name, small)
        else:
            path = config.UPLOAD_DIR / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(small)
        return True
    except Exception as e:
        print(f"Không tạo được ảnh thu nhỏ {filename}: {e}")
        return False


def existing_thumbs() -> set[str]:
    """Tên mọi ảnh thu nhỏ đang có, dạng "thumb/abc.webp"."""
    if not config.CLOUD:
        return {f"thumb/{p.name}" for p in (config.UPLOAD_DIR / "thumb").glob("*.webp")}
    names, page = set(), 1000
    while True:
        batch = _api("POST", f"object/list/{BUCKET}", json={
            "prefix": "thumb/", "limit": page, "offset": len(names), "sortBy": {"column": "name", "order": "asc"}}).json()
        names |= {f"thumb/{f['name']}" for f in batch}
        if len(batch) < page:
            return names


def _upload(name: str, data: bytes) -> None:
    _api("POST", f"object/{BUCKET}/{name}", content=data, headers={
        "Content-Type": (config.ALLOWED | config.VIDEO)[Path(name).suffix.lower()], "x-upsert": "true", "cache-control": "max-age=31536000"})


def put(filename: str, data: bytes, poster: bytes | None = None) -> str | None:
    """Lưu file gốc kèm ảnh thu nhỏ, trả về URL công khai của file gốc (None nếu lưu local). poster: ảnh bìa, bắt buộc với video.
    Tên file là hash nội dung nên ghi đè là vô hại."""
    if poster and not put_thumb(filename, poster):  # video không có gì khác để hiện trên lưới
        raise RuntimeError("Không lưu được ảnh bìa của video")
    if not config.ON_VERCEL:
        config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        if not (config.UPLOAD_DIR / filename).exists():
            (config.UPLOAD_DIR / filename).write_bytes(data)
    if config.CLOUD:
        _upload(filename, data)
    if not poster:
        put_thumb(filename, data)
    if not config.CLOUD:
        return None
    return f"{config.SUPABASE_URL}/storage/v1/object/public/{BUCKET}/{filename}"


def delete(filename: str, blob_url: str | None) -> None:
    """Gọi SAU khi đã xoá trong DB. Xoá file lỗi thì chỉ còn file mồ côi, không làm hỏng kho."""
    for name in (filename, thumb_name(filename), *([still_name(filename)] if has_still(filename) else [])):
        if blob_url:
            try:
                _api("DELETE", f"object/{BUCKET}/{name}")
            except Exception as e:
                print(f"Không xoá được ảnh trên Supabase {name}: {e}")
        if not config.ON_VERCEL:
            (config.UPLOAD_DIR / name).unlink(missing_ok=True)


def link_preview(filename: str, url: str) -> bytes:
    """Ảnh JPEG cho thẻ xem trước khi gửi link vào chat, làm từ ảnh tĩnh trên lưới: nhiều app chat không đọc được WebP."""
    from PIL import Image
    small = still_name if has_still(filename) else thumb_name
    if config.CLOUD:
        r = _http().get(small(url))
        r.raise_for_status()
        data = r.content
    else:
        data = (config.UPLOAD_DIR / small(filename)).read_bytes()
    out = io.BytesIO()
    with Image.open(io.BytesIO(data)) as im:
        im = im.convert("RGBA")
        page = Image.new("RGB", im.size, "white")
        page.paste(im, mask=im)
        page.save(out, "JPEG", quality=85)
    return out.getvalue()


def local_path(filename: str, blob_url: str | None) -> Path:
    """Đường dẫn ảnh trên máy; chưa có thì tải từ cloud về (đồng thời là bản backup)."""
    p = config.UPLOAD_DIR / filename
    if not p.exists() and blob_url:
        r = _http().get(blob_url, follow_redirects=True)
        r.raise_for_status()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(r.content)
    return p
