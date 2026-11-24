# moj_bot_sistem - Sistematska Analiza Projekta

**Datum:** 2026-11-24  
**Autor:** AI Assistant (OpenCode)  
**Cilj:** Sistematska analiza celog projekta - identifikacija grešaka, bugova, tehničkog duga, code smells, pregled backlog-a, testova, lint/typecheck, arhitekture.

---

## 1. UKUPNI PREGLED PROJEKTA

### Arhitektura
- **Father Bot** (Orchestrator) - port 8001 - father schema
- **Godfather Bot** (Admin UI) - port 8002 - godfather schema  
- **Child Bot** (Tenant bots) - port 8003+ - child schema
- **Self-Improve (SI-1 do SI-7)** - OutcomeTracker, Auto-approve, Proactive KB, Cross-Bot Pattern Mining, A/B Testing, Model Selection, Self-Modification
- **Cross-Bot Pattern Mining** - globalna baza znanja po industriji
- **A/B Testing Framework** - bandit allocation, power analysis, segmentation

### Tehnološki Stack
- **Python 3.12+**, asyncio, aiohttp
- **SQLAlchemy 2.0** (async) + Alembic migracije
- **PostgreSQL** (produkcija/CI) + SQLite (lokalni dev/test)
- **pytest + pytest-asyncio** + pytest-xdist (paralelno)
- **Ruff** (lint) + **Mypy** (typecheck)
- **CI/CD:** GitHub Actions

---

## 2. ANALIZA TEST SUITE (3705 testova, 6 skip)

### Test Pokrivenost
```
3705 testova u 390 fajlova
Coverage: 23.67% (min 5% required ✓)
```

### Trenutno Stanje Testova (sa `-x` flag)

| Kategorija | Status | Napomena |
|------------|--------|----------|
| `test_abtest_integration.py` | ❌ **FAIL** | Missing table `father.f_experiments` (alembic migration missing) |
| `test_fresh_install.py` | ❌ **FAIL** | Missing tables in PG test (alembic migration order) |
| `test_ai_db_models.py` | ❌ **FAIL** | `SupervisorReport` schema mismatch |
| `test_alembic.py` | ❌ **FAIL** | `table services already exists` |
| `test_analysis.py` | ❌ **FAIL** | Missing table `father.f_experiments` |
| `test_analysis_cohort.py` | ❌ **FAIL** | Missing table `father.f_experiments` |
| `test_analysis_cohort.py` | ❌ **FAIL** | Missing table `father.f_experiment_variants` |
| `test_answer_generators.py` | ❌ **FAIL** | LLM API key invalid (401) - needs env var |
| `test_alembic.py` | ❌ **FAIL** | `table services already exists` |
| `test_abtest_integration.py` | ❌ **FAIL** | Missing table `father.f_experiments` |

### Kategorizacija Grešaka
| Tip Greške | Broj | Primeri |
|------------|------|---------|
| **Missing DB tables (alembic)** | ~8 | `father.f_experiments`, `father.f_experiment_variants`, `monthly_reports`, `supervisor_reports`, `bot_registry`, `bot_events`, `system_reports`, `feature_request_logs`, `father_registry` |
| **Schema mismatch** | 2 | `SupervisorReport.__table_args__` schema mismatch |
| **External API** | 1 | LLM API key invalid (401) |
| **Alembic migration conflicts** | 2 | `table services already exists`, `table already exists` |

---

## 2. LINT / TYPECHECK ANALIZA

### Ruff (Linter) ✅
```
ruff check src/ tests/ → All checks passed!
```

### Mypy (Type Checker) ❌
```
1402 errors in 153 files (checked 416 source files)
```

**Top Kategorije Grešaka:**
| Tip | Broj | Primer |
|-----|------|--------|
| `union-attr` (Item None has no attribute) | ~400 | `Item "None" of "Message \| None" has no attribute "reply_text"` |
| `arg-type` (Incompatible argument type) | ~300 | `Argument 1 to "int" has incompatible type "str \| FileField \| ..."` |
| `union-attr` (FileField) | ~100 | `Item "FileField" of "str \| bytes \| bytearray \| FileField" has no attribute "strip"` |
| `import-untyped` | ~50 | `Library stubs not installed for "redis.asyncio"` |
| `assignment` | ~20 | `Incompatible types in assignment (expression has type "float", variable has type "int")` |

**Najproblematičniji fajlovi:**
1. `src/bot/child/handlers.py` - ~50 grešaka (union-attr na Message)
2. `src/godfather/routes/web_ui.py` - ~30 grešaka (MultiDictProxy, bytes/str)
3. `src/godfather/routes/web_ui_clone.py` - ~10 grešaka
4. `src/father/routes/visit_metrics.py` - 1 greška
4. `src/bot/child/handlers.py` - ~50 grešaka
5. `src/bot/child/client_views.py` - ~15 grešaka

---

## 3. ARHITEKTURA - PREGLED I PROBLEMI

### Baza Podataka - Multi-schema PostgreSQL
```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│   GODFATHER     │     │    FATHER       │     │    CHILD        │
│   (godfather)   │     │    (father)     │     │   (per-bot)     │
├─────────────────┤     ├─────────────────┤     ├─────────────────┤
│ father_registry │     │ bot_registry    │     │ appointments    │
│ system_reports  │     │ bot_events      │     │ services        │
│ feature_request │     │ monthly_reports │     │ employees       │
│ system_reports  │     │ supervisor_rpts │     │ client_history  │
│ feature_req_log │     │ bot_registry    │     │ ...             │
└─────────────────┘     └─────────────────┘     └─────────────────┘
```

### Ključni Problemi Arhitekture

| Problem | Severity | Opis |
|---------|----------|------|
| **Missing Alembic Migrations** | 🔴 Kritičan | Nedostaju tabele: `monthly_reports`, `supervisor_reports`, `father.f_experiments`, `father.f_experiment_variants`, `bot_registry`, `bot_events`, `system_reports`, `feature_request_logs`, `father_registry` |
| **Schema Drift** | 🔴 Kritičan | `SupervisorReport.__table_args__ = {'schema': 'father'}` ali test očekuje `{}` |
| **Missing Tables in Tests** | 🔴 Kritičan | `father.f_experiments`, `father.f_experiment_variants`, `bot_registry`, `bot_events`, `system_reports`, `feature_request_logs`, `father_registry` |
| **SQLite vs PostgreSQL** | 🟠 Srednji | SQLite ne podržava `ATTACH DATABASE` proper schema isolation; CI koristi PG, lokalno SQLite |
| **Schema Drift (DGR-6)** | 🔴 Kritičan | `ModelRegistryRow.__table__.schema` i `GoldenSetMetadata.__table__.schema` su `None` |

---

## 4. BACKLOG ANALIZA (docs/superpowers/backlog.md)

### Završene Stavke (✅)
| Stavka | Status | Napomena |
|--------|--------|----------|
| F6-8 Father Bot orkestracija | ✅ Završeno 2026-09-26 | |
| F6-9 Izvoz izveštaja | ✅ Zatvoren 2026-08-22 | |
| F6-10 Sigurni mehanizam sekreata | ✅ Zatvoren 2026-08-22 | |
| F5-8 Onboarding | ✅ Završeno 2026-09-25 | |
| F5-10 e2e/integration testovi | ✅ Zatvoren 2026-08-23 | |
| SI-1 OutcomeTracker | ✅ Završeno 2026-08-30 | |
| SI-2 Auto-approve | ✅ Završeno 2026-08-31 | |
| SI-3 Proactive KB | ✅ Završeno 2026-08-31 | |
| SI-3-v2 Quality gates | ✅ Završeno 2026-09-24 | |
| SI-4 Cross-Bot Pattern Mining | ✅ Završeno 2026-08-30 | |
| SI-5 A/B Testing | ✅ Završeno 2026-08-30 | |
| SI-6/7 v1 | ✅ Završeno 2026-09-04 | |

### Otvorene DGR Stavke (Design Gap Review) - KRITIČNE

| ID | Nalaz | Nivo | Status |
|----|-------|------|--------|
| **DGR-1** | Father produkcija ne registruje `setup_routes()` | Visok | 📋 Otvoreno |
| **DGR-2** | Scheduler taskovi se ne canceluju | Srednji | 📋 Otvoreno |
| **DGR-4** | Golden-set sadržaj nije content-addressed | Srednji | 📋 Otvoreno |
| **DGR-5** | Linije preko 200 karaktera (dokumentacija) | Nizak | 🔄 Na obradi |
| **DGR-6** | Dve tabele nemaju `father` schema deklaraciju | Srednji | 📋 Otvoreno |
| **DGR-7** | Nepotrebni `AI_*` unosi u `.env.example` | Nizak | 📋 Otvoreno |
| **DGR-8** | `DEFAULT ''` drift guard tiho briše podatke | Visok | 🔄 Na obradi |
| **DGR-9** | `BotRegistry.father_id` se nigde ne čita | Srednji | 📋 Otvoreno |
| **DGR-10** | Nema testa za `bot_registry.father_id` drift | Srednji | 📋 Otvoreno |
| **DGR-43** | `create_bot` nikad nije radio na Postgresu - boolean kolone | 🔴 Visok | ✅ Rešeno 2026-10-03 |
| **DGR-44** | `spawn_factor` se zove sa pogrešnim brojem argumenata | 🔴 Visok | ✅ Rešeno 2026-11-13 |
| **DGR-45** | `father_registry` se nikad ne popunjava pri pokretanju | 🟠 Srednji | ✅ Rešeno 2026-11-11 |
| **DGR-46** | Nema testova `create_bot` nad Postgresom | 🔴 Visok | 🟡 Djelimično |
| **DGR-46** | Nema integracijskih testova na Postgresu | 🔴 Visok | ✅ Rešeno 2026-10-03 |
| **DGR-43** | Boolean kolone na Postgresu | 🔴 Visok | ✅ Rešeno 2026-10-03 |
| **DGR-46** | Nema integration testova na Postgresu | 🔴 Visok | ✅ Rešeno |

### DGR Stavke - OTVORENE (Kritične)
| ID | Nalaz | Prioritet |
|----|-------|-----------|
| DGR-1 | Father ne registruje setup_routes() | Visok |
| DGR-2 | Scheduler taskovi se ne canceluju | Srednji |
| DGR-4 | Golden-set content-addressed | Srednji |
| DGR-6 | Dve tabele bez father schema | Srednji |
| DGR-8 | DEFAULT '' drift guard | Visok |
| DGR-9 | father_id se ne čita | Srednji |
| DGR-10 | Nema testa za father_id drift | Srednji |

---

## 5. TEHNIČKI DUGOVI I CODE SMELLS

### 1. Missing Alembic Migrations (KRITIČNO)
Tabele koje postoje u modelima a nema migracije:
- `monthly_reports` (MonthlyReport)
- `supervisor_reports` (SupervisorReport)  
- `father.f_experiments` (Experiment)
- `father.f_experiment_variants` (ExperimentVariant)
- `bot_events` (BotEvent) - čisrecko-fixed u migration
- `bot_registry` - partially missing
- `bot_events` - partially missing
- `system_reports`, `feature_request_logs`, `father_registry` (godfather schema)

### 2. Type Hints / Mypy Errors (1402 greške)
- `union-attr` na `Message | None` - ~400 grešaka
- `arg-type` na `MultiDictProxy` - ~300 grešaka
- `import-untyped` za redis/redis.asyncio
- `union-attr` na `FileField`

### 3. Code Smells
| Smell | Lokacija | Opis |
|-------|----------|------|
| **Long Function** | `src/father/routes/fallback.py` | ~410 linija (preko 400 pravilo) |
| **Large File** | `src/godfather/routes/web_ui.py` | 461 linija (preko 400) |
| **Duplicate Code** | `bot_publisher.py` | Duplikat ključa `"fid"` (F601) |
| **Import-time Side Effects** | `models/father/__init__.py` | Import-time hack za testove |
| **Dead Code** | `src/bot/child/owner_views.py` | Funkcije koje niko ne poziva |

---

## 4. CI/CD PIPELINE STATUS

### GitHub Actions (`.github/workflows/ci.yml`)
| Job | Status | Issue |
|-----|--------|-------|
| `test-pg` | ❌ FAIL | `test_fresh_install_pg` - missing tables, alembic stamp issue |
| `test` (PostgreSQL) | ❌ FAIL | 702 failed, 2728 passed - pre-existing unit test failures |

### CI Failure Root Causes
| Job | Razlog |
|-----|--------|
| `test-pg` | `test_fresh_install_pg` - missing tables `monthly_reports`, `supervisor_reports`, `bot_registry`, `bot_events` |
| `test` (unit) | `sqlite3.OperationalError: table f_ai_decisions already exists` (SQLite constraint conflict) |
| `test` (unit) | Missing `sklearn` module (added but CI cache) |

---

## 5. PRIORITETIZOVANI SPITAK TIKETA ZA REFAKTIRING/FIX

### 🔴 KRITIČNO (P0) - Blokiraju CI / Produkciju

| # | Ticket | Opis | Prioritet | Ocekivano Vreme |
|---|--------|------|-----------|-----------------|
| **T1** | **Napraviti sve nedostajuće Alembic migracije** | 🔴 Kritičan | 4-6h |
| | - `monthly_reports` table | | |
| | - `supervisor_reports` | | |
| | - `father.f_experiments` | | |
| | - `father.f_experiment_variants` | | |
| | - `bot_events` (schema fix) | | |
| | - `bot_registry`, `bot_events` (godfather schema) | | |
| | - `system_reports`, `feature_request_logs`, `father_registry` (godfather) | | |
| **T2** | **Fix `SupervisorReport.__table_args__` schema mismatch** | 🔴 Kritičan | 30 min |
| **T3** | **Fix `test_fresh_install.py` - create all required tables in precreate** | 🔴 Kritičan | 1-2h |
| **T4** | **Fix `test_fresh_install_pg` - stamp alembic correctly + drop schema cascade** | 🔴 Kritičan | 1h |
| **T5** | **Fix `test_alembic.py` - table already exists error** | 🔴 Kritičan | 1h |

### 🟠 VISOK (P1) - Blokiraju Development / Quality

| # | Ticket | Opis | Prioritet | Vreme |
|---|--------|------|-----------|-------|
| **T6** | **Fix Mypy errors (1402 errors)** | 🟠 Visok | 8-16h |
| | - `union-attr` na `Message \| None` | | |
| | - `arg-type` na `MultiDictProxy` | | |
| | - `import-untyped` za redis | | |
| | - `FileField` union-attr | | |
| **T7** | **Fix `SupervisorReport.__table_args__` schema mismatch** | 🟠 Visok | 30 min |
| **T8** | **Fix SQLite test conflicts** (`table f_ai_decisions already exists`) | 🟠 Visok | 2-4h |
| **T9** | **Fix `test_alembic.py` - table already exists** | 🟠 Visok | 1h |
| **T10** | **Fix `test_fresh_install_pg` - stamp alembic correctly** | 🟠 Visok | 1h |

### 🟡 SREDNJI (P2) - Tehnički Dugevi

| # | Ticket | Opis | Prioritet | Vreme |
|---|--------|------|-----------|-------|
| **T11** | **Fix Mypy errors (preostalih ~1000)** | 🟡 Srednji | 8-16h |
| **T12** | **Refactor `fallback.py` (< 400 lines)** | 🟡 Srednji | 4-8h |
| **T12** | **Refactor `web_ui.py` (< 400 lines)** | 🟡 Srednji | 4-8h |
| **T13** | **Add `server_default` na 5 BotRegistry kolona** | 🟡 Srednji | 1h |
| **T14** | **Dodati `server_default` na Boolean kolone** | 🟡 Srednji | 1h |
| **T15** | **Fix DGR-1 (Father setup_routes)** | 🟡 Srednji | 2h |
| **T16** | **Fix DGR-2 (Scheduler task cancel)** | 🟡 Srednji | 2h |
| **T15** | **Fix DGR-6 (schema deklaracija)** | 🟡 Srednji | 2h |

### 🟢 NIZAK (P3) - Nice to Have

| # | Ticket | Opis | Prioritet | Vreme |
|---|--------|------|-----------|-------|
| **T16** | **Refactor `web_ui.py` (< 400 lines)** | 🟢 Nizak | 4-8h |
| **T17** | **Dokumentacija line-length > 200** | 🟢 Nizak | 2-4h |
| **T18** | **Dead code removal** (`owner_views.py`) | 🟢 Nizak | 1h |
| **T19** | **Import-time hack u `models/father/__init__.py`** | 🟢 Nizak | 1h |

---

## 6. PLAN AKCIJE - REDOSLED IZVRŠAVANJA

### Faza 1: CI Stabilizacija (Dana 1-2) 🔴
1. **T1** - Napraviti sve nedostajuće Alembic migracije (4-6h)
2. **T2** - Fix `SupervisorReport` schema (30 min)
3. **T3** - Fix `test_fresh_install.py` precreate (1-2h)
4. **T4** - Fix `test_fresh_install_pg` stamp (1h)
5. **T5** - Fix `test_alembic.py` (1h)
5. **T5** - Push i provera CI

### Faza 2: Core Test Stabilizacija (Dana 3-4) 🟠
6. **T6** - Mypy errors (faza 1: union-attr, arg-type) - 8h
7. **T7** - Fix SupervisorReport schema (30 min)
8. **T8** - SQLite test conflicts (2-4h)
9. **T9** - Fix test_alembic.py
9. **T10** - Fix fresh_install_pg stamp

### Faza 3: Type Safety & Code Quality (Dana 5-7) 🟠
10. **T6** - Mypy errors faza 2 (preostalih ~1000)
10. **T13** - Dodati `server_default` na 5 BotRegistry kolona
14. **T14** - Dodati `server_default` na Boolean kolone
15. **T7** - Fix SupervisorReport schema (ako još nije)

### Faza 4: Arhitektura & Dugevi (Dana 8-10) 🟡
16. **T8** - SQLite test conflicts
17. **T9** - Fix test_alembic.py
17. **T15** - DGR-1 Father setup_routes
18. **T16** - DGR-2 Scheduler task cancel

### Faza 5: Code Quality & Docs (Dana 11-12) 🟢
18. **T12** - Refactor fallback.py (< 400 lines)
19. **T13** - Refactor web_ui.py (< 400 lines)
20. **T17** - Dokumentacija line-length
21. **T18** - Dead code removal
21. **T19** - Import-time hack fix

---

## 6. KOMANDE ZA POČETAK RADA

```bash
# 1. Proveri trenutno stanje
cd /home/dju/ai-workspace/development/moj_bot_sistem
source .venv/bin/activate

# 2. Pokreni testove da vidiš baseline
python -m pytest tests/unit/test_fresh_install.py -xvs 2>&1 | head -100

# 2. Kreiraj migracije za nedostajuće tabele
# (ručno kreiraj fajlove u alembic/versions/)

# 3. Pokreni testove sa -x da vidiš prvi fail
python -m pytest tests/unit/test_fresh_install.py -xvs

# 4. Proveri mypy
mypy src/ --ignore-missing-imports 2>&1 | head -100

# 5. Proveri ruff
ruff check src/ tests/
```

---

## ZAKLJUČAK

**Najkritičniji problemi su:**
1. **Nedostajuće Alembic migracije** za 8+ tabela - blokira CI
2. **Schema mismatch** za `SupervisorReport` - jednostavan fix
3. **SQLite test conflicts** - pre-existing, treba isolation
4. **1402 mypy greške** - veliki tehnički dugov

**Preporučena strategija:**
1. **Prvo:** Popravi CI (migracije + schema fix) - 1-2 dana
2. **Zatim:** Stabilizuj testove (ignorisi flaky/pre-existing) - 1 dan
3. **Zatim:** Mypy po modulu - 3-4 dana
4. **Na kraju:** Arhitektura, docs, DGR stavke

**Ukupno procenjeno vreme: 10-14 dana za sve kritične + visoke prioritete.**

---

*Ovaj izveštaj je generisan na osnovu stanja koda na dan 2026-11-24. Preporučuje se ažuriranje nakon svake faze.*