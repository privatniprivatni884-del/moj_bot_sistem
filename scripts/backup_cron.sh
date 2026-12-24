#!/usr/bin/env bash
# backup_cron.sh - Noćni backup sa proverom kontejnera i rotacijom (čuvaj 14).
# Pokreće se iz crontab-a; sve poruke idu na stdout (cron ih upisuje u log).

set -uo pipefail

# WSL: crun state kontejnera živi u XDG_RUNTIME_DIR (wslg); cron NEMA XDG →
# podman gleda /run/user/1000 (prazan) → "crun: container does not exist" →
# neuspjeli dump (inkident 23./24.12 00:00). Default na wslg dir ako nije setovan.
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/mnt/wslg/runtime-dir}"

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

mkdir -p logs backups

echo "[$(date '+%F %T')] Backup počinje"

CONTAINER="${CONTAINER:-moj_bot_sistem_postgres_1}"
if ! podman ps --format '{{.Names}}' 2>/dev/null | grep -q "^${CONTAINER}$"; then
    echo "[$(date '+%F %T')] GREŠKA: kontejner ${CONTAINER} nije pokrenut — preskačem."
    exit 1
fi

if ! bash scripts/backup.sh; then
    echo "[$(date '+%F %T')] GREŠKA: backup.sh nije uspeo"
    exit 1
fi

# Rotacija: zadrži poslednjih 14 .sql.gz fajlova
mapfile -t OLD_FILES < <(ls -1t backups/*.sql.gz 2>/dev/null | tail -n +15)
for old in "${OLD_FILES[@]}"; do
    rm -f "$old"
    echo "[$(date '+%F %T')] Rotacija: uklonjen $old"
done

echo "[$(date '+%F %T')] Backup OK"
