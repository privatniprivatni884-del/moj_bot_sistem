# GLOSSARY.md — Code Quality Improvements (Sprint 1-6)

> **Izvor:** `/grill-with-docs` simulacija na osnovu:
> - `docs/superpowers/plans/2026-11-17-code-quality-implementation-plan.md`
> - `reports/2026-11-20-complete-project-analysis.md`
> - `docs/superpowers/backlog.md`
> - Commit `6f10d12` (main branch)

---

## 🎯 DEFINICIJA CILJA (Definition of Done)

| Sprint | Cilj | Metrika | Status (2026-11-20) |
|--------|------|---------|---------------------|
| **Sprint 1** | 0 R0401 cikličnih uvoza | `pylint --enable=R0401` = 0 | **79 R0401** 🔴 |
| **Sprint 2** | < 50 R0801 duplikata | `pylint --enable=R0801` < 50 | **207 R0801** 🔴 |
| **Sprint 3** | CC ≤ 10 za top 6 funkcija | `radon cc --min B` prolazi | **6 funkcija > 10** 🔴 |
| **Sprint 4** | Vulture=0, C0415<100, W0212<20 | Clean pylint | **Vulture=16, C0415=471, W0212=80** 🔴 |
| **Sprint 5** | Quality gates u CI | `scripts/ci.sh` + GH Actions | ❌ Nije |
| **Sprint 6** | BotOps Cost Dashboard SSE | Real-time SSE endpoint | 📋 Planirano |

---

## 📊 TRENUTNO STANJE (Commit 6f10d12)

### Code Quality Metrics

| Metrika | Vrednost | Cilj | Gap |
|---------|----------|------|-----|
| **R0401 Cyclic Imports** | 79 | 0 | +79 |
| **R0801 Duplicate Code** | 207 | < 50 | +157 |
| **C0415 Import outside toplevel** | 471 | < 100 | +371 |
| **W0212 Protected Access** | 80 | < 20 | +60 |
| **R0917 Too Many Arguments** | 65 | < 10 | +55 |
| **Vulture Dead Code (80%+)** | 16 | 0 | +16 |
| **Max Cyclomatic Complexity** | 35 | ≤ 10 | +25 |
| **Avg Cyclomatic Complexity** | 4.07 (A) | - | ✅ |
| **Pylint Score** | 9.34/10 | ≥ 9.0 | ✅ |

### Test Coverage

| Kategorija | Broj | Passed | Failed | Status |
|------------|------|--------|--------|--------|
| **BotOps (svi)** | 31 | 31 | 0 | ✅ |
| **Guardrails** | 12 | 12 | 0 | ✅ |
| **Cross-Template API/Analysis/Scheduler** | 8 | 8 | 0 | ✅ |
| **Experiment** | 6 | 0 | 6 | ❌ |
| **Assignment** | 8 | 2 | 6 | ❌ |
| **Cross-Template Experiment** | 10 | 1 | 9 | ❌ |
| **Cross-Bot Learning Integration** | 10 | 7 | 3 | ⚠️ |
| **Ukupno Unit** | ~2710 | ~2084 | ~626 | 🔴 23% fail rate |

---

## 🔴 KRITIČNI HOTOPSI (Top Priority Fixes)

### 1. Ciklični Uvozi — 79 R0401 (Sprint 1)

| Klaster | Moduli | Status |
|---------|--------|--------|
| **BotOps** | `cli.py` → `model_router.py` | 📋 |
| **src.bot.child** | `child` ↔ `handlers` ↔ `commands` ↔ `languages` | ✅ **Delimično rešeno** (shared/types.py kreiran) |
| **src.handlers** | `calendar` ↔ `schedule_override` | ✅ **Rešeno** (shared/scheduling.py) |
| **src.handlers** | `booking_core` ↔ `booking_utils` | 📋 |
| **src.handlers.edit** | `select` ↔ `submit` ↔ `change` | 📋 |
| **src.godfather.orchestrator** | `orchestrator` ↔ `lifecycle` | 📋 **S1-T8** |
| **src.father.routes** | `routes` → `fallback`, `outcomes`, `publisher`, `kb_review` | 📋 **S1-T9** |

**Završeni taskovi Sprint 1:**
- ✅ S1-T1: `src/shared/types.py` + `src/commands/types.py`
- ✅ S1-T2: Raskid `handlers` ↔ `commands.languages`
- ✅ S1-T3: Raskid `bot.child.utils` ↔ `commands.registry`
- ✅ S1-T4: `src/shared/scheduling.py` + `calendar_handlers.py`
- ✅ S1-T5: Raskid `calendar` ↔ `schedule_override`
- ✅ S1-T6 (novi): `handlers/bulk_import/shared.py` — raskid bulk_import ciklusa
- ✅ Test `test_father_events_route.py` — 7/7 passed (mock session fix)

**Preostali taskovi Sprint 1:**
- 📋 S1-T7: Flat `booking_core` + `booking_utils` → `booking/service.py`
- 📋 S1-T8: DI za `edit` select/submit/change
- 📋 **S1-T8**: Raskid `orchestrator` ↔ `lifecycle` (event bus / callback)
- 📋 **S1-T9**: Centralizovana route registracija `father/routes/__init__.py`
- 📋 **S1-T10**: Verifikacija `pylint --enable=R0401` = 0

---

### 2. BotOps Anomaly Detector — 12+ Pylint Issues (Sprint 1/4)

**Fajl:** `src/father/botops/anomaly.py` (353 linije)

| Issue | Count | Opis |
|-------|-------|------|
| **C0415** | 12 | Lazy imports u metodama: `_check_error_rates`, `_check_cost_spikes`, `_check_stale_kb`, `_check_booking_conflicts`, `_check_circuit_breakers` (sqlalchemy.select, BotRegistry, BotEvent, AiCostLog, get_sessionmaker, KnowledgeBase, Schedule, Appointment) |
| **E1121** | 2 | Pozivi sa previše argumenata: `get_sessionmaker()`, `human_queue.create_task()` |
| **W0611** | 6 | Unused imports: AsyncSession, TaskStatus, Schedule, text, ModelRouter |
| **R0401** | 1 | Ciklični uvoz `cli` → `model_router` |
| **C0121** | 4 | Singleton comparisons (`== True` umesto `is True`) |
| **W0404** | 2 | Reimports |

**Rešenje:** Premesti sve imports na toplevel, fix pozive, ukloni unused, raskid ciklusa.

---

### 3. BotOps Providers — 25+ Pylint Issues (Sprint 2/4)

**Fajl:** `src/father/botops/providers.py` (13,955 linija!)

| Issue | Count | Opis |
|-------|-------|------|
| **R0917** | 4 | Funkcije sa 10+ argumenata: `call_groq`, `call_openrouter`, `call_together`, `_parse_rate_limit_headers` |
| **W0212** | 20+ | Pristup `_private` atributima klijenata |
| **C0415** | 2 | Lazy imports: `groq.AsyncGroq`, `get_sessionmaker` |
| **W0719** | 4 | Broad exception handling |

**Rešenje:** `ProviderConfig` dataclass, public API na Provider klasama, toplevel imports.

---

### 4. Top 6 Najkompleksnijih Funkcija (Sprint 3)

| # | Funkcija | Fajl | CC | Ciljan | Plan |
|---|----------|------|----|--------|------|
| 1 | `interpret_experiment_result` | `power_agent_interpret.py:16` | 35 (E) | ≤ 10 | Extract: `parse_result`, `evaluate_metrics`, `format_output`, `check_thresholds` |
| 2 | `ModelRouter.get_available_model` | `botops/model_router.py:49` | 28 (D) | ≤ 10 | Extract: `filter_by_tier`, `check_health`, `select_optimal`, `build_response` |
| 3 | `apply_proposal` | `selfimprove/apply.py:63` | 27 (D) | ≤ 10 | Split: `validate_proposal`, `execute_changes`, `verify_result`, `rollback_on_failure` |
| 4 | `ai_monitor_loop` | `crews/father/monitor.py:62` | 26 (D) | ≤ 10 | Extract: `analyze_owner`, `analyze_clients`, `generate_recommendations`, `persist_results` |
| 5 | `compute_daily_analytics` | `selfimprove/crossbot_analytics.py:24` | 21 (D) | ≤ 10 | Decompose: `aggregate_visits`, `aggregate_revenue`, `aggregate_cancellations`, `compute_rates` |
| 6 | `build_context_vector` | `selfimprove/bandit_allocator.py:247` | 18 (C) | ≤ 10 | Extract: `encode_categorical`, `normalize_numeric`, `combine_features` |

---

### 5. Neprošle Testove — 626 failed (Infrastruktura)

| Test Suite | Failed | Root Cause |
|------------|--------|------------|
| **Experiment** | 6 | SQLite fixture/schema stripping, FK resolution |
| **Assignment** | 6 | SQLite fixture/schema stripping, FK resolution |
| **Cross-Template Experiment** | 9 | SQLite fixture/schema stripping, FK resolution |
| **Cross-Bot Learning** | 3 | `_apply_kb_update` koristi `bot_id` umesto `owner_id` + `source_bot_id` |

**Napomena:** Ovo su **pre-existing infrastrukturalni problemi** (ne posledice code quality fixova). Rešavaju se zasebno (Test Infrastructure sprint).

---

## ✅ ZAVRŠENO (Recent Wins)

| Task | Commit | Detalji |
|------|--------|---------|
| **BotOps Phase 1 & 2** | `eef29e9`, `80561b3`, `7c0a850`, `6f10d12` | Model Router, Guidance Engine, Anomaly Detector, Human Queue API + SSE + Telegram |
| **S1-T1..T6** | `464036d`..`4f95baa` | shared/types, scheduling, calendar_handlers, edit/shared, bulk_import/shared |
| **test_father_events_route.py** | Ova sesija | 7/7 tests passing (MockAsyncSession fix) |
| **test_botops_cross_bot_learning.py** | `278ff53` | 7/10 passing (similarity_threshold fix, MagicMock import) |
| **SI-5 v2-4/v2-5** | `0a19140` | Cross-template experiments + Dashboard UI (merged to main) |
| **Fallback split** | `ab7a947` | `fallback.py` 407→387 linija, `_run_detection` → `hooks.py` |

---

## 🗂️ KLJUČNI FAJLOVI ZA PROMENU (Sprint 1 Fokus)

### Kreirani (Shared Modules)
```
src/shared/
├── types.py              # Language, CommandType, MENU_LABELS, SpecData, CommandSpec
├── scheduling.py         # CalendarMode, ScheduleOverrideType, CalendarState, CalendarCallbacks
└── calendar_handlers.py  # Shared calendar utilities

src/commands/
└── types.py              # Re-export iz shared.types

src/handlers/
├── edit/
│   └── shared.py         # DI utilities za edit handlers
└── bulk_import/
    └── shared.py         # _get_owner_id, _get_owner_db_id, _format_errors
```

### Za Izmenu (Sprint 1 Preostalo)
```
src/godfather/orchestrator/
├── __init__.py           # Ukloni import lifecycle
└── lifecycle.py          # Event bus / callback pattern za health

src/father/routes/
├── __init__.py           # register_all_routes(app) funkcija
├── fallback.py           # Samo register_routes(app)
├── outcomes.py           # Samo register_routes(app)
├── publisher.py          # Samo register_routes(app)
├── kb_review.py          # Samo register_routes(app)
├── events.py             # Samo register_routes(app)
└── ...                   # Ostali route moduli
```

### Za Refaktoring (Sprint 2-4)
```
src/father/botops/
├── anomaly.py            # Toplevel imports, fix pozivi, ukloni unused
├── providers.py          # ProviderConfig dataclass, public API
├── model_router.py       # Extract metode iz get_available_model (CC 28→≤10)
├── cli.py                # Raskid cikličnog uvoza model_router
└── dataclasses.py        # Dodaj ProviderConfig

src/handlers/
├── booking/
│   └── service.py        # Merge booking_core + booking_utils (novi)
└── edit/
    ├── select.py         # DI pattern
    ├── submit.py         # DI pattern
    └── change.py         # DI pattern
```

---

## ⚠️ RIZICI I MITIGACIJE

| Rizik | Verovatnoća | Uticaj | Mitigacija |
|-------|-------------|--------|------------|
| Raskid cikličnih uvozi prelama funkcionalnost | Visoka | Visok | Testovi posle svake promene; feature branch + PR review |
| Refaktoring `providers.py` (13,955 linija) | Srednja | Visok | Inkrementalno: jedna klasa po commit, testiraj |
| Veliki broj C0415 (471) — vreme | Visoka | Nizak | Automatski alati (`autoflake`, `isort`) + ručno za složenije |
| CI gate-ovi prelomijo postojeći pipeline | Nizak | Visok | Prvo dodaj u `scripts/ci.sh` lokalno, testiraj, pa GH Actions |
| Test infrastruktura (626 failed) blokira CI | Visoka | Visok | Zaseban Test Infrastructure sprint, ne mešaj sa code quality |

---

## 📋 NAREDNI KORACI (Immediate Next Steps)

### Sprint 1 — Preostalo (3 taska)
1. **S1-T8**: Raskid `godfather.orchestrator` ↔ `lifecycle`
   - `lifecycle.py` ne sme uvoziti `orchestrator`
   - Event bus / callback pattern za `health` → `lifecycle` komunikaciju
   - `health.py` vraća status, `lifecycle.py` reaguje na callback

2. **S1-T9**: Centralizovana route registracija
   - `src/father/routes/__init__.py` → `register_all_routes(app)`
   - Svaki route modul eksportuje samo `register_routes(app)`
   - Ukloni cross-importove između route modula

3. **S1-T10**: Verifikacija
   - `pylint src/ --enable=R0401 --disable=all` → 0 grešaka
   - CI gate: `pylint --fail-under=9.0 --enable=R0401` prolazi

### Sprint 2 — Započeti
1. **S2-T1**: `src/commands/spec_base.py` — `BaseChildSpec` klasa
2. **S2-T6**: `src/father/botops/providers.py` — `ProviderConfig` dataclass
3. **S2-T7**: `src/father/botops/anomaly.py` — toplevel imports fix

---

## 🔗 VEZE NA DOKUMENTACIJU

| Dokument | Lokacija |
|----------|----------|
| Implementation Plan | `docs/superpowers/plans/2026-11-17-code-quality-implementation-plan.md` |
| Complete Analysis | `reports/2026-11-20-complete-project-analysis.md` |
| Backlog | `docs/superpowers/backlog.md` (sekcija `[2026-11-17] Code Quality Improvements`) |
| Test Infrastructure Analysis | `reports/2026-11-19-test-infrastructure-analysis.md` |
| Code Quality Comparison | `reports/2026-11-17-code-quality-comparison.md` |
| BotOps Phase 3 Plan | `docs/superpowers/plans/2026-11-19-botops-agent-phase3.md` |

---

## 📝 ADR Log (Architecture Decision Records)

| ADR | Tema | Odluka | Datum |
|-----|------|--------|-------|
| ADR-001 | Shared module pattern | Koristi `src/shared/` za zajedničke tipove umesto refaktoringa celih modula | 2026-11-17 |
| ADR-002 | BotOps priority | Fiksiraj BotOps ciklične uvoze prvo (novo, izolovano) | 2026-11-17 |
| ADR-003 | Test infrastructure | Ne mešaj test infrastructure fixove sa code quality sprintovima | 2026-11-19 |
| ADR-004 | Incremental commits | Svaki logički fix = zaseban commit sa deskriptivnom porukom | 2026-11-17 |

---

> **Napomena:** Ovaj GLOSSARY.md simulira izlaz `/grill-with-docs` komande iz PI agent skill seta (mattpocock/skills). Pravi `/grill-with-docs` u PI TUI bi vodio intervju (grilling rounds) i ostavljao ovaj fajl kao stateful papirnu trag.