#!/usr/bin/env bash
set -uo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m'

PASS=0
FAIL=0

check() {
    local name="$1"
    local ok="$2"
    local detail="${3:-}"
    if [ "$ok" = "yes" ]; then
        echo -e "  ${GREEN}[OK]${NC} $name ${detail:+($detail)}"
        PASS=$((PASS+1))
    else
        echo -e "  ${RED}[FAIL]${NC} $name ${detail:+($detail)}"
        FAIL=$((FAIL+1))
    fi
}

echo "=== 1. Baza podataka ==="

DB_UP="no"
if ss -tln 2>/dev/null | grep -q ":5432 "; then
    DB_UP="yes"
fi
if [ "$DB_UP" = "no" ] && command -v podman >/dev/null 2>&1; then
    echo "  ${YELLOW}[...]${NC} Baza nije podignuta — pokrećem podman..."
    if podman compose up -d 2>/dev/null || podman-compose up -d 2>/dev/null; then
        sleep 4
        if ss -tln 2>/dev/null | grep -q ":5432 "; then
            DB_UP="yes"
        fi
    fi
fi
check "PostgreSQL na 5432" "$DB_UP"

if [ "$DB_UP" = "yes" ]; then
    if command -v pg_isready >/dev/null 2>&1; then
        DB_READY="no"
        if pg_isready -h 127.0.0.1 -p 5432 -U bot -d moj_bot_sistem >/dev/null 2>&1; then
            DB_READY="yes"
        fi
        check "pg_isready" "$DB_READY"
    else
        # fallback: probe kroz python
        DB_READY="no"
        if .venv/bin/python -c "import asyncio; from src.config import load_config; from src.database import get_engine; from sqlalchemy import text; 
async def _t():
    try:
        async with get_engine(load_config('config').database).connect() as c:
            await c.execute(text('SELECT 1'))
        print('ok')
    except Exception as e:
        print('ERR', e)
asyncio.run(_t())" 2>/dev/null | grep -q ok; then
            DB_READY="yes"
        fi
        check "SQL probe (SELECT 1)" "$DB_READY"
    fi
fi

echo ""
echo "=== 2. Botovi ==="

# Bot unit-ovi mogu biti u user scope (korisnik ih pokrece) ili u system
# scope (/etc/systemd/system, kako to radi setup-system.sh). Enumerisi stvarni
# scope u kojem su bot unit-ovi prisutni i proveravaj u tom scope-u.
SERVICES=""
BOT_SCOPE=""
for probe_scope in "--user" ""; do
    probe=$(systemctl $probe_scope list-units --type=service --all --no-legend --plain 2>/dev/null \
        | awk '{print $1}' | sed 's/\.service$//' | sort -u)
    if printf '%s\n' "$probe" | grep -qE '^(child-bot@|father-bot|godfather-bot)$'; then
        SERVICES="$probe"
        BOT_SCOPE="$probe_scope"
        break
    fi
done

HAS_CHILD="no"
HAS_FATHER="no"
HAS_GODFATHER="no"
CHILD_COUNT=0

for svc in $SERVICES; do
    case "$svc" in
        child-bot@*) HAS_CHILD="yes"; CHILD_COUNT=$((CHILD_COUNT + 1)) ;;
        father-bot) HAS_FATHER="yes" ;;
        godfather-bot) HAS_GODFATHER="yes" ;;
    esac
done

check "systemd: child-bot@* ($CHILD_COUNT u scope:${BOT_SCOPE:-system})" "$HAS_CHILD"
check "systemd: father-bot" "$HAS_FATHER"
check "systemd: godfather-bot" "$HAS_GODFATHER"

FATHER_UP="no"
if curl -s --connect-timeout 3 http://localhost:8001/health 2>/dev/null | grep -q '"status"'; then
    FATHER_UP="yes"
fi
check "Father /health (8001)" "$FATHER_UP"

echo ""
echo "=== 3. Web UI / API ==="

UI_UP="no"
if curl -s --connect-timeout 3 -o /dev/null -w "%{http_code}" http://localhost:8002/ 2>/dev/null | grep -qE "200|302|401"; then
    UI_UP="yes"
fi
check "Godfather UI (8002)" "$UI_UP"

GODFATHER_HEALTH="no"
if curl -s --connect-timeout 3 http://localhost:8002/health 2>/dev/null | grep -q '"status"'; then
    GODFATHER_HEALTH="yes"
fi
check "Godfather /health" "$GODFATHER_HEALTH"

echo ""
echo "======================================"
echo -e "  ${GREEN}$PASS PASS${NC} / ${RED}$FAIL FAIL${NC}"
echo "======================================"

if [ "$FAIL" -gt 0 ]; then
    exit 1
fi
exit 0
