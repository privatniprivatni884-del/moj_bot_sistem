#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

BACKUP_FILE="${1:-}"
if [ -z "$BACKUP_FILE" ]; then
    echo "Usage: $0 <backup-file>"
    echo "Example: $0 backups/moj_bot_sistem_20260720_210000.sql.gz"
    exit 1
fi

source .env 2>/dev/null || true

DB_NAME="${DB_NAME:-moj_bot_sistem}"
CONTAINER="${CONTAINER:-moj_bot_sistem_postgres_1}"

if [[ "$BACKUP_FILE" == *.gz ]]; then
    echo "Restoring $BACKUP_FILE to $DB_NAME..."
    gunzip -c "$BACKUP_FILE" | podman exec -i "$CONTAINER" psql -U bot "$DB_NAME"
else
    echo "Restoring $BACKUP_FILE to $DB_NAME..."
    podman exec -i "$CONTAINER" psql -U bot "$DB_NAME" < "$BACKUP_FILE"
fi

echo "Restore complete."
