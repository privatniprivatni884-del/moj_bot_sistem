# PLAN AKCIJE — moj_bot_sistem

**Cilj:** Stabilizovati CI, eliminisati kritične bugove, postići type safety, rešiti DGR iteme

---

## 🔴 FAZA 1: CI Stabilizacija (1-2 dana) — **GLAVNI AGENT**

| # | Task | Status | Komanda/Verifikacija |
|---|------|--------|---------------------|
| **T1** | Kreirati 9 nedostajućih Alembic migracija | ⬜ | `alembic revision --autogenerate -m "..."` × 4 |
| **T2** | Fix `SupervisorReport` schema mismatch | ⬜ | Izmena u `reporting_models.py` + test |
| **T3** | Fix `test_fresh_install.py` precreate | ⬜ | Dodati tabele u fixture |
| **T4** | Fix `test_fresh_install_pg` stamp + cascade | ⬜ | `alembic stamp head` u precreate |
| **T5** | Fix `test_alembic.py` idempotentnost | ⬜ | `checkfirst=True` / `IF NOT EXISTS` |

**Definition of Done:**
- [ ] `pytest tests/unit/test_fresh_install.py -xvs` ✅
- [ ] `pytest tests/unit/test_fresh_install_pg -xvs` ✅ (sa PG)
- [ ] `pytest tests/unit/test_alembic.py -xvs` ✅
- [ ] CI `test-pg` job ✅

---

## 🟠 FAZA 2: Core Test Stabilizacija (2-3 dana) — **SUBAGENTI MOGUĆI**

| # | Task | Status | Subagent | Verifikacija |
|---|------|--------|----------|--------------|
| **T6** | Mypy Fase 1: `handlers.py` (~50 grešaka) | ⬜ | Agent A | `mypy src/bot/child/handlers.py` |
| **T6** | Mypy Fase 1: `web_ui.py` (~30 grešaka) | ⬜ | Agent B | `mypy src/godfather/routes/web_ui.py` |
| **T6** | Mypy Fase 1: `client_views.py` (~15 grešaka) | ⬜ | Agent C | `mypy src/bot/child/client_views.py` |
| **T7** | Verifikacija `SupervisorReport` schema | ⬜ | Glavni | Test posle T2 |
| **T8** | SQLite test isolation (unique DB/test) | ⬜ | Agent D | `pytest tests/unit -x` bez konflikata |
| **T9** | Fix `test_alembic.py` idempotentnost | ⬜ | Glavni | `pytest tests/unit/test_alembic.py -xvs` |

**Definition of Done:**
- [ ] Mypy greške: 1402 → < 500
- [ ] Unit testovi na SQLite prolaze bez `table already exists`
- [ ] `test_alembic.py` stabilan

---

## 🟠 FAZA 3: Type Safety & Code Quality (3-5 dana) — **SUBAGENTI MOGUĆI**

| # | Task | Status | Subagent | Verifikacija |
|---|------|--------|----------|--------------|
| **T10** | Mypy Fase 2: preostalih ~1000 grešaka | ⬜ | Paralelno po modulu | `mypy src/ --ignore-missing-imports` → 0 |
| **T11** | `server_default` na Boolean kolone | ⬜ | Glavni | Migracija + model fix |
| **T12** | Refactor `fallback.py` (< 400 linija) | ⬜ | Agent A | `wc -l src/father/routes/fallback.py` |
| **T13** | Refactor `web_ui.py` (< 400 linija) | ⬜ | Agent B | `wc -l src/godfather/routes/web_ui.py` |

**Definition of Done:**
- [ ] `mypy src/` → **0 grešaka**
- [ ] `fallback.py` < 400 linija
- [ ] `web_ui.py` < 400 linija

---

## 🟡 FAZA 4: Arhitektura & DGR (5-7 dana) — **GLAVNI AGENT (sekvencijalno)**

| # | Task | Status | Zavisnosti |
|---|------|--------|------------|
| **T14** | DGR-1: Father `setup_routes()` registracija | ⬜ | Faza 1 |
| **T15** | DGR-2: Scheduler task cancellation (timeout wait) | ⬜ | Faza 1 |
| **T16** | DGR-4: Golden-set content-addressed (SHA256) | ⬜ | Faza 3 |
| **T17** | DGR-6: Schema deklaracija na 2 tabele | ⬜ | T1 |
| **T18** | DGR-8: `DEFAULT ''` → `NULL` + validacija | ⬜ | T1 |
| **T19** | DGR-9/10: `father_id` — remove ili implementiraj | ⬜ | T1 |

**Definition of Done:**
- [ ] Svi DGR items resolved ili documented
- [ ] Graceful shutdown < 10s
- [ ] Golden-set versioning content-addressed

---

## 🟢 FAZA 5: Code Quality & Docs (Opciono)

| # | Task | Status |
|---|------|--------|
| **T20** | Dokumentacija line-length > 200 | ⬜ |
| **T21** | Dead code removal (`owner_views.py`) | ⬜ |
| **T22** | Import-time hack fix (`models/father/__init__.py`) | ⬜ |

---

## 📋 SUBAGENT STRATEGIJA — SUMMARY

| Faza | Paralelno (Subagent) | Sekvencijalno (Glavni) |
|------|---------------------|------------------------|
| 1 | — | T1, T2, T3, T4, T5 |
| 2 | T6×3 (handlers, web_ui, client_views), T8 | T7, T9 |
| 3 | T10 (po modulu), T12, T13 | T11 |
| 4 | — | T14-T19 |
| 5 | T20, T21, T22 | — |

---

## 🚀 START KOMANDE

```bash
cd /home/dju/moj_bot_sistem
source .venv/bin/activate

# Baseline
python -m pytest tests/unit/test_fresh_install.py -xvs 2>&1 | head -100

# T1 - Migracije
alembic revision --autogenerate -m "add monthly_reports supervisor_reports"
alembic revision --autogenerate -m "add father.f_experiments f_experiment_variants"
alembic revision --autogenerate -m "add godfather tables: system_reports feature_request_logs father_registry"
alembic revision --autogenerate -m "add bot_registry bot_events additional columns"

# Review generisanih fajlova u alembic/versions/
# Potom test
python -m pytest tests/unit/test_fresh_install.py -xvs
```

---

## ❓ OTVORENA PITANJA (Pre T1)

1. **`SupervisorReport` schema:** Ostaje `father` (model) ili ide u `child`? → **Preporuka: `father`, fix test**
2. **Subagenti od Faza 2?** → Da/Ne
3. **Staging PG baza za test migracija?** → Da/Ne

---

**Status:** Čeka potvrdu za početak Faza 1 (T1).