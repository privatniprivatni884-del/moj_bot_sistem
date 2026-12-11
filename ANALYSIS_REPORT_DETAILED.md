# moj_bot_sistem - Detaljna Analiza i Plan Akcije

**Datum:** 2026-12-11  
**Autor:** AI Assistant (OpenCode)  
**Bazirano na:** Sistematska analiza celog projekta - kod, arhitektura, baze, testovi, lint, typecheck, CI/CD

---

## Executive Summary

Projekat je **složen, ambiciozan multi-tenant bot sistem** sa tri service-a (Father/GODFATHER/Child), A/B testing framework, cross-bot pattern mining, i self-improvement loop (SI-1 do SI-7). **Tehnički dugov je visok** — 1402 mypy greške, nedostajuće migracije za 8+ kritičnih tabela, i CI ne prolazi.

---

## 1. ARHITEKTURA — Pregled

### Topologija (Tri-slojna)
```
┌─────────────────────────────────────────────────────────────┐
│                    GODFATHER (port 8002)                     │
│  Admin UI, Father Registry, System Reports, Feature Req     │
│  Schema: godfather                                           │
└─────────────────────┬───────────────────────────────────────┘
                      │ HTTP/gRPC
┌─────────────────────▼───────────────────────────────────────┐
│                      FATHER (port 8001)                      │
│  Orchestration, Bot Registry, Experiments, Monthly Reports  │
│  Schema: father                                              │
│  + 7 background loops (silent check, supervisor, monthly,   │
│    feature requests, godfather forward, AI monitor, daily)  │
└─────────────────────┬───────────────────────────────────────┘
                      │ Creates child schemas + DBPersistence
┌─────────────────────▼───────────────────────────────────────┐
│                    CHILD BOTS (port 8003+)                    │
│  Per-tenant Telegram bots (frizer, kozmeticki, zubar, etc.) │
│  Schema: per-bot (npr. frizer_e276ed25)                     │
│  50+ handlers: booking, calendar, payments, promotions...   │
└─────────────────────────────────────────────────────────────┘
```

### Self-Improve Loop (SI-1 do SI-7) ✅ Već implementirano
| Modul | Status | Ključni Fajlovi |
|-------|--------|-----------------|
| SI-1 OutcomeTracker | ✅ | `src/father/selfimprove/outcome_tracker.py` |
| SI-2 Auto-approve | ✅ | `src/father/selfimprove/auto_approve.py` |
| SI-3 Proactive KB | ✅ | `src/father/selfimprove/proactive_kb.py` |
| SI-4 Cross-Bot Pattern Mining | ✅ | `src/father/selfimprove/crossbot_kb.py` |
| SI-5 A/B Testing | ✅ | `src/father/selfimprove/experiment.py` + bandit |
| SI-5 v2-4 Cross-Template | ✅ | `cross_template_*.py` + dashboard |
| SI-6/7 Model Selection/Self-Mod | ✅ | `optimizer_models.py` + lifecycle |

---

## 2. KRITIČNI PROBLEMI (P0 — Blokiraju CI/Produkciju)

### 2.1 Nedostajuće Alembic Migracije (9 tabela)

| Tabela | Model | Schema | Gde Puca |
|--------|-------|--------|----------|
| `monthly_reports` | `MonthlyReport` | `father` | `test_fresh_install.py`, CI |
| `supervisor_reports` | `SupervisorReport` | `father` | CI, schema mismatch |
| `father.f_experiments` | `Experiment` | `father` | `test_abtest_integration.py` |
| `father.f_experiment_variants` | `ExperimentVariant` | `father` | `test_analysis_cohort.py` |
| `bot_registry` (partial) | `BotRegistry` | `father` | `test_fresh_install_pg` |
| `bot_events` (partial) | `BotEvent` | `father` | CI |
| `system_reports` | `SystemReport` | `godfather` | CI |
| `feature_request_logs` | `FeatureRequestLog` | `godfather` | CI |
| `father_registry` | `FatherRegistry` | `godfather` | CI |

### 2.2 Schema Mismatch — SupervisorReport
```python
# U reporting_models.py linija 67:
__table_args__ = {"schema": FATHER_SCHEMA}
# Ali test očekuje prazan dict (child schema)
```

### 2.3 SQLite vs PostgreSQL Drift
- SQLite ne podržava prave schema isolation
- CI koristi PostgreSQL, lokalno se testira na SQLite
- Rezultat: `sqlite3.OperationalError: table f_ai_decisions already exists`

---

## 3. VISOKI PRIORITET (P1 — Development Blokeri)

### 3.1 Mypy: 1402 Greške u 153 Fajla

| Kategorija | Broj | Primer | Rešenje |
|------------|------|--------|---------|
| `union-attr` (Message\|None) | ~400 | `message.reply_text` na `Message \| None` | `if message:` guard / `assert message` |
| `arg-type` (MultiDictProxy) | ~300 | `dict(request.query)` → `MultiDictProxy` | Type ignore / cast / proper typing |
| `import-untyped` (redis) | ~50 | `redis.asyncio` nema stubs | `types-redis` ili `# type: ignore` |
| `union-attr` (FileField) | ~100 | `field.strip()` na `str \| FileField` | Type narrowing |

**Top 3 fajla za fiksiranje:**
1. `src/bot/child/handlers.py` — ~50 grešaka (Message union)
2. `src/godfather/routes/web_ui.py` — ~30 grešaka (MultiDictProxy, bytes/str)
3. `src/bot/child/client_views.py` — ~15 grešaka

### 3.2 Test Stabilnost
- **702 failed / 2728 passed** na PostgreSQL CI
- Većina failures = **pre-existing** (missing tables, ne mypy)
- `test_alembic.py` — `table services already exists` (idempotentnost problema)

---

## 4. SREDNJI PRIORITET (P2 — Tehnički Dugevi)

### 4.1 Code Smells

| Smell | Lokacija | Detalji |
|-------|----------|---------|
| **Long Function** | `src/father/routes/fallback.py` | **410 linija** (pravilo < 400) |
| **Large File** | `src/godfather/routes/web_ui.py` | **461 linija** |
| **Duplicate Key** | `src/services/bot_publisher.py` | Duplikat `"fid"` (Ruff F601) |
| **Import-time Side Effect** | `src/models/father/__init__.py` | Hack za testove pri importu |
| **Dead Code** | `src/bot/child/owner_views.py` | Funkcije koje niko ne poziva |

### 4.2 Open DGR Items (Design Gap Review)

| ID | Nalaz | Severity | Status |
|----|-------|----------|--------|
| **DGR-1** | Father ne registruje `setup_routes()` | Visok | 📋 Otvoreno |
| **DGR-2** | Scheduler taskovi se ne canceluju proper | Srednji | 📋 Otvoreno |
| **DGR-4** | Golden-set nije content-addressed | Srednji | 📋 Otvoreno |
| **DGR-6** | 2 tabele bez `father` schema deklaracije | Srednji | 📋 Otvoreno |
| **DGR-8** | `DEFAULT ''` drift guard tiho briše podatke | Visok | 🔄 Na obradi |
| **DGR-9** | `BotRegistry.father_id` se nigde ne čita | Srednji | 📋 Otvoreno |
| **DGR-10** | Nema testa za `father_id` drift | Srednji | 📋 Otvoreno |

### 4.3 Missing `server_default` na Boolean Kolonama
- 5 kolona u `BotRegistry` + druge boolean kolone
- PostgreSQL ne postavlja default bez `server_default=sa.false()`
- Uzrokuje `NULL` constraint violations

---

## 5. PRIORITIZOVAN PLAN AKCIJE

### FAZA 1: CI Stabilizacija (1-2 dana) 🔴

| # | Task | Opis | Vreme | Zavisnosti |
|---|------|------|-------|------------|
| **T1** | Kreirati sve nedostajuće Alembic migracije | 9 tabela: monthly_reports, supervisor_reports, f_experiments, f_experiment_variants, bot_registry (dodatne kolone), bot_events (dodatne kolone), system_reports, feature_request_logs, father_registry | 4-6h | None |
| **T2** | Fix `SupervisorReport.__table_args__` schema mismatch | Ukloniti `{"schema": FATHER_SCHEMA}` ili dodati u child schema — odlučiti na osnovu gde pripada | 30 min | T1 |
| **T3** | Fix `test_fresh_install.py` precreate | Dodati sve tabele u `_create_child_tables` fixture | 1-2h | T1 |
| **T4** | Fix `test_fresh_install_pg` — stamp alembic + drop cascade | Proveriti precreate step, dodati `alembic stamp head` nakon precreate | 1h | T1, T3 |
| **T5** | Fix `test_alembic.py` — "table already exists" | Idempotentnost migracija — `checkfirst=True` / `IF NOT EXISTS` | 1h | T1 |

**Definition of Done Faza 1:**
- [ ] `pytest tests/unit/test_fresh_install.py -xvs` prolazi
- [ ] `pytest tests/unit/test_fresh_install_pg -xvs` prolazi (sa PG)
- [ ] `pytest tests/unit/test_alembic.py -xvs` prolazi
- [ ] CI `test-pg` job zelen

---

### FAZA 2: Core Test Stabilizacija (2-3 dana) 🟠

| # | Task | Opis | Vreme | Zavisnosti |
|---|------|------|-------|------------|
| **T6** | Mypy Fase 1: `union-attr` (Message\|None) + `arg-type` (MultiDictProxy) | Top 3 fajla: handlers.py, web_ui.py, client_views.py | 8h | Faza 1 |
| **T7** | Fix `SupervisorReport` schema (ako još nije) | Verifikacija posle T2 | 30 min | T2 |
| **T8** | SQLite test isolation — unique DB per test / transaction rollback | Rešiti `table f_ai_decisions already exists` konflikt | 2-4h | Faza 1 |
| **T9** | Fix `test_alembic.py` idempotentnost | Dodati `checkfirst=True` gde fali | 1h | T5 |

**Definition of Done Faza 2:**
- [ ] Mypy greške smanjene sa 1402 na < 500
- [ ] Unit testovi na SQLite prolaze bez constraint konflikata
- [ ] `test_alembic.py` stabilan

---

### FAZA 3: Type Safety & Code Quality (3-5 dana) 🟠

| # | Task | Opis | Vreme | Zavisnosti |
|---|------|------|-------|------------|
| **T10** | Mypy Fase 2: preostalih ~1000 grešaka | Ostali fajlovi po modulu | 8-16h | T6 |
| **T11** | Dodaj `server_default` na 5 BotRegistry kolona + boolean kolonama | `server_default=sa.false()` / `server_default=sa.text('false')` | 1h | T1 |
| **T12** | Refactor `fallback.py` (< 400 linija) | Extract helper funkcije, split po logici | 4-8h | Faza 2 |
| **T13** | Refactor `web_ui.py` (< 400 linija) | Split po feature-u (dashboard, clone, settings) | 4-8h | Faza 2 |

**Definition of Done Faza 3:**
- [ ] `mypy src/ --ignore-missing-imports` → 0 grešaka
- [ ] `fallback.py` < 400 linija
- [ ] `web_ui.py` < 400 linija

---

### FAZA 4: Arhitektura & DGR (5-7 dana) 🟡

| # | Task | Opis | Vreme | Zavisnosti |
|---|------|------|-------|------------|
| **T14** | DGR-1: Father `setup_routes()` registracija | Dodati poziv u startup | 2h | Faza 1 |
| **T15** | DGR-2: Scheduler task cancellation (graceful shutdown) | Timeout wait u `_stop_background_tasks` | 2h | Faza 1 |
| **T16** | DGR-4: Golden-set content-addressed (hash-based versioning) | SHA256 hash sadržaja kao verzija | 3-4h | Faza 3 |
| **T17** | DGR-6: Schema deklaracija na 2 tabele | Proveriti `ModelRegistryRow` i `GoldenSetMetadata` | 2h | T1 |
| **T18** | DGR-8: `DEFAULT ''` drift guard — izmena na `NULL` + validacija | Migracija + app-level validacija | 2h | T1 |
| **T19** | DGR-9/10: `father_id` — ili ukloni ili dodaj usage + test | Odluka: remove ili implementiraj čitanje | 2h | T1 |

**Definition of Done Faza 4:**
- [ ] Svi DGR items resolved ili documented kako won't-fix
- [ ] Graceful shutdown radi (svi taskovi se canceluju u < 10s)
- [ ] Golden-set versioning content-addressed

---

### FAZA 5: Code Quality & Docs (Opciono) 🟢

| # | Task | Opis | Vreme | Zavisnosti |
|---|------|------|-------|------------|
| **T20** | Dokumentacija line-length > 200 karaktera | Ruff / ruff format | 2-4h | None |
| **T21** | Dead code removal (`owner_views.py`) | Brisanje nepozivanih funkcija | 1h | Faza 3 |
| **T22** | Import-time hack fix (`models/father/__init__.py`) | Premestiti u conftest.py / fixture | 1h | Faza 3 |

---

## 6. SUBAGENT STRATEGIJA

### Može li se uradi subagentima? **DA, ali sa rezervama.**

#### **PODELJIVO (paralelno, nezavisno):**

| Task | Razlog | Subagent Tip |
|------|--------|--------------|
| **T1** (Migracije) | Generiše se od metadata, ne dira app kod | `general` (sa SQLAlchemy/Alembic znanjem) |
| **T6** (Mypy po modulu) | Svaki fajl/modul nezavisan | `general` (više paralelnih) |
| **T12, T13** (Refactor) | Razdvojeni fajlovi, različiti domeni | `general` (dva paralelna) |
| **T20, T21, T22** (Code quality) | Nezavisni, mali scope | `general` |

#### **SEKVENCIJALNO (mora redom):**

| Task | Razlog |
|------|--------|
| **T2, T3, T4, T5** | Zavise od T1 (migracije moraju postojati) |
| **T7, T8, T9** | Zavise od Faza 1 gotove |
| **T10** | Zavisi od T6 (faza 1 mypy) |
| **T14-T19** | Zavise od stabilne baze (Faza 1-3) |

#### **PREDUVJETI ZA SUBAGENTE:**

1. **Shared context** — svaki subagent mora da ima pristup:
   - `alembic/env.py` (target_metadata konfiguracija)
   - `src/models/` (svi modeli importovani)
   - `pyproject.toml` (mypy/ruff config)

2. **Isolation** — subagent ne sme da dira iste fajlove istovremeno

3. **Verification** — nakon subagent rada, **GLAVNI AGENT** mora da pokrene testove i verifikuje

#### **PREPORUČENA STRATEGIJA:**

```
FAZA 1: Glavni agent radi T1 (migracije) — jer su centralne
        ↓ verifikacija
FAZA 1: Subagent za T3 (test_fresh_install fix) — paralelno sa T2, T4, T5
        ↓ verifikacija
FAZA 2: 3 paralela subagenti za Mypy Fase 1:
        - Agent A: handlers.py (~50 grešaka)
        - Agent B: web_ui.py (~30 grešaka)  
        - Agent C: client_views.py (~15 grešaka)
        ↓ verifikacija (glavni agent pokreće mypy + testove)
FAZA 2: Subagent za T8 (SQLite isolation) — nezavisan
FAZA 3: 2 paralela subagenti za refactor:
        - Agent A: fallback.py
        - Agent B: web_ui.py
        ↓ code review (glavni agent)
FAZA 4: Sekvencijalno (DGR items zavise jedni od drugih)
```

---

## 7. KOMANDE ZA POČETAK

```bash
# 1. Environment
cd /home/dju/moj_bot_sistem
source .venv/bin/activate

# 2. Baseline testovi
python -m pytest tests/unit/test_fresh_install.py -xvs 2>&1 | head -100

# 3. Generiši migracije (T1)
alembic revision --autogenerate -m "add monthly_reports supervisor_reports"
alembic revision --autogenerate -m "add father.f_experiments f_experiment_variants"
alembic revision --autogenerate -m "add godfather tables: system_reports feature_request_logs father_registry"
alembic revision --autogenerate -m "add bot_registry bot_events additional columns"

# 4. Review generisanih fajlova u alembic/versions/
# 5. Test
python -m pytest tests/unit/test_fresh_install.py -xvs
```

---

## 8. RIZICI I MITIGACIJE

| Rizik | Verojatnost | Uticaj | Mitigacija |
|-------|-------------|--------|------------|
| Migracije ne prolaze na produkciji | Visoka | Kritičan | Testiraj na staging kopiji produkcije pre deploy |
| Mypy fixovi uvode runtime bugove | Srednja | Visok | Fix po modulu + pokreni testove nakon svakog |
| SQLite testovi ne odražavaju PG ponašanje | Visoka | Srednji | CI-only PG testovi; SQLite samo za unit |
| Schema drift se vrati | Srednja | Visok | CI check: `alembic check` + model vs DB diff |
| DGR-8 `DEFAULT ''` briše podatke | Visoka | Kritičan | Promeni na `NULL` + app-level validacija |
| Subagent conflict na istim fajlovima | Srednja | Visok | Glavni agent koordinise, dodeljuje disjunktne skupove fajlova |

---

## 9. OCEKIVANO VREME

| Faza | Dana | Ukupno |
|------|------|--------|
| Faza 1: CI Stabilizacija | 1-2 | 1-2 |
| Faza 2: Core Test Stabilizacija | 2-3 | 3-5 |
| Faza 3: Type Safety & Code Quality | 3-5 | 6-10 |
| Faza 4: Arhitektura & DGR | 5-7 | 11-17 |
| Faza 5: Code Quality & Docs | 2-3 | 13-20 |

**Ukupno: 2-3 nedelje za sve kritične + visoke prioritete.**

---

## 10. NEXT STEPS — ČEKAM POTVRDU

**Pitanja za vas:**

1. **Da li započinjemo sa Faza 1 (T1-T5) sad?**
2. **Da li želite da koristim subagente za paralelizaciju?** (po gore navedenoj strategiji)
3. **Imate li preferencu za `SupervisorReport` schema?** (father ili child — trenutno u modelu stoji `father`, test očekuje child)
4. **Da li postoje staging/produkcija baze za testiranje migracija pre apply?**

**Moja preporuka:** Krenimo sa **Faza 1 bez subagenta prvog** (migracije su centralne), pa onda u Faza 2 uvedemo subagente za mypy paralelizaciju.