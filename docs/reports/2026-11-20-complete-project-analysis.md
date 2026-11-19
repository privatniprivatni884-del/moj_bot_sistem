# Complete Project Analysis — 2026-11-20

**Commit:** `6f10d12` (feat(botops): Phase 2 Task 4 - Human Task Queue API + Telegram + SSE)  
**Branch:** `main` (up-to-date sa origin)  
**Datum analize:** 2026-11-20

---

## 1. EXECUTIVE SUMMARY

| Metrika | Vrednost | Status |
|---------|----------|--------|
| **Ukupno LINES OF CODE** | ~55,000 | ✅ |
| **Cyclomatic Complexity (avg)** | 4.07 (A) | ✅ Odlično |
| **Max CC** | 35 (E) - `interpret_experiment_result` | ⚠️ Treba refactor |
| **Pylint Score** | 9.34/10 | ✅ Odlično |
| **Dead Code (Vulture 80%+)** | 16 issues | ✅ Minimalno |
| **Test Coverage** | ~13-17% (unit) | ⚠️ Nisko |
| **Unit Tests** | 2710 passed / 626 failed | 🔴 Kritično |
| **Ciklični uvozi** | 79 (R0401) | 🔴 Visok |

---

## 2. IMPLEMENTACIONI STATUS (Commit 6f10d12)

### ✅ ZAVRŠENO - BotOps Phase 1 & 2

| Task | Commit | Status | Testovi |
|------|--------|--------|---------|
| **Phase 1: Model Router** | `eef29e9` | ✅ Završeno | 4-tier fallback, health checks, cost tracking |
| **Phase 2 Task 1: Guidance Engine** | `80561b3` | ✅ Završeno | Structured fallback + KB update |
| **Phase 2 Task 2: Fallback Integration** | `80561b3` | ✅ Završeno | Modified `/api/fallback` |
| **Phase 2 Task 3: Anomaly Detector** | `7c0a850` | ✅ Završeno | 6 anomaly types, HumanTask creation |
| **Phase 2 Task 4: Human Task Queue API + Telegram + SSE** | `6f10d12` | ✅ Završeno | CRUD, SSE, Telegram notifications |
| **Phase 2 Task 5: Client Assist API** | `5717317` | ✅ Završeno | POST /api/client-assist/ask, action buttons, auto-fix |
| **Phase 2 Task 6: Integration Tests** | `0464400` | ✅ Završeno | Full fallback flow, anomaly→Telegram, Client Assist, Human Queue |
| **Phase 2 Task 7: Config & Startup Update** | `01e1dee` | ✅ Završeno | botops.toml, startup.py, scheduler (anomaly every 10min) |
| **Phase 2 Task 8: Cost Dashboard SSE** | — | ⏳ **Pending** |

### 📁 BotOps Modul Struktura (14 fajlova)

```
src/father/botops/
├── __init__.py              # Exports
├── anomaly.py               # 353 lines - Anomaly Detector
├── cli.py                   # 469 lines - CLI demo
├── client_assist.py         # 138 lines - Client Assist API
├── config.py                # Config loader
├── dataclasses.py           # Data structures
├── db_check.py              # DB health check
├── guidance.py              # 718 lines - Guidance Engine
├── health_check.py          # Health endpoints
├── human_queue.py           # 193 lines - Human Task Queue
├── model_router.py          # 898 lines - Model Router
├── providers.py             # 13,955 lines - LLM Providers
├── startup.py               # Startup logic
└── __pycache__/
```

---

## 3. CODE QUALITY METRIKE (Commit 6f10d12)

### 3.1 Cyclomatic Complexity (Radon)

| Metrika | Vrednost | Ocena |
|---------|----------|-------|
| **Prosečna CC** | **4.07** | **A (Odlično)** |
| Blokovi analizirani | 1,937 | |
| Blokovi sa B+ | ~45 | |

### Top 10 Najkompleksnijih Funkcija

| # | Funkcija | Fajl | CC | Ocena |
|---|----------|------|----|-------|
| 1 | `interpret_experiment_result` | `power_agent_interpret.py:16` | **35** | **E** |
| 2 | `ModelRouter.get_available_model` | `botops/model_router.py:49` | **28** | **D** |
| 3 | `apply_proposal` | `selfimprove/apply.py:63` | **27** | **D** |
| 4 | `ai_monitor_loop` | `crews/father/monitor.py:62` | **26** | **D** |
| 5 | `compute_daily_analytics` | `selfimprove/crossbot_analytics.py:24` | **21** | **D** |
| 6 | `build_context_vector` | `selfimprove/bandit_allocator.py:247` | **18** | **C** |
| 7 | `chat_completion` | `groq_client.py:28` | **18** | **C** |
| 8 | `chat_completion` | `openrouter_client.py:23` | **17** | **C** |
| 9 | `analyze_escalation` | `crews/godfather/analyst.py:29` | **16** | **C** |
| 10 | `aggregate_results_by_template` | `selfimprove/cross_template_analysis.py:16` | **16** | **C** |

### 3.2 Maintainability Index

| Kategorija | Status |
|------------|--------|
| Svi fajlovi | **A (100-20)** ✅ |

### 3.3 Raw Metrics

| Metrika | Vrednost |
|---------|----------|
| **Total LOC** | ~55,500 |
| **Logical LOC (LLOC)** | ~30,500 |
| **Source LOC (SLOC)** | ~42,800 |
| **Comment Density** | ~2% ⚠️ Nisko |

### 3.4 Dead Code (Vulture 80%+)

**16 issues** (isti count od prethodne analize) - minimalno

### 3.5 Pylint (Global: 9.34/10)

| Issue | Count | Delta (vs prethodno) |
|-------|-------|---------------------|
| **C0415** Import outside toplevel | **471** | +19 |
| **R0801** Duplicate code | **207** | 0 |
| **W0212** Protected access | **80** | 0 |
| **R0401** Cyclic imports | **79** | +5 |
| **R0917** Too many args | **65** | +1 |
| **W0611** Unused import | **51** | -2 |

### 3.6 Cyclic Imports: **79 (R0401)**

| Klaster | Moduli |
|---------|--------|
| **BotOps** | `cli` → `model_router` |
| **src.bot.child** | `child` ↔ `handlers` ↔ `commands` ↔ `languages` |
| **src.handlers** | `calendar` ↔ `schedule_override`, `booking` core/utils |
| **src.godfather.orchestrator** | `orchestrator` ↔ `lifecycle` |
| **src.father.routes** | `routes` → `fallback`, `outcomes`, `publisher`, `kb_review` |

---

## 4. BOTOPS MODUL - DETALJNA ANALIZA

### 4.1 Model Router (`model_router.py` - 898 lines)

| Metrika | Vrednost |
|---------|----------|
| **CC Max** | 28 (`get_available_model`) ⚠️ |
| **MI** | 35.49 (A) |
| **Pylint Issues** | R0917 (4), W0212 (20+), C0415 (2) |

**Hotspot:** `get_available_model` (CC=28) - 4-tier fallback logika

### 4.2 Providers (`providers.py` - 13,955 lines!)

| Metrika | Vrednost |
|---------|----------|
| **CC Max** | 15 (C) |
| **MI** | 25.92 (A) |
| **Pylint Issues** | **25+** |

**Critical Issues:**
- **R0917**: 4 funkcije sa 10+ argumenata (`call_groq`, `call_openrouter`, `call_together`, `_parse_rate_limit_headers`)
- **W0212**: 20+ pristupa `_private` atributima klijenata
- **C0415**: 2 lazy imports (`groq.AsyncGroq`, `get_sessionmaker`)

### 4.3 Anomaly Detector (`anomaly.py` - 353 lines)

| Metrika | Vrednost |
|---------|----------|
| **CC Max** | 8 (B) |
| **MI** | 38.20 (A) |
| **Pylint Issues** | **12+** |

**Critical Issues:**
- **C0415**: 12 lazy imports u metodama
- **E1121**: 2 poziva sa previše argumenata
- **W0611**: 6 unused imports
- **R0401**: 1 ciklični uvoz (`cli` → `model_router`)

### 4.4 Human Queue (`human_queue.py` - 193 lines) ✅ NOVO

| Metrika | Vrednost |
|---------|----------|
| **Testovi** | **5/5 PASSED** ✅ |
| **API Endpoints** | GET/POST /api/human-tasks, PATCH, SSE stream |

### 4.5 Client Assist API (`client_assist.py` - 138 lines) ✅ NOVO

| Metrika | Vrednost |
|---------|----------|
| **Testovi** | **5/5 PASSED** ✅ |
| **API Endpoint** | POST /api/client-assist/ask |
| **Features** | Action buttons, auto-fix, client auth |

### 4.6 Guidance Engine (`guidance.py` - 718 lines)

| Metrika | Vrednost |
|---------|----------|
| **Testovi** | 5/5 PASSED ✅ |

---

## 5. TEST INFRASTRUKTURA - STANJE

### 5.1 Pregled Testova

| Kategorija | Fajlova | Procenat | Status |
|------------|---------|----------|--------|
| **Mock-only** | ~160 | 45% | ❌ Ne hvata FK/transakcije |
| **Real SQLite** | ~112 | 32% | ✅ Hvata FK/schema |
| **Hibridni** | ~80 | 23% | ⚠️ Delimično |
| **Integration/E2E** | 19 | 5% | ✅ Najvredniji |

### 5.2 Test Rezultati (Core Moduli)

| Test Suite | Passed | Failed | Errors | Status |
|------------|--------|--------|--------|--------|
| **BotOps (svi)** | **52** | 0 | 0 | ✅ **PASSED** |
| **Guardrails** | 12 | 0 | 0 | ✅ **PASSED** |
| **Cross-Template API/Analysis/Scheduler** | 8 | 0 | 0 | ✅ **PASSED** |
| **Experiment** | 0 | 6 | 0 | ❌ **FAILED** |
| **Assignment** | 2 | 6 | 0 | ❌ **FAILED** |
| **Cross-Template Experiment** | 1 | 9 | 0 | ❌ **FAILED** |
| **Cross-Template (osnovni)** | 2 | 1 | 0 | ⚠️ |

### 5.3 Global Test Suite

| Metrika | Vrednost |
|---------|----------|
| **Ukupno testova** | 3,345 |
| **Passed** | 2,710 |
| **Failed** | 626 |
| **Errors** | 163 |
| **Skipped** | 9 |

---

## 6. SQLITE vs POSTGRESQL - RAZLIKE

### Kritične razlike koje uzrokuju test greške

| Feature | SQLite | PostgreSQL | Impact |
|---------|--------|------------|--------|
| **JSONB `@>` contains** | ❌ | ✅ | `target_templates.contains()` puca na PG |
| **Advisory Locks** | ❌ | ✅ | Concurrency testovi ne rade |
| **Native ENUM** | TEXT+CHECK | Native | Enum comparison testovi |
| **Partitioned Tables** | ❌ | ✅ | `AiCostLog`, `BotEvent` |
| **Partial Indexes** | LIMITED | `WHERE` clause | Performance |
| **Native UUID** | TEXT | uuid type | ID generisanje |

---

## 7. TEHNIČKI DUGOVI - PRIORITETI

### P1 - KRITIČNO (Blokira produkciju)

| # | Issue | Fajlovi | Težina |
|---|-------|---------|--------|
| 1 | **Ciklični uvozi (79)** | 4 klastera + BotOps | 18h |
| 2 | **Failed testovi (Experiment, Assignment, Cross-Template)** | 12+ testova | 16h |
| 3 | **Providers.py - R0917/W0212 (25+ issues)** | `providers.py` | 12h |

### P2 - VISOKO

| # | Issue | Fajlovi | Težina |
|---|-------|---------|--------|
| 4 | **Anomaly.py - 12 C0415, 2 E1121, 6 W0611, R0401** | `anomaly.py` | 8h |
| 5 | **Model Router CC=28** | `model_router.py` | 4h |
| 5 | **Lazy imports (471 C0415)** | Širom koda | 8h |

### P3 - SREDNJE

| # | Issue | Težina |
|---|-------|--------|
| 7 | Duplicate code (207 R0801) | 12h |
| 8 | W0212 Protected access (80) | 8h |
| 9 | R0917 Too many args (65) | 6h |
| 10 | Dead code / Low comment density | 4h |

---

## 8. PLAN REALIZACIJE - 5 SPRINTOVA

### Sprint 1: P1 - Ciklični Uvozi + BotOps Fixes (18h)

| Task | Opis | Fajlovi | Vreme |
|------|------|---------|-------|
| S1-T1 | Raskid `botops.cli` → `botops.model_router` | `cli.py`, `model_router.py` | 2h |
| S1-T2 | Fix `botops.anomaly` 12 C0415 lazy imports | `anomaly.py` | 4h |
| S1-T3 | Fix `botops.anomaly` 2 E1121, 6 W0611, R0401 | `anomaly.py` | 3h |
| S1-T4 | Raskid `src.bot.child` klaster (shared types) | `shared/types.py`, `commands/types.py` | 4h |
| S1-T5 | Raskid `src.handlers` kalendar/booking | `shared/scheduling.py` | 3h |
| S1-T6 | Verifikacija: `pylint --enable=R0401` = 0 | - | 2h |

**Ukupno Sprint 1: ~18h**

---

### Sprint 2: P1 - Failed Testovi + Providers Refactor (22h)

| Task | Opis | Fajlovi | Vreme |
|------|------|---------|-------|
| S2-T1 | Fix Experiment testovi (6 failed) | `test_experiment.py`, fixture | 6h |
| S2-T2 | Fix Assignment testovi (6 failed) | `test_assignment.py` | 4h |
| S2-T3 | Fix Cross-Template Experiment (9 errors) | `test_cross_template_experiment.py` | 6h |
| S2-T4 | Refactor `providers.py` - ProviderConfig dataclass (R0917) | `providers.py`, `dataclasses.py` | 4h |
| S2-T5 | Fix Providers W0212 - public API na providerima | `providers.py` | 2h |

**Ukupno Sprint 2: ~22h**

---

### Sprint 3: P2 - Kompleksne Funkcije + Model Router (14h)

| Task | Opis | Fajlovi | Vreme |
|------|------|---------|-------|
| S3-T1 | Refactor `ModelRouter.get_available_model` (CC=28→≤10) | `model_router.py` | 4h |
| S3-T2 | Refactor `interpret_experiment_result` (CC=35→≤10) | `power_agent_interpret.py` | 3h |
| S3-T3 | Refactor `apply_proposal` (CC=27→≤10) | `apply.py` | 2h |
| S3-T4 | Refactor `ai_monitor_loop` (CC=26→≤10) | `monitor.py` | 2h |
| S3-T5 | Refactor `compute_daily_analytics` (CC=21→≤10) | `crossbot_analytics.py` | 2h |
| S3-T6 | Verifikacija: `radon cc --min B` prolazi | - | 2h |

**Ukupno Sprint 3: ~14h**

---

### Sprint 4: P3 - Dead Code, Imports, Cleanup (11h)

| Task | Opis | Fajlovi | Vreme |
|------|------|---------|-------|
| S4-T1 | Vulture fix: 16 (80%+) + 30+ (60% BotOps) | `botops/*`, `src/*` | 2h |
| S4-T2 | C0415: Premesti lazy imports (471→<100) | Širom koda | 4h |
| S4-T3 | W0212: Zameni `_private` pristup (80→<20) | `providers.py`, handlers | 3h |
| S4-T4 | Verifikacija: `vulture=0`, `pylint C0415/W0212<20` | - | 2h |

**Ukupno Sprint 4: ~11h**

---

### Sprint 5: CI/CD Quality Gates (4h)

| Task | Opis | Vreme |
|------|------|-------|
| S5-T1 | Dodaj quality gates u `scripts/ci.sh` | 1h |
| S5-T2 | GitHub Actions workflow (SQLite + PG) | 2h |
| S5-T3 | BotOps-specific checkovi u CI | 1h |

---

## 9. DEFINICIJA ZAVRŠENOSTI (DoD) PO SPRINTOVIMA

### Sprint 1 DoD
- [ ] `pylint --enable=R0401` vraća 0 grešaka
- [ ] Nema `import src.commands.languages` u `src.handlers.*`
- [ ] `botops.cli` ne uvozi `model_router` direktno
- [ ] `anomaly.py` nema lazy imports / E1121 / W0611 / R0401

### Sprint 2 DoD
- [ ] Svi Experiment testovi prolaze
- [ ] Svi Assignment testovi prolaze
- [ ] Svi Cross-Template Experiment testovi prolaze
- [ ] `providers.py` nema R0917 / W0212 grešaka

### Sprint 3 DoD
- [ ] `radon cc src/ --min B --total-average` prolazi
- [ ] Top 6 funkcija CC ≤ 10

### Sprint 4 DoD
- [ ] `vulture src/ --min-confidence 80` → 0
- [ ] `pylint --enable=C0415,W0212` < 20

### Sprint 5 DoD
- [ ] CI pipeline sa 2 joba: `test-sqlite` + `test-postgres`
- [ ] Quality gates u `scripts/ci.sh`

---

## 10. RIZICI I MITIGACIJE

| Rizik | Verovatnoća | Uticaj | Mitigacija |
|-------|-------------|--------|------------|
| Raskid cikličnih uvozi prelama funkcionalnost | Visoka | Visok | Inkrementalni commitovi, testovi posle svake promene |
| Refaktoring `providers.py` (13k lines) | Srednja | Visok | Mali inkrementalni commitovi, PR review |
| Veliki broj C0415 (471) | Visoka | Nizak | Automatski alati (`autoflake`, `isort`) + ručno |
| Failed testovi (12 core) | Visoka | Visok | Prvo fix fixture-e, pa logiku |

---

## 11. KOMANDE ZA VERIFIKACIJU

```bash
# Sprint 1 - Ciklični uvozi
pylint src/ --enable=R0401 --disable=all

# Sprint 2 - Testovi
.venv/bin/python -m pytest tests/unit/test_experiment.py tests/unit/test_assignment.py tests/unit/test_cross_template_experiment.py -v

# Sprint 3 - Kompleksnost
radon cc src/ --min B --total-average

# Sprint 4 - Dead code & imports
vulture src/ --min-confidence 80
pylint src/ --enable=C0415,W0212 --disable=all

# Sprint 5 - CI
scripts/ci.sh
```

---

## 12. BUDŽET VREMENA - UKUPNO

| Sprint | Prioritet | Vreme | Kumulativno |
|--------|-----------|-------|-------------|
| **Sprint 1** | P1 Circular Imports + BotOps | 18h | 18h |
| **Sprint 2** | P1 Failed Tests + Providers | 22h | 40h |
| **Sprint 3** | P2 Complex Functions | 14h | 54h |
| **Sprint 4** | P3 Dead Code/Imports | 11h | 65h |
| **Sprint 5** | CI/CD Gates | 4h | **69h** |

**Ukupno: ~69h (8-9 radnih dana)**

---

## 13. SLDEĆI KORACI

1. **Početi Sprint 1** - Raskid cikličnih uvoza (najveći rizik)
2. **Paralelno** - Fix `aiohttp-sse` u requirements.txt / pyproject.toml
3. **Praćenje** - Commit po commit sa testovima

---

**Napomena:** Ovaj plan se zasniva na kompletnom stanju koda na commit-u `6f10d12` (BotOps Phase 2 Task 4 završen). Svi metrički podaci su izmereni na ovom commit-u.