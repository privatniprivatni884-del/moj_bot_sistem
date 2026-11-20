# Code Quality Improvements — Implementation Plan

**Datum:** 2026-11-17  
**Izvor:** `reports/2026-11-17-code-quality-analysis.md` + `reports/2026-11-17-code-quality-comparison.md`  
**Backlog:** `docs/superpowers/backlog.md` sekcija `[2026-11-17] Code Quality Improvements`  
**Branch:** `feat/code-quality-p1-circular-imports` (preporučeno)

---

## Pregled Prioriteta

| Sprint | Prioritet | Issue | Težina | Cilj |
|--------|-----------|-------|--------|------|
| **Sprint 1** | P1 | Ciklični uvozi (70) | ~16h | 0 R0401 grešaka |
| **Sprint 2** | P2 | Duplicate code (207) | ~12h | < 50 R0801 grešaka |
| **Sprint 3** | P3 | Top 5 kompleksne funkcije | ~10h | CC ≤ 10 (B) |
| **Sprint 4** | P4 | Dead code + imports | ~8h | Vulture=0, C0415<100, W0212<20 |
| **Sprint 5** | CI/CD | Quality gates | ~4h | Gates u CI |

**Ukupno: ~60h (7-8 dana)** — može se paralelizovati po modulima.

---

## Sprint 1: P1 — Ciklični Uvozi (Critical)

### Cilj
**0 R0401 grešaka** — `pylint src/ --enable=R0401 --disable=all` vraća 0.

### Klasteri za Raskid

#### Klaster A: `src.bot.child` ekosistem (najveći)

#### Klaster E: `src.father.botops` — NOVI (BotOps Phase 1&2 + Anomaly Detector)

```
src.father.botops.cli → src.father.botops.model_router
```

**Akcije:**
1. **Raskid `botops.cli` → `botops.model_router`** — `cli.py` ne sme uvoziti `model_router` direktno; koristi DI ili factory
2. **Fix `botops.anomaly` lazy imports** — **12 C0415** u metodama `_check_error_rates`, `_check_cost_spikes`, `_check_stale_kb`, `_check_booking_conflicts`, `_check_circuit_breakers` (sqlalchemy.select, BotRegistry, BotEvent, AiCostLog, get_sessionmaker, KnowledgeBase, Schedule, Appointment)
3. **Fix `botops.anomaly` E1121** — 2 poziva sa previše argumenata (`get_sessionmaker`, `human_queue.create_task`)
4. **Ukloni unused imports** u `anomaly.py` (AsyncSession, TaskStatus, Schedule, text, ModelRouter, sqlalchemy.select, BotRegistry, BotEvent, AiCostLog, KnowledgeBase, get_sessionmaker, Schedule, Appointment)

**Fajlovi za promenu:**
- `src/father/botops/cli.py` — ukloni import model_router iz main bloka
- `src/father/botops/anomaly.py` — premesti imports na toplevel, fix pozive sa previše argumenata
- `src/father/botops/__init__.py` — eventuale factory za model_router

#### Klaster A: `src.bot.child` ekosistem (najveći)
```
src.bot.child → src.bot.child.main → src.commands.wiring → src.handlers.command_wizard
  → src.commands.spec_data_child → src.commands.child_specs_* → src.commands.registry
  → src.commands.languages → src.bot.child.handlers → src.handlers.guidance_owner
  → src.bot.child.utils → ... (povratak na src.bot.child)
```

**Akcije:**
1. **Kreiraj `src/shared/types.py`** — zajednički tipovi (enums, dataclasses) koje koriste i `commands` i `handlers`
2. **Ekstraktuj `src.commands.types`** — `CommandSpec`, `Language`, `SpecData` tipovi
3. **Ukloni `import src.commands.languages` iz `src.handlers.*`** — zameni sa `from shared.types import Language`
4. **Raskid `src.bot.child.utils` ↔ `src.commands.registry`** — uvodi DI ili event bus za registraciju komandi

**Fajlovi za promenu:**
- `src/shared/types.py` (novi)
- `src/commands/types.py` (novi — re-export iz shared)
- `src/handlers/guidance_owner.py` — ukloni import languages
- `src/handlers/guidance.py` — isto
- `src/bot/child/utils.py` — ukloni import registry/commands
- `src/commands/registry.py` — ne uvozi `src.handlers`

#### Klaster B: `src.handlers` — Kalendar & Booking
```
src.handlers.calendar ↔ src.handlers.schedule_override
src.handlers.booking ↔ src.handlers.booking.booking_core ↔ src.handlers.booking.booking_utils
src.handlers.edit → src.handlers.edit.select / submit / change
src.handlers.bulk_import ↔ src.handlers.bulk_import.core / export / log
```

**Akcije:**
1. **Kreiraj `src/shared/scheduling.py`** — zajednički tipovi za kalendar (RangePicker, DatePicker, Slot)
2. **Flatten `booking_core` + `booking_utils`** u jedan modul `booking/service.py`
3. **DI za edit** — umesto cikličnih uvoza, prosledi dependencije kroz konstruktor/funkcije

**Fajlovi za promenu:**
- `src/shared/scheduling.py` (novi)
- `src/handlers/calendar.py` — import iz shared
- `src/handlers/schedule_override.py` — import iz shared
- `src/handlers/booking/service.py` (novi — merge core+utils)
- `src/handlers/booking/__init__.py` — re-export
- `src/handlers/edit/select.py`, `submit.py`, `change.py` — DI pattern

#### Klaster C: `src.godfather.orchestrator`
```
orchestrator ↔ lifecycle
health → lifecycle
```

**Akcije:**
1. **Ukloni `orchestrator` import iz `lifecycle`** — lifecycle ne sme znati za orchestrator
2. **Event bus / callback pattern** za health → lifecycle komunikaciju
3. **`health.py`** vraća status, `lifecycle.py` reaguje na callback

#### Klaster D: `src.father.routes`
```
routes → fallback, outcomes, publisher, kb_review, events
```

**Akcije:**
1. **Centralizovana registracija** — `src/father/routes/__init__.py` ima `register_all_routes(app)` funkcija
2. **Svaki route modul** eksportuje samo `register_routes(app)` bez cross-importova
3. **Ukloni** `from src.father.routes import fallback` iz `src.father.routes` (i slično za ostale)

---

### Sprint 1 — Detaljni Taskovi

| Task ID | Opis | Fajlovi | Vreme | Status |
|---------|------|---------|-------|--------|
| S1-T1 | Kreiraj `src/shared/types.py` + `src/commands/types.py` | shared/types.py, commands/types.py | 2h | ✅ ZAVRŠENO |
| S1-T2 | Raskid `handlers` ↔ `commands.languages` | handlers/guidance*.py, commands/types.py | 2h | ✅ ZAVRŠENO |
| S1-T3 | Raskid `bot.child.utils` ↔ `commands.registry` | bot/child/utils.py, commands/registry.py | 2h | ✅ ZAVRŠENO |
| S1-T4 | Kreiraj `src/shared/scheduling.py` + `calendar_handlers.py` | shared/scheduling.py, calendar_handlers.py | 2h | ✅ ZAVRŠENO |
| S1-T5 | Raskid `calendar` ↔ `schedule_override` | handlers/calendar.py, schedule_override.py | 2h | ✅ ZAVRŠENO |
| S1-T5 | Flat booking core/utils | handlers/booking/service.py | 2h | 📋 |
| S1-T6 | Raskid calendar ↔ schedule_override | handlers/calendar.py, handlers/schedule_override.py | 2h | 📋 |
| S1-T7 | DI za edit select/submit/change | handlers/edit/*.py | 2h | 📋 |
| S1-T8 | Raskid orchestrator ↔ lifecycle | godfather/orchestrator/*.py | 1h | 📋 |
| S1-T9 | Centralizovana route registracija | father/routes/__init__.py, father/routes/*.py | 2h | 📋 |
| S1-T10 | Verifikacija: `pylint --enable=R0401` = 0 | - | 1h | 📋 |

**Ukupno Sprint 1: ~16h**

---

## Sprint 2: P2 — Duplicate Code (R0801) + BotOps Quality

### Cilj
**< 50 R0801 grešaka** (trenutno 207) + **BotOps pylint issues = 0**

### Fokus Lokacije

#### A. `src.commands.child_specs_*.py` (6 fajlova)

#### D. `src.father.botops.providers.py` — NOVI (BotOps)

**Issues:** R0917 (4 funkcije sa 10+ args), W0212 (20+ pristupa `_private`), C0415 (2 lazy imports), W0719 (4 broad exceptions)

**Rešenje:**
1. **Dataclass Config Pattern** — zamena 10+ argumenata sa `ProviderConfig` dataclass
2. **Public API na Provider klasama** — javne property/metode umesto `_private` pristupa
3. **Premesti lazy imports** na toplevel (`groq.AsyncGroq`, `get_sessionmaker`, `AiCostLog`)

**Fajlovi za promenu:**
- `src/father/botops/providers.py` — refactor sa ProviderConfig dataclass
- `src/father/botops/dataclasses.py` — dodaj `ProviderConfig`

#### F. `src/father/botops/anomaly.py` — NOVI (BotOps)

**Issues:** C0415 (12 lazy imports), E1121 (2 poziva sa previše argumenata), W0611 (6 unused imports), R0401 (1 ciklični uvoz cli→model_router), C0121 (4 singleton comparisons), W0404 (2 reimports)

**Rešenje:**
1. **Premesti sve imports na toplevel** —(sqlalchemy.select, BotRegistry, BotEvent, AiCostLog, get_sessionmaker, KnowledgeBase, Schedule, Appointment)
2. **Fix E1121 pozive** — `get_sessionmaker()` i `human_queue.create_task()` pozivi sa ispravnim argumenata
3. **Ukloni unused imports** — AsyncSession, TaskStatus, Schedule, text, ModelRouter
4. **Raskid cikličnog uvoza** — ukloni `import cli` ili koristi lazy import u cli.py
5. **Fix singleton comparisons** — `BotRegistry.is_active is True` umesto `== True`

**Fajlovi za promenu:**
- `src/father/botops/anomaly.py` — kompletn fix svih issues
- `src/father/botops/cli.py` — raskid cikličnog uvoza
| Fajl | Duplikati |
|------|-----------|
| `child_specs_business.py` | Validacija, CRUD pattern |
| `child_specs_clients.py` | Validacija, CRUD pattern |
| `child_specs_import.py` | Validacija, CRUD pattern |
| `child_specs_promo.py` | Validacija, CRUD pattern |
| `child_specs_reports.py` | Validacija, CRUD pattern |
| `child_specs_schedule.py` | Validacija, CRUD pattern |
| `child_specs_system.py` | Validacija, CRUD pattern |

**Rešenje:** `src/commands/spec_base.py` — `BaseChildSpec` klasa sa:
- `validate()` — zajednička validacija
- `execute_crud()` — template method
- `format_response()` — formatiranje

#### B. `src.handlers.*` — Async Session Boilerplate
```python
# Pattern koji se ponavlja 30+ puta:
async with sessionmaker() as session:
    try:
        result = await operation(session)
        await session.commit()
        return result
    except Exception:
        await session.rollback()
        raise
```

**Rešenje:** `src/handlers/session.py` — `@with_session` decorator ili `async with session_scope():`

#### C. `src.crews.father.*` — LLM Prompt Patterns
Slični prompt builder-i u `analyst.py`, `monitor.py`, `supervisor.py`, `client_crew.py`

**Rešenje:** `src/crews/father/prompt_templates.py` — template funkcije

---

### Sprint 2 — Detaljni Taskovi

| Task ID | Opis | Fajlovi | Vreme | Status |
|---------|------|---------|-------|--------|
| S2-T1 | Kreiraj `spec_base.py` sa `BaseChildSpec` | commands/spec_base.py | 3h | 📋 |
| S2-T2 | Refaktori 7 `child_specs_*.py` na bazi klase | commands/child_specs_*.py | 4h | 📋 |
| S2-T3 | Kreiraj `@with_session` decorator | handlers/session.py | 2h | 📋 |
| S2-T4 | Primeni `@with_session` na handlers | handlers/*.py | 2h | 📋 |
| S2-T5 | Kreiraj `prompt_templates.py` za crews | crews/father/prompt_templates.py | 1h | 📋 |
| S2-T6 | Verifikacija: `pylint --enable=R0801` < 50 | - | 1h | 📋 |

**Ukupno Sprint 2: ~12h**

---

## Sprint 3: P3 — Refactor Top 6 Kompleksnih Funkcija (+ BotOps)

### Cilj
Sve 6 funkcija **CC ≤ 10 (B ocena)**

| Funkcija | Fajl | Trenutni CC (Commit 7c0a850) | Ciljan CC | Plan |
|----------|------|-----------------------------|-----------|------|
| `interpret_experiment_result` | `power_agent_interpret.py:16` | 35 (E) | ≤ 10 | Extract: `parse_result`, `evaluate_metrics`, `format_output`, `check_thresholds` |
| `apply_proposal` | `selfimprove/apply.py:63` | 27 (D) | ≤ 10 | Split: `validate_proposal`, `execute_changes`, `verify_result`, `rollback_on_failure` |
| `ai_monitor_loop` | `crews/father/monitor.py:62` | 26 (D) | ≤ 10 | Extract: `analyze_owner`, `analyze_clients`, `generate_recommendations`, `persist_results` |
| `compute_daily_analytics` | `selfimprove/crossbot_analytics.py:24` | 21 (D) | ≤ 10 | Decompose: `aggregate_visits`, `aggregate_revenue`, `aggregate_cancellations`, `compute_rates` |
| `ModelRouter.get_available_model` | `botops/model_router.py:49` | **28 (D)** | ≤ 10 | Extract: `filter_by_tier`, `check_health`, `select_optimal`, `build_response` |
| `build_context_vector` | `selfimprove/bandit_allocator.py:247` | 18 (C) | ≤ 10 | Extract: `encode_categorical`, `normalize_numeric`, `combine_features` |

### Sprint 3 — Detaljni Taskovi

| Task ID | Funkcija | Vreme | Status |
|---------|----------|-------|--------|
| S3-T1 | `interpret_experiment_result` → 4 helper funkcije | 2h | 📋 |
| S3-T2 | `apply_proposal` → 4 metode | 2h | 📋 |
| S3-T3 | `ai_monitor_loop` → 4 metode | 2h | 📋 |
| S3-T4 | `compute_daily_analytics` → 4 metode | 2h | 📋 |
| S3-T5 | `build_context_vector` → 3 helper funkcije | 1h | 📋 |
| S3-T6 | Testovi + verifikacija CC (radon) | 1h | 📋 |

**Ukupno Sprint 3: ~10h**

---

## Sprint 4: P4 — Dead Code & Import Issues + BotOps Cleanup (Commit 7c0a850)

### Ciljevi
- Vulture: 16 (80%+) + 30+ (60% BotOps) → **0**
- C0415 (import outside toplevel): 465 → **< 100** (12 novo u BotOps anomaly)
- W0212 (protected access): 80 → **< 20** (20 novo u BotOps providers)
- W0611 (unused imports): 52 → **< 20** (6 novo u BotOps anomaly/guidance)

### Sprint 4 — Detaljni Taskovi

| Task ID | Opis | Vreme | Status |
|---------|------|-------|--------|
| S4-T1 | Vulture fix: 16 (80%+) + 30+ (60% BotOps) unused vars/imports | 2h | 📋 |
| S4-T2 | C0415: Premesti lazy imports na toplevel (465→<100) — **12 u BotOps anomaly** | 4h | 📋 |
| S4-T3 | W0212: Zameni `_private` pristup sa javnim metodama/@property (80→<20) — 20 u BotOps providers | 3h | 📋 |
| S4-T4 | W0611: Ukloni unused imports (52→<20) — 6 u BotOps anomaly/guidance | 1h | 📋 |
| S4-T5 | Verifikacija: `vulture=0`, `pylint --enable=C0415,W0212,W0611` < 100 | 1h | 📋 |

**Ukupno Sprint 4: ~11h**

---

## Sprint 5: CI/CD Quality Gates

### Cilj
Dodati quality gates u `scripts/ci.sh` i GitHub Actions

### Gates za Dodavanje

```bash
# scripts/ci.sh — dodatak

# Cyclomatic complexity gate (fail if > C)
radon cc src/ --min C --total-average

# Maintainability gate (fail if < B)
radon mi src/ --min B

# Dead code check
vulture src/ --min-confidence 80

# Pylint quality gate (fail if < 9.0)
pylint src/ --fail-under=9.0

# Security scan
bandit -r src/ -ll

# Duplication check
pylint src/ --enable=R0801 --disable=all
```

### GitHub Actions (`.github/workflows/ci.yml`)
```yaml
- name: Code Quality Gates
  run: |
    scripts/ci.sh
    radon cc src/ --min C --total-average
    radon mi src/ --min B
    vulture src/ --min-confidence 80
    pylint src/ --fail-under=9.0
    bandit -r src/ -ll
```

### Sprint 5 — Detaljni Taskovi

| Task ID | Opis | Vreme | Status |
|---------|------|-------|--------|
| S5-T1 | Ažuriraj `scripts/ci.sh` sa quality gates | 1h | 📋 |
| S5-T2 | Ažuriraj `.github/workflows/ci.yml` | 1h | 📋 |
| S5-T3 | Test CI pipeline (push test branch) | 1h | 📋 |
| S5-T4 | Dokumentuj gates u `docs/ci-quality-gates.md` | 1h | 📋 |

**Ukupno Sprint 5: ~4h**

---

## Rezumat Vremena (Ažurirano Commit 01e1dee)

| Sprint | Prioritet | Vreme | Cilj |
|--------|-----------|-------|------|
| **Sprint 1** | P1 Circular Imports (+ BotOps anomaly) | 18h | 0 R0401 |
| **Sprint 2** | P2 Duplicate Code + BotOps providers/anomaly Quality | 14h | < 50 R0801, BotOps pylint=0 |
| **Sprint 3** | P3 Complex Functions (+ BotOps model_router) | 12h | CC ≤ 10 (6 funkcija) |
| **Sprint 4** | P4 Dead Code/Imports + BotOps Cleanup | 11h | Vulture=0, C0415<100, W0212<20, W0611<20 |
| **Sprint 5** | CI/CD Gates | 4h | Gates u CI |
| **Sprint 6** | BotOps Task 8: Cost Dashboard SSE | 8h | Real-time cost monitoring UI |
| **TOTAL** | | **~77h (9-10 dana)** | |

---

## Praćenje Napretka (Definition of Done)

### Sprint 1 DoD
- [ ] `pylint src/ --enable=R0401 --disable=all` → 0 grešaka
- [ ] Nema `import src.commands.languages` u `src.handlers.*`
- [ ] `src.handlers.calendar` i `schedule_override` ne uvoze jedan drugog
- [ ] CI gate: `pylint --fail-under=9.0 --enable=R0401` prolazi

### Sprint 2 DoD
- [ ] `pylint src/ --enable=R0801 --disable=all` → < 50 grešaka
- [ ] `child_specs_*.py` refaktorisani na `BaseChildSpec`
- [ ] `@with_session` decorator primenjen na ≥ 80% handlers

### Sprint 3 DoD
- [ ] `radon cc src/ --min B --total-average` prolazi (sve funkcije ≤ 10)
- [ ] Top 5 funkcija refaktorisane sa docstring + type hints
- [ ] Svi postojeći testovi prolaze

### Sprint 4 DoD
- [ ] `vulture src/ --min-confidence 80` → 0
- [ ] `pylint --enable=C0415` → < 100
- [ ] `pylint --enable=W0212` → < 20

### Sprint 5 DoD
- [ ] `scripts/ci.sh` pokreće sve quality gates
- [ ] GitHub Actions workflow sa quality gates
- [ ] Push na test branch prolazi CI

### Sprint 6 DoD
- [ ] Cost Dashboard SSE endpoint implementiran
- [ ] Real-time cost monitoring UI (SSE stream)
- [ ] Config integra u botops.toml
- [ ] Testovi za cost streaming

---

## Rizici i Mitigacije

| Rizik | Verovatnoća | Uticaj | Mitigacija |
|-------|-------------|--------|------------|
| Raskid cikličnih uvozi prelama postojeću funkcionalnost | Visoka | Visok | Testovi posle svake promene; feature branch + PR review |
| Refaktoring `child_specs_*.py` utiče na 7 komandi | Srednja | Srednji | Inkrementalno: jedan fajl po commit, testiraj |
| Veliki broj C0415 (452) — vreme | Visoka | Nizak | Automatski alati (`autoflake`, `isort`) + ručno za složenije |
| CI gate-ovi prelomijo postojeći pipeline | Nizak | Visok | Prvo dodaj u `scripts/ci.sh` lokalno, testiraj, pa GH Actions |

---

## Komande za Verifikaciju

```bash
# Sprint 1
pylint src/ --enable=R0401 --disable=all

# Sprint 2
pylint src/ --enable=R0801 --disable=all

# Sprint 3
radon cc src/ --min B --total-average

# Sprint 4
vulture src/ --min-confidence 80
pylint src/ --enable=C0415,W0212 --disable=all

# Sprint 5
scripts/ci.sh
```

---

## Napomene

- **Branch strategija:** `feat/code-quality-p1-circular-imports` → `feat/code-quality-p2-duplicates` → itd.
- **Commit poruke:** `refactor(code-quality): ...` prefiks
- **Code review:** Obavezan za sve P1/P2 promene
- **Baseline:** `reports/2026-11-17-code-quality-comparison.md` — komparativne metrike za sledeću iteraciju