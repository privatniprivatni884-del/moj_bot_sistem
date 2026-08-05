#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

source .env 2>/dev/null || true

BACKUP_DIR="${BACKUP_DIR:-./backups}"
DB_NAME="${DB_NAME:-moj_bot_sistem}"
CONTAINER="${CONTAINER:-moj_bot_sistem_postgres_1}"

mkdir -p "$BACKUP_DIR"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/${DB_NAME}_${TIMESTAMP}.sql"

echo "Backing up $DB_NAME from container $CONTAINER..."

podman exec -t "$CONTAINER" pg_dump -U bot "$DB_NAME" --clean --if-exists > "$BACKUP_FILE"

gzip "$BACKUP_FILE"
echo "Backup complete: ${BACKUP_FILE}.gz"
echo "  Restore: podman exec -i $CONTAINER psql -U bot $DB_NAME < ${BACKUP_FILE}.gz"
