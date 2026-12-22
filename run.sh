#!/bin/sh
# Chạy web ở máy local: http://localhost:8000 (dùng kho cloud nếu .env có TURSO_DATABASE_URL)
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -r requirements.txt; }
exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
