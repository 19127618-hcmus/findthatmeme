#!/bin/sh
# Chạy web ở máy local: http://127.0.0.1:8000 (dùng kho cloud nếu .env có SUPABASE_DB_URL)
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -r requirements.txt; }
exec .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
