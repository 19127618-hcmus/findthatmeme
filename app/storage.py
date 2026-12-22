"""Lưu ảnh: ổ đĩa (local) hoặc Vercel Blob (cloud).

Thông tin đăng nhập Blob do SDK tự lấy: trên Vercel dùng OIDC, ở máy local dùng BLOB_READ_WRITE_TOKEN trong .env.
"""

from pathlib import Path

import httpx

from . import config


def put(filename: str, data: bytes) -> str | None:
    """Lưu ảnh, trả về URL công khai (None nếu lưu local). Tên file là hash nội dung nên ghi đè là vô hại."""
    if not config.ON_VERCEL:
        config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        if not (config.UPLOAD_DIR / filename).exists():
            (config.UPLOAD_DIR / filename).write_bytes(data)
    if not config.CLOUD:
        return None
    from vercel.blob import sync as blob
    return blob.put_blob(f"uploads/{filename}", data, access="public", allow_overwrite=True,
                         content_type=config.ALLOWED[Path(filename).suffix.lower()],
                         cache_control_max_age=31536000).url


def delete(filename: str, blob_url: str | None) -> None:
    """Gọi SAU khi đã xoá trong DB. Xoá file lỗi thì chỉ còn file mồ côi, không làm hỏng kho."""
    if blob_url:
        try:
            from vercel.blob import sync as blob
            blob.delete_blob(blob_url)
        except Exception as e:
            print(f"Không xoá được ảnh trên Blob {filename}: {e}")
    if not config.ON_VERCEL:
        (config.UPLOAD_DIR / filename).unlink(missing_ok=True)


def local_path(filename: str, blob_url: str | None) -> Path:
    """Đường dẫn ảnh trên máy; chưa có thì tải từ Blob về (đồng thời là bản backup)."""
    p = config.UPLOAD_DIR / filename
    if not p.exists() and blob_url:
        r = httpx.get(blob_url, timeout=60, follow_redirects=True)
        r.raise_for_status()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(r.content)
    return p
