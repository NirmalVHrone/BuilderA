#!/usr/bin/env bash
# First-time setup on a new machine: checks tools, installs dependencies, creates config files.
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

need() { command -v "$1" >/dev/null 2>&1 || { echo "Missing: $1 — $2"; exit 1; }; }
need uv   "install from https://docs.astral.sh/uv/ (curl -LsSf https://astral.sh/uv/install.sh | sh)"
need node "install Node.js 20+ (https://nodejs.org)"
need npm  "comes with Node.js"
need git  "needed to install plugins from git repositories"

echo "→ backend dependencies"
(cd backend && uv sync)
echo "→ frontend dependencies"
(cd frontend && npm install --no-audit --no-fund)

[ -f backend/.env ] || { cp backend/.env.example backend/.env; echo "→ created backend/.env (add an API key, or set it later under Settings → Secrets)"; }
[ -f frontend/.env.local ] || { cp frontend/.env.example frontend/.env.local; echo "→ created frontend/.env.local"; }

echo "→ checking the backend imports"
(cd backend && uv run python -c "import app.main" >/dev/null)

cat <<MSG

Done. Next:
  ./dev.sh                                   start the app → http://localhost:3000
  ./scripts/restore-data.sh <backup.tar.gz>  bring over agents/knowledge/settings from another machine
  cd backend && uv run python tests/run_all.py   run the test suites
MSG
