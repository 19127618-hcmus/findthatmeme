"""Lưu ảnh: ổ đĩa (local) hoặc Supabase Storage (cloud)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from . import config

if TYPE_CHECKING:
    import httpx

BUCKET = "memes"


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


def create_bucket() -> None:
    """Tạo bucket công khai nếu chưa có."""
    if BUCKET not in {b["id"] for b in _api("GET", "bucket/").json()}:
        _api("POST", "bucket/", json={"id": BUCKET, "name": BUCKET, "public": True, "file_size_limit": 20 * 1024 * 1024,
                                      "allowed_mime_types": sorted(set(config.ALLOWED.values()))})


def put(filename: str, data: bytes) -> str | None:
    """Lưu ảnh, trả về URL công khai (None nếu lưu local). Tên file là hash nội dung nên ghi đè là vô hại."""
    if not config.ON_VERCEL:
        config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        if not (config.UPLOAD_DIR / filename).exists():
            (config.UPLOAD_DIR / filename).write_bytes(data)
    if not config.CLOUD:
        return None
    _api("POST", f"object/{BUCKET}/{filename}", content=data, headers={
        "Content-Type": config.ALLOWED[Path(filename).suffix.lower()], "x-upsert": "true", "cache-control": "max-age=31536000"})
    return f"{config.SUPABASE_URL}/storage/v1/object/public/{BUCKET}/{filename}"


def delete(filename: str, blob_url: str | None) -> None:
    """Gọi SAU khi đã xoá trong DB. Xoá file lỗi thì chỉ còn file mồ côi, không làm hỏng kho."""
    if blob_url:
        try:
            _api("DELETE", f"object/{BUCKET}/{filename}")
        except Exception as e:
            print(f"Không xoá được ảnh trên Supabase {filename}: {e}")
    if not config.ON_VERCEL:
        (config.UPLOAD_DIR / filename).unlink(missing_ok=True)


def local_path(filename: str, blob_url: str | None) -> Path:
    """Đường dẫn ảnh trên máy; chưa có thì tải từ cloud về (đồng thời là bản backup)."""
    p = config.UPLOAD_DIR / filename
    if not p.exists() and blob_url:
        r = _http().get(blob_url, follow_redirects=True)
        r.raise_for_status()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(r.content)
    return p
