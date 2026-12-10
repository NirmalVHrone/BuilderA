#!/usr/bin/env bash
# Restore a backup made with backup-data.sh. Stop the app first (Ctrl+C on ./dev.sh).
#   ./scripts/restore-data.sh backups/agentbuilder-data-20261210-120000.tar.gz
set -e
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="${DATA_DIR:-$ROOT/backend/data}"
ARCHIVE="$1"
[ -f "$ARCHIVE" ] || { echo "Usage: $0 <backup.tar.gz>"; exit 1; }
if [ -d "$DATA" ] && [ -n "$(ls -A "$DATA" 2>/dev/null)" ]; then
  KEEP="$DATA.before-restore-$(date +%Y%m%d-%H%M%S)"
  mv "$DATA" "$KEEP"
  echo "Existing data moved to $KEEP"
fi
mkdir -p "$DATA"
tar -xzf "$ARCHIVE" -C "$DATA"
echo "Restored into $DATA."
echo "Note: installed folder plugins keep absolute paths to their files; if this machine's path differs, reinstall"
echo "those plugins (Plugins page) so their MCP servers point at the right folder. Start the app with ./dev.sh"
