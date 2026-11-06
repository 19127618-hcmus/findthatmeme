#!/bin/sh
# Chạy: ANTHROPIC_API_KEY=sk-ant-... ./run.sh
cd "$(dirname "$0")"
[ -d .venv ] || { python3 -m venv .venv && .venv/bin/pip install -r requirements.txt; }
exec .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
