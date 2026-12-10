#!/usr/bin/env bash
# Start backend (FastAPI :8000) and frontend (Next.js :3000) together. Ctrl+C stops both.
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"
[ -f "$ROOT/backend/.env" ] || cp "$ROOT/backend/.env.example" "$ROOT/backend/.env"
[ -f "$ROOT/frontend/.env.local" ] || cp "$ROOT/frontend/.env.example" "$ROOT/frontend/.env.local"
(cd "$ROOT/backend" && uv sync -q && uv run uvicorn app.main:app --reload --port 8000) &
BACK=$!
(cd "$ROOT/frontend" && [ -d node_modules ] || npm install; cd "$ROOT/frontend" && npm run dev) &
FRONT=$!
trap 'kill $BACK $FRONT 2>/dev/null' INT TERM EXIT
wait
