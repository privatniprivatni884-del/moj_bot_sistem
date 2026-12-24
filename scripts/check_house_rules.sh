#!/usr/bin/env bash
# check_house_rules.sh - Kućni red: provere pre commit-a (quick) i pre merge-a (merge)
#   quick: hygiene (file-size, .env, secreti, coverage floor, ruff) — pre-commit hook
#   merge: full gate, dodatno proverava health-score >= 80 — pre merge-a
# Izlazni kod 0 = sve prošlo; 1 = ima kršenja.

set -uo pipefail

MODE="${1:-quick}"

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

PASS=0
FAIL=0

check() {
    local name="$1" ok="$2" detail="${3:-}"
    if [ "$ok" = "yes" ]; then
        echo "  [OK]   $name ${detail:+($detail)}"
        PASS=$((PASS + 1))
    else
        echo "  [FAIL] $name ${detail:+($detail)}"
        FAIL=$((FAIL + 1))
    fi
}

echo "=== Kućni red — provere (mod: $MODE) ==="

# 1. Veličina fajlova (src/*.py <= 400 linija)
BIG_FILES=$(find src -name "*.py" -not -path "*/node_modules/*" -exec wc -l {} + 2>/dev/null | sort -rn | awk '$1 > 400' | grep -c "\.py$" || true)
BIG_FILES=${BIG_FILES:-0}
BIG_FILES=$((BIG_FILES + 0))
if [ "$BIG_FILES" -eq 0 ]; then
    check "Veličina fajlova (src <= 400 linija)" "yes"
else
    BIG_LIST=$(find src -name "*.py" -exec wc -l {} + 2>/dev/null | sort -rn | awk '$1 > 400' | awk '{print $2}' | grep "\.py$" | head -5 | tr '\n' ' ')
    check "Veličina fajlova (src <= 400 linija)" "no" "$BIG_FILES fajla > 400: $BIG_LIST"
fi

# 2. .env nije git-trackovan
if git ls-files --error-unmatch .env >/dev/null 2>&1; then
    check ".env nije u gitu" "no"
else
    check ".env nije u gitu" "yes"
fi

# 3. Secreti (striktni pattern) — src, scripts i shell skripte u rootu.
#    Shell skripte su ranije bile van opsega: `BOT_MASTER_KEY="${VAR:-placeholder}"`
#    je prošao neprimećeno jer `src/` grep ne gleda *.sh.
#    Heuristika: ime promenljive sadrži key/secret/token/password itd. i vrednost je
#    literal sa bar jednom cifrom (placeholders i tokeni je uvek imaju), ili je
#    Telegram token / sk- ključ. Namerno ne hvata kratke čisto slovne vrednosti.
PII_PATTERN="(^|[^A-Za-z0-9_])([A-Za-z0-9_]*(api[_-]?key|secret|passwd|password|token|_key)[A-Za-z0-9_]*)[[:space:]]*=[[:space:]]*[\"'][^\"']*[0-9][^\"']*[\"']|[0-9]{8,10}:AA[A-Za-z0-9_-]{30,}|sk-[A-Za-z0-9]{20,}"
PII_HITS=$(
    {
        grep -riE "$PII_PATTERN" src scripts --include="*.py" --include="*.sh" 2>/dev/null
        grep -niE "$PII_PATTERN" ./*.sh 2>/dev/null
    } | grep -iv "config\|load_config\|def \|test_\|# " | head -5
)
if [ -n "$PII_HITS" ]; then
    check "Secreti (src, scripts, *.sh)" "no"
else
    check "Secreti (src, scripts, *.sh)" "yes"
fi

# 4. Health-score ledger (merge: poslednji skor >= 80; quick: ledger postoji)
if [ -f docs/health-score.md ] && rg -q "/100" docs/health-score.md 2>/dev/null; then
    SCORE=$(rg -oP "\d+(?=/100)" docs/health-score.md 2>/dev/null | tail -1)
    if [ "$MODE" = "merge" ]; then
        if [ "${SCORE:-0}" -ge 80 ] 2>/dev/null; then
            check "Health-score ledger (>= 80)" "yes" "score=$SCORE"
        else
            check "Health-score ledger (>= 80)" "no" "score=${SCORE:-?} < 80"
        fi
    else
        check "Health-score ledger (postoji)" "yes" "score=$SCORE (quick mod)"
    fi
else
    check "Health-score ledger" "no" "docs/health-score.md ne postoji ili nema skora"
fi

# 5. Coverage floor (definisan u pyproject.toml)
if rg -q "cov-fail-under=" pyproject.toml 2>/dev/null; then
    THRESH=$(rg -oP "cov-fail-under=\K\d+" pyproject.toml | head -1)
    check "Coverage floor (>= ${THRESH:-?})" "yes" "pyproject.toml"
else
    check "Coverage floor (>= ?)" "no" "nedostaje cov-fail-under u pyproject.toml"
fi

# 6. Ruff čisto
# Trazi ruff redom: RUFF_BIN (env) -> PATH -> .venv/bin -> python -m ruff
RUFF_CMD=""
if [ -n "${RUFF_BIN:-}" ] && [ -x "$RUFF_BIN" ]; then
    RUFF_CMD="$RUFF_BIN check"
elif command -v ruff >/dev/null 2>&1; then
    RUFF_CMD="ruff check"
elif [ -x "$DIR/.venv/bin/ruff" ]; then
    RUFF_CMD="$DIR/.venv/bin/ruff check"
elif [ -x "$DIR/.venv/bin/python" ] && "$DIR/.venv/bin/python" -m ruff --version >/dev/null 2>&1; then
    RUFF_CMD="$DIR/.venv/bin/python -m ruff check"
elif command -v python >/dev/null 2>&1 && python -m ruff --version >/dev/null 2>&1; then
    RUFF_CMD="python -m ruff check"
fi

if [ -n "$RUFF_CMD" ]; then
    if $RUFF_CMD >/dev/null 2>&1; then
        check "Ruff čist" "yes"
    else
        check "Ruff čist" "no"
    fi
else
    check "Ruff čist" "no" "ruff nije instaliran"
fi

# 7. Dokumentacija komandi usaglašena sa kodom
if python scripts/verify_commands.py >/dev/null 2>&1; then
    check "Komande dokumentovane (verify_commands)" "yes"
else
    check "Komande dokumentovane (verify_commands)" "no"
fi

# 8. UI labele — konzistentnost (PRILOG: DODATNE PROVERE LABELA)
if [ -x "$DIR/.venv/bin/python" ]; then
    if "$DIR/.venv/bin/python" scripts/check_labels.py >/dev/null 2>&1; then
        check "UI labele (check_labels.py)" "yes"
    else
        check "UI labele (check_labels.py)" "no"
    fi
else
    if python scripts/check_labels.py >/dev/null 2>&1; then
        check "UI labele (check_labels.py)" "yes"
    else
        check "UI labele (check_labels.py)" "no"
    fi
fi

# 9. Backup artefakti nikad u git-u (GR-2/F3.6) — config.tgz nosi .env u
#    plaintext-u, sql.gz šifrovane tokene; backups/ je gitignore-ovan, ova
#    provera hvta slučajni `git add -f` ili kopiju artefakta u tree.
BACKUP_ARTIFACTS=$(git ls-files 2>/dev/null | grep -E '\.(tgz|sql\.gz)$' | head -5 | tr '\n' ' ' || true)
if [ -z "$BACKUP_ARTIFACTS" ]; then
    check "Backup artefakti nisu u git-u (*.tgz/*.sql.gz)" "yes"
else
    check "Backup artefakti nisu u git-u (*.tgz/*.sql.gz)" "no" "$BACKUP_ARTIFACTS"
fi

echo ""
echo "=== Rezultat: PASS=$PASS FAIL=$FAIL ==="
if [ "$FAIL" -gt 0 ]; then
    echo ">>> Kućni red ima kršenja. Merge blokiran."
    exit 1
fi
echo ">>> Kućni red zadovoljen."
