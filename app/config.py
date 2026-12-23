"""Cấu hình chung. Hai chế độ:

- local: SQLite `data/memes.db` + ảnh trong `data/uploads/`
- cloud: Supabase (Postgres + Storage) - khi có SUPABASE_DB_URL trong môi trường hoặc `.env`.
  Web trên Vercel và CLI trên máy local cùng trỏ vào một kho cloud này.
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env() -> None:
    """Nạp .env; biến đã có sẵn trong môi trường được ưu tiên."""
    f = ROOT / ".env"
    if not f.exists():
        return
    for line in f.read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()

ON_VERCEL = bool(os.environ.get("VERCEL"))
SUPABASE_DB_URL = os.environ.get("SUPABASE_DB_URL", "").strip()
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_SECRET_KEY", "").strip()
CLOUD = bool(SUPABASE_DB_URL)
if CLOUD or ON_VERCEL:
    missing = [k for k, v in {"SUPABASE_DB_URL": SUPABASE_DB_URL, "SUPABASE_URL": SUPABASE_URL,
                              "SUPABASE_SECRET_KEY": SUPABASE_KEY}.items() if not v]
    if missing:
        raise RuntimeError(f"Thiếu biến môi trường: {', '.join(missing)} (xem README.md)")

DATA_DIR = Path(os.environ.get("MEME_DATA_DIR") or ROOT / "data")
UPLOAD_DIR = DATA_DIR / "uploads"  # cloud: chỉ là bản cache/backup trên máy local
ALLOWED = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp"}
VIDEO = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/mp4"}  # đuôi file web nhận; trong kho luôn là .mp4
# Vercel Functions chỉ nhận request tối đa 4,5MB
MAX_BYTES = 4 * 1024 * 1024 if ON_VERCEL else 20 * 1024 * 1024
ALLOW_REGISTER = os.environ.get("ALLOW_REGISTER", "1") != "0"
