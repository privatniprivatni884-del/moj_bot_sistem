#!/bin/bash
# benchmark.sh - Health score za moj_bot_sistem (0-100)

PROJECT_DIR="/home/dju/ai-workspace/development/moj_bot_sistem"
SCORE=0
MAX=100

echo "=== Benchmark: moj_bot_sistem ==="
echo ""

log() { echo "  $1"; }

# ---- 1. Testovi (max 20 poena) ----
echo "--- 1. Testovi (/20) ---"
if python -c "import pytest" 2>/dev/null; then
  OUTPUT=$(cd "$PROJECT_DIR" && python -m pytest -q 2>&1)
  TOTAL=$(echo "$OUTPUT" | grep -oP '\d+(?= passed)' | tail -1)
  if [ -n "$TOTAL" ] && [ "$TOTAL" -gt 0 ]; then
    POINTS=20
    log "✅ Testovi: $TOTAL passed → $POINTS/20"
    SCORE=$((SCORE + POINTS))
  else
    log "❌ Testovi: nema rezultata → 0/20"
  fi
else
  log "❌ Testovi: pytest nije instaliran → 0/20"
fi

# ---- 2. Pokrivenost kodom (max 15 poena) ----
echo "--- 2. Pokrivenost kodom (/15) ---"
COV=$(cd "$PROJECT_DIR" && python -m pytest --cov=src --cov-report=term-missing tests/ 2>&1 | grep TOTAL | awk '{print $4}' | tr -d '%')
if [ -n "$COV" ] && [ "$COV" -ge 0 ] 2>/dev/null; then
  if [ "$COV" -ge 95 ]; then
    POINTS=15
  elif [ "$COV" -ge 90 ]; then
    POINTS=12
  elif [ "$COV" -ge 85 ]; then
    POINTS=9
  elif [ "$COV" -ge 80 ]; then
    POINTS=6
  elif [ "$COV" -ge 70 ]; then
    POINTS=3
  else
    POINTS=0
  fi
  log "✅ Pokrivenost: $COV% → $POINTS/15"
  SCORE=$((SCORE + POINTS))
else
  log "❌ Pokrivenost: nije izračunata → 0/15"
fi

# ---- 3. Lint / Kvalitet koda (max 10 poena) ----
echo "--- 3. Lint / Kvalitet (/10) ---"
LINT=10
RUFF_OUTPUT=$(cd "$PROJECT_DIR" && ruff check src/ 2>&1)
RUFF_ERRORS=$(echo "$RUFF_OUTPUT" | grep -cP "E[0-9]{3}|F[0-9]{3}|I[0-9]{3}" 2>/dev/null || true)
RUFF_ERRORS=${RUFF_ERRORS:-0}
RUFF_ERRORS=$((RUFF_ERRORS + 0))
if [ "$RUFF_ERRORS" -gt 0 ] 2>/dev/null; then
  LINT=$((LINT - RUFF_ERRORS))
  [ "$LINT" -lt 0 ] && LINT=0
  log "⚠️ Lint: $RUFF_ERRORS grešaka → $LINT/10"
else
  log "✅ Lint: čist → $LINT/10"
fi
SCORE=$((SCORE + LINT))

# ---- 4. Fajlovi > 400 linija (max 10 poena) ----
echo "--- 4. Veličina fajlova (/10) ---"
BIG_FILES=$(find "$PROJECT_DIR/src" -name "*.py" -not -path "*/node_modules/*" -exec wc -l {} + 2>/dev/null | sort -rn | awk '$1 > 400' | grep -c "\.py$" || true)
BIG_FILES=${BIG_FILES:-0}
BIG_FILES=$((BIG_FILES + 0))
if [ "$BIG_FILES" -eq 0 ]; then
  POINTS=10
  log "✅ Svi fajlovi su <= 400 linija → $POINTS/10"
elif [ "$BIG_FILES" -le 3 ]; then
  POINTS=6
  log "⚠️ $BIG_FILES fajlova > 400 linija → $POINTS/10"
elif [ "$BIG_FILES" -le 7 ]; then
  POINTS=3
  log "⚠️ $BIG_FILES fajlova > 400 linija → $POINTS/10"
else
  POINTS=0
  log "❌ $BIG_FILES fajlova > 400 linija → $POINTS/10"
fi
SCORE=$((SCORE + POINTS))

# ---- 5. Pravila i konfiguracija (max 10 poena) ----
echo "--- 5. Pravila i konfiguracija (/10) ---"
RULES=0
[ -f "$PROJECT_DIR/AGENTS.md" ] && RULES=$((RULES + 2)) && log "✅ AGENTS.md (+2)"
[ -d "$PROJECT_DIR/.opencode/rules" ] && RULES=$((RULES + 2)) && log "✅ .opencode/rules/ (+2)"
[ -f "$PROJECT_DIR/pyproject.toml" ] && RULES=$((RULES + 2)) && log "✅ pyproject.toml (+2)"
[ -f "$PROJECT_DIR/.env.example" ] && RULES=$((RULES + 2)) && log "✅ .env.example (+2)"
[ -f "$PROJECT_DIR/.gitignore" ] && RULES=$((RULES + 2)) && log "✅ .gitignore (+2)"
SCORE=$((SCORE + RULES))

# ---- 6. Backup (max 10 poena) ----
echo "--- 6. Backup (/10) ---"
BACK=0
if [ -f "$PROJECT_DIR/scripts/backup.sh" ]; then
  BACK=$((BACK + 4))
  log "✅ backup.sh postoji (+4)"
fi
if crontab -l 2>/dev/null | grep -q "moj_bot_sistem/scripts/backup"; then
  BACK=$((BACK + 3))
  log "✅ Cron job aktivan (+3)"
else
  log "⚠️ Cron job nije aktivan"
fi
if [ -d "$PROJECT_DIR/backups" ] && [ "$(ls -A "$PROJECT_DIR/backups" 2>/dev/null)" ]; then
  BACK=$((BACK + 3))
  log "✅ Backupovi postoje (+3)"
else
  log "⚠️ Nema backupova"
fi
SCORE=$((SCORE + BACK))

# ---- 7. Deployment (max 10 poena) ----
echo "--- 7. Deployment (/10) ---"
DEP=0
[ -f "$PROJECT_DIR/scripts/deploy.sh" ] && DEP=$((DEP + 4)) && log "✅ deploy.sh (+4)"
[ -f "$PROJECT_DIR/scripts/restore.sh" ] && DEP=$((DEP + 3)) && log "✅ restore.sh (+3)"
[ -d "$PROJECT_DIR/scripts/systemd" ] && DEP=$((DEP + 3)) && log "✅ systemd/ (+3)"
SCORE=$((SCORE + DEP))

# ---- 8. Package health (max 10 poena) ----
echo "--- 8. Zavisnosti (/10) ---"
PKG=10
OUTDATED=$(cd "$PROJECT_DIR" && pip list --outdated 2>/dev/null | grep -cP "^\S+" || true)
OUTDATED=${OUTDATED:-0}
OUTDATED=$((OUTDATED + 0))
if [ "$OUTDATED" -gt 0 ] 2>/dev/null; then
  PKG=$((PKG - OUTDATED))
  [ "$PKG" -lt 0 ] && PKG=0
  log "⚠️ $OUTDATED outdated paketa → $PKG/10"
else
  log "✅ Sve zavisnosti ažurne → $PKG/10"
fi
SCORE=$((SCORE + PKG))

# ---- 9. Security (max 5 poena) ----
echo "--- 9. Security (/5) ---"
SEC=5
if grep -rE "(api[_-]?key|secret|passwd|password|token)\s*=\s*[\"'][^\"']+[\"']|sk-[A-Za-z0-9]{20,}" "$PROJECT_DIR/src" --include="*.py" 2>/dev/null | grep -v "config\|load_config\|def \|test_\|# " | head -5 | grep -q .; then
  SEC=$((SEC - 3))
  log "⚠️ Potencijalni secreti u kodu → -3"
fi
if [ -f "$PROJECT_DIR/.env" ]; then
  SEC=$((SEC - 2))
  log "⚠️ .env fajl u projektu → -2"
fi
[ "$SEC" -lt 0 ] && SEC=0
log "✅ Security: $SEC/5"
SCORE=$((SCORE + SEC))

# ---- Rezultat ----
echo ""
echo "═══════════════════════════════════"
echo "  UKUPNO: $SCORE/$MAX"
echo "═══════════════════════════════════"

if [ "$SCORE" -ge 90 ]; then
  echo "  Ocena: A (Odličan)"
elif [ "$SCORE" -ge 75 ]; then
  echo "  Ocena: B (Dobar)"
elif [ "$SCORE" -ge 60 ]; then
  echo "  Ocena: C (Solidan)"
elif [ "$SCORE" -ge 40 ]; then
  echo "  Ocena: D (Potrebna poboljšanja)"
else
  echo "  Ocena: F (Kritično)"
fi
echo "═══════════════════════════════════"
