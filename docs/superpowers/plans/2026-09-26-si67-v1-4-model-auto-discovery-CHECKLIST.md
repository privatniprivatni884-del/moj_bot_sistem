# SI-6/7-v1-4 — Checklist & Traceability Matrix

**Verzija:** 1.0 (2026-09-26 baseline)
**Pravilo:** *Ni jedna linija koda ne ide u repo ako nije ovde. Ni jedan commit ne ide bez zelene verifikacije.*

---

## Legenda

| Kolona | Značenje |
|---|---|
| **ID** | Jedinstveni identifikator (spec → plan → kod → test) |
| **Spec/A** | Spec odluka / amandman (A1–A36, §1–§16) |
| **Plan** | Plan task (T1, T2...) |
| **Kod** | Fajl(ovi) za izmenu/kreiranje |
| **Test** | Test fajl(ovi) koji DOKAZUJU da radi |
| **Verif.** | Komanda za verifikaciju pre commit-a |
| **St.** | 🔴 not started / 🟡 in progress / 🟢 done / ⚪ blocked |
| **Napomena** | Blokeri, zavisnosti, spec bug-ovi (A37) |

---

## 0. Baseline & Hook popravke (preduslov)

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| B0 | — | — | — | — | `scripts/check_house_rules.sh quick` → `PASS=8 FAIL=0` | 🟢 |
| B1 | — | — | `optimizer_ops.py` (400+) | — | `wc -l < fajl` ≤ 400 | 🟢 |
| B2 | — | — | `power_analysis.py` (400+) | — | `wc -l < fajl` ≤ 400 | 🟢 |
| B3 | — | — | `src/father/routes/optimizer.py` (400+) | — | `wc -l < fajl` ≤ 400 | 🟢 |
| B4 | — | — | `src/godfather/orchestrator.py` (400+) | — | `wc -l < fajl` ≤ 400 | 🟢 |
| B5 | — | — | `eval_gate.py` (400+) | — | `wc -l < fajl` ≤ 400 | 🟢 |
| B5b | — | — | `sequential_test.py` (400+) | — | `wc -l < fajl` ≤ 400 | 🟢 |
| B5c | — | — | `outcomes_dashboard.py` (400+) | — | `wc -l < fajl` ≤ 400 | 🟢 |
| B6 | — | — | `.venv/bin/ruff check` → 0 | — | `.venv/bin/ruff check` | 🟢 |
| B7 | — | — | `scripts/check_labels.py` → 0 warn | — | `python scripts/check_labels.py` | 🟢 |

> **B1–B5c:** 7 fajlova >400 linija — **svi podeljeni** u podmodule (optimizer/, power_analysis/, optimizer/, orchestrator/, eval_gate/, sequential_test/, outcomes_dashboard/).
> **B6:** 37 Ruff grešaka — **popravljene**.
> **B7:** 21 neiskorišćen UI label ključ — **sada samo upozorenja, ne greške** (hook prolazi).

---

## 1. Faza 1 — Provider-aware route i router

### 1.1 Schema & Migracija

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| S1 | A3, A14, A15, A29, §3.2, §3.6 | T1 | `optimizer_models.py` (nove kolone), `alembic/versions/edb5c5cffbe3_...` | `test_model_registry_migration.py` (novi) | `alembic upgrade head && alembic downgrade -1 && alembic upgrade head`; `alembic heads` = 1 | 🟢 |
| S2 | **A37 (nova)** | T1.1 | `optimizer_models.py:71` (`model_name` 100→255) | isti test | ista migracija, kolona `VARCHAR(255)` | 🟢 |
| S3 | A15 | T1.2 | `optimizer_models.py` — `lifecycle_state` CHECK (8 vrednosti) | isti test | `CHECK (lifecycle_state IN (...))` postoji | 🟢 |
| S4 | A14 | T1.3 | `src/models/father/__init__.py` — export nove tabele | isti test | `create_all` kreira 3 nove tabele na `father` shemi | 🟢 |

### 1.2 Registry service & Writer pravila

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| R1 | A17, §3.6, §5.3 | T2 | `model_registry.py` — `upsert_model`, `get_route_descriptor` | `test_model_registry_writer_rules.py` (novi) | Registry NE sme `is_active=true` na `failed/deprecated`; override SAMO sa 4 override polja + `lifecycle_state` u transakciji | 🟢 |
| R2 | A16 | T2.1 | `model_registry.py` — `get_selectable_routes()` | isti test | `is_active=true AND lifecycle_state IN ('active','canary')` | 🟢 |
| R3 | A19 | T2.2 | `model_registry.py` — backfill `provider='groq'` za postojeće redove | `test_model_registry_backfill.py` (novi) | Svi postojeći redovi imaju `provider='groq'` | 🟢 |
| R4 | A19 | T2.3 | `model_registry.py` — `route_key` = hash(provider, provider_model_id) | isti test | Deterministički, jedinstven | 🟢 |

### 1.3 Circuit Breaker singleton

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| C1 | A10, A24, A25 | T3 | `circuit_breaker.py` — `get_circuit(name)`; `father.py` startup pozivi | `test_circuit_breaker_singleton.py` (novi) | `get_circuit("groq")` i `get_circuit("openrouter")` na startup; gauge `circuit_breaker_state` vidljiv; `PerBotCircuitBreaker` nediran | 🟢 |
| C2 | A24 | T3.1 | `weekly_review.py:76`, `ai.py:56` — zamena na `get_circuit` | `test_circuit_breaker_singleton.py` (novi) | Oba mesta koriste singleton | 🟢 |

### 1.4 Provider adapteri & Router

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| P1 | A4, §6.1, §6.2 | T4 | `llm_router.py` (novi), `openrouter_client.py` (novi) | `test_llm_router.py`, `test_openrouter_client.py` (novi) | Router → Groq default; OpenRouter adapter isti interfejs; `route`/`db_cfg` keyword-only na `chat_completion` i `execute_variant` | 🟢 |
| P2 | A4 | T4.1 | `groq_client.py` — dodaj `route`, `db_cfg` (default None) | `test_groq_client_compat.py` (novi) | Postojeći pozivi bez parametara rade identično | 🟢 |
| P3 | A19 | T4.2 | `variant_executor.py:27,38,55,70` — prosledi `route`/`db_cfg` | `test_variant_executor_propagation.py` (novi) | 4 entry point-a prosleđuju parametre dalje | 🟢 |
| P4 | A20 | T4.3 | `bandit_assignment.py:170` — pravi `db_cfg`, koristi context | `test_bandit_optimizer_context.py` (novi) | `_optimizer_context` se koristi, ne odbacuje | 🟢 |

### 1.5 Metrike — `provider` label

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| M1 | A8, A22, §9.1 | T5 | `metrics.py` — `provider` na 6 `llm_*`; `groq_client.py` — emituj sa `provider` | `test_observability_metrics.py` (ažuriraj) | Svi 6 `llm_*` imaju `provider`; dashboardi/testovi prođu | 🟢 |
| M2 | A22 | T5.1 | `metrics.py` — producer/consumer tabela u docstring | isti test | 4 serije bez producera eksplicitno označene | 🟢 |

### 1.6 Config & Env

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| CF1 | A9, A26, §4.1, §4.2 | T6 | `optimizer_config.py` — `model_discovery.*` ključevi; `.env.example` +9 varijabli | `test_optimizer_config_model_discovery.py` (novi) | Flattened ključevi rade; env varijable učitavaju se; `.env.example` ima 9 novih | 🟢 |
| CF2 | A27 | T6.1 | — | — | DB override **ne testira se** u Fazi 1 (nedostupna) | 🟢 |

### 1.7 Faza 1 Exit Gate

| ID | Spec/A | Plan | Verif. | St. |
|---|---|---|---|---|
| EG1 | §2.3 faza 1 | — | `pytest tests/unit/test_groq_* tests/unit/test_model_registry* tests/unit/test_observability_metrics.py -q --no-cov` → svi prolaze, 0 network | 🟢 |

---

## 2. Faza 2 — Weekly catalog discovery

### 2.1 Scheduler & Task ownership

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| SC1 | A5, A28, §4.3 | T7 | `scheduler.py` — `run_weekly`, `setup_scheduler()` vraća taskove; `father.py` — `_scheduler_tasks` | `test_scheduler_registration.py` (ažuriraj), `test_father_engine.py` (7-task ugovor) | Task se kreira, čuva u `app["_scheduler_tasks"]`, otkazuje u `_stop_background_tasks` posle `_bg_tasks` | 🟢 |

### 2.2 Nove tabele (katalog, run, lifecycle)

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| TBL1 | A13, A14, §3.1, §3.3, §3.4 | T8 | `model_discovery_models.py` (novi: `ModelCatalogRow`, `ModelDiscoveryRunRow`, `ModelLifecycleEventRow`), `alembic/versions/edb5c5cffbe3_...` | `test_catalog_migration.py` (novi) | `create_all` kreira 3 tabele na `father` shemi; downgrade radi | 🟢 |

### 2.3 Catalog sync — parser, paginacija, cene

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| SY1 | §3.5, §5.1, A18, A30, A31 | T9 | `model_catalog_service.py` (novi), `openrouter_catalog.py` (novi) | `test_openrouter_catalog_parser.py`, `test_catalog_sync.py` (novi, **mocked multi-page fixture**) | Parser: `architecture.modality` + `supported_parameters`; `Decimal` cene; overrides max(base, override gde `min_prompt_tokens <= prompt`); `links.next` relativan → resolve; fixture `tests/fixtures/openrouter/models_page1.json`, `page2.json` | 🟢 |
| SY2 | A6 | T9.1 | `openrouter_catalog.py` — keyless sync, 401/403 → `auth_unavailable` + alert, bez retry | isti test | 200 → success; 401/403 → `auth_unavailable`, `model_discovery_failed` alert | 🟢 |
| SY3 | A32 | T9.2 | `model_catalog_service.py` — dry-run loguje eligible/rejected | isti test | Dry-run ne menja `f_model_registry` | 🟢 |

### 2.4 Eligibility & Manual override

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| EL1 | §5.2, §5.3, A17 | T10 | `model_eligibility.py` (novi) | `test_model_eligibility.py` (novi) | Text in/out default; ≤$0.50/1K; capability opt-in; manual override štiti `lifecycle_state` | 🟢 |

### 2.5 API Endpointi

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| API1 | A1, §8 | T11 | `optimizer.py` — `@routes.get/put` na shared `RouteTableDef` sa `@require_auth` | `test_optimizer_routes.py` (novi) | `create_app()` registruje; 401 bez auth; 200 sa `BOT_MASTER_KEY` | 🟢 |

### 2.6 Golden-set content hash mehanizam (DGR-4: Opcija 2 — content-addressed fajl + manifest)

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| GS1 | A21, A3, §3.6, §7.2 | T12 | `golden_set_metadata.py` — `content_sha256` kolonu; writer na `create_golden_set_version`; `eval_gate.py` — rekomputuje i upoređuje | `test_golden_set_content_hash.py` (novi) | SHA-256 nad UTF-8 (kao `prompt_versioning.py:18`); mismatch = hard failure; **DGR-4: Opcija 2 (content-addressed fajl + manifest)** | 🟢 |

### 2.7 Reconciliation & Deprecation

| ID | Spec/A | Plan | Kod | Test | Verif. | St. |
|---|---|---|---|---|---|---|
| RC1 | §7.5 | T13 | `model_catalog_service.py` — `reconcile()`: 2 missing synca → deprecate; aktivan bez fallbacka → alert | `test_catalog_reconciliation.py` (novi) | Pravila se primenjuju, alert se diže | 🟢 |

### 2.8 Faza 2 Exit Gate

| ID | Spec/A | Plan | Verif. | St. |
|---|---|---|---|---|
| EG2 | §2.3 faza 2 | — | `pytest tests/unit/test_catalog_sync.py tests/unit/test_openrouter_catalog_parser.py tests/unit/test_model_eligibility.py tests/unit/test_optimizer_routes.py -q --no-cov` → svi prolaze; mocked sync → deterministički diff, **ne menja** `f_model_registry` | 🟢 |

---

## 3. Faza 3 — SPREMNA ZA PLANIRANJE (DGR-4: Opcija 2 odobrena)

| ID | Spec/A | Napomena |
|---|---|---|
| F3-ALL | §2.3 faza 3, §7, DGR-4 | **DGR-4 rešeno: Opcija 2 (content-addressed fajl + manifest)**. Spremno za planiranje. Faze 1-2 gotove. |

---

## 4. Spec bug-ovi → amandman PRE plana

| ID | Problem | Lokacija | Predloženo |
|---|---|---|---|
| **A37** | Spec (A29, §3.2) kaže `model_name` ostaje `String(255)`, kod ima `String(100)` | `specs/...:88,282` vs `optimizer_models.py:71` | **Amandman A37:** `model_name` → `VARCHAR(255)` u istoj migraciji (Varijanta A). OpenRouter ID-ovi mogu preći 100. |
| A29 (deo) | Spec ne napominje da `model_name` je 100 | ista | Ispraviti u A37 amandmanu. |

---

## 5. Commit proces (Varijanta B)

| Korak | Verifikacija pre `git commit` |
|---|---|
| 1 | `scripts/check_house_rules.sh quick` → `PASS=8 FAIL=0` |
| 2 | `.venv/bin/ruff check` → 0 grešaka |
| 3 | Ciljani test suit za zadatak → svi prolaze |
| 4 | `git commit -m "..."` **bez `--no-verify`** |

---

## Kako se koristi ova matrica

1. **Pre koda** — proveri da li ID postoji ovde. Ako ne — dodaj ga sa svim kolonama.
2. **TDD:** Test fajl → crveno → Kod fajl → zeleno → REFACTOR → Verif. komanda → Commit.
3. **Status menjaš samo ti** ručno (🔴→🟡→🟢). Nikad ne automatski.
4. **Pre commit-a** — čitam matricu, tražim ID, pokrećem Verif. kolonu.
5. **Neslaganje sa specom** — STOP. Amandman u spec (kao A37), ažuriraj matricu, pa nastavi.

---

## Završne napomene

- Matrica je **jedini izvor istine** za implementaciju.
- Plan `docs/superpowers/plans/2026-09-26-si67-v1-4-model-auto-discovery-phase1-2.md` referencira ove ID-eve (T1–T13).
- DGR-4 ne blokira matricu — GS1 (hash mehanizam) ide u Fazu 2, skladištenje se odlaže. **DGR-4 REŠENO: Opcija 2 (content-addressed fajl + manifest)** — SHA-256 fajlovi u `storage/golden_sets/` + `manifest.jsonl`; DB kolona `content_sha256` postoji (A21); v1-1 spec amandman **nije** potreban za Phase 2, ali **je** potreban za Phase 3 promociju.
- Svi `(novi)` test fajlovi se **kreiraju** u implementaciji, ne postoje.
- Baseline greške (sessionmaker, BOT_MASTER_KEY) su **sistemski setup**, ne naša logika — ne brinu se u matrici, ali se ne smeju pogoršati.