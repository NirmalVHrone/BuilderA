#!/usr/bin/env bash
# Back up all app content (agents, knowledge bases + files, skills, tools, plugins, workflows, conversations, runs,
# users, settings, encrypted secrets AND the key that decrypts them) into one archive you can move to another machine.
#   ./scripts/backup-data.sh                 → backups/agentbuilder-data-<date>.tar.gz
#   ./scripts/backup-data.sh path/out.tar.gz
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="${DATA_DIR:-$ROOT/backend/data}"
OUT="${1:-$ROOT/backups/agentbuilder-data-$(date +%Y%m%d-%H%M%S).tar.gz}"
[ -d "$DATA" ] || { echo "No data folder at $DATA"; exit 1; }
mkdir -p "$(dirname "$OUT")"
# consistent copies of the SQLite databases even while the app is running
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
for db in app.db checkpoints.db; do
  [ -f "$DATA/$db" ] && python3 -c "import sqlite3,sys; s=sqlite3.connect(sys.argv[1]); d=sqlite3.connect(sys.argv[2]); s.backup(d); d.close(); s.close()" "$DATA/$db" "$TMP/$db"
done
rsync -a --exclude 'app.db*' --exclude 'checkpoints.db*' --exclude 'plugin-staging' "$DATA/" "$TMP/"
tar -czf "$OUT" -C "$TMP" .
echo "Backup written: $OUT ($(du -h "$OUT" | cut -f1))"
echo "It contains secrets.key, so treat the file like a password."
