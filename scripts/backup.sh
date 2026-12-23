#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

source .env 2>/dev/null || true

BACKUP_DIR="${BACKUP_DIR:-./backups}"
DB_NAME="${DB_NAME:-moj_bot_sistem}"
CONTAINER="${CONTAINER:-moj_bot_sistem_postgres_1}"
RETENTION="${BACKUP_RETENTION_DAYS:-14}"

mkdir -p "$BACKUP_DIR"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BASE="$BACKUP_DIR/${DB_NAME}_${TIMESTAMP}"

echo "=== 1/2: PostgreSQL dump ==="
# Guard (inkident 23.12 00:00: crun state loss → pg_dump nije radio → 0-byte
# .sql je ostao u backups/ i rotacija ga nije dirala): i neuspjela komanda i
# prazan output znače NEUSTANAK backupa — očisti i javi grešku.
if ! podman exec -t "$CONTAINER" pg_dump -U bot "$DB_NAME" --clean --if-exists > "$BASE.sql"; then
    rm -f "$BASE.sql"
    echo "  GREŠKA: pg_dump nije uspio (kontejner/crun?) — backup NIJE uspeo" >&2
    exit 1
fi
if [ ! -s "$BASE.sql" ]; then
    rm -f "$BASE.sql"
    echo "  GREŠKA: pg_dump je producirao prazan fajl — backup NIJE uspeo" >&2
    exit 1
fi
gzip "$BASE.sql"
echo "  PG backup: ${BASE}.sql.gz"

echo "=== 2/2: Config + .env (tokeni i tajne za restore) ==="
# Tokeni (encrypted) su u config/*.toml; BOT_MASTER_KEY/DB_PASSWORD u .env
# Bez njih restore na novu masinu ne moze da dešifruje tokene.
tar czf "$BASE.config.tgz" \
    --exclude='config/config.toml.example' \
    config/ .env 2>/dev/null || {
    # Fallback: config moze biti prazan dir
    echo "  Upozorenje: config/.env nisu kompletni — proveri ručno"
}
echo "  Config backup: ${BASE}.config.tgz"

echo "=== Rotacija ($RETENTION dana) ==="
find "$BACKUP_DIR" -name "${DB_NAME}_*.sql.gz" -mtime +"$RETENTION" -delete
find "$BACKUP_DIR" -name "${DB_NAME}_*.config.tgz" -mtime +"$RETENTION" -delete

echo "Backup complete."
echo "  Restore: podman exec -i $CONTAINER psql -U bot $DB_NAME < ${BASE}.sql.gz"
echo "  Restore config: tar xzf ${BASE}.config.tgz"
