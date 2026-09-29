# SI-6/7-v1-4 Implementation Plan — Phase 1 & 2 (TDD)

**Datum:** 2026-09-26
**Baza:** Spec `docs/superpowers/specs/2026-09-26-si67-v1-4-model-auto-discovery-design.md` (commit `653c028`), CHECKLIST matrica, baseline hook `PASS=8 FAIL=0`
**Opseg:** Faze 1 i 2 samo. Faza 3 blokirana DGR-4.

---

## 0. Preduslovi (gotovo)

- [x] **B0–B7** — Hook prođe `PASS=8 FAIL=0`, Ruff 0, fajlovi ≤400 linija.
- [x] **A37** — Amandman: `model_name` 100→255 u migraciji Faze 1 (odobreno).

---

## 1. Faza 1 — Provider-aware route i router

### T1 — Schema & Migracija (`S1`, `S2`, `S3`, `S4`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T1.1 | `src/models/father/optimizer_models.py` — dodaj kolone: `provider_model_id VARCHAR(255)`, `route_key VARCHAR(64)`, `catalog_id INTEGER`, `lifecycle_state VARCHAR(20)` sa CHECK (8 vrednosti), `source VARCHAR(20)`, `manual_override BOOLEAN`, `manual_override_reason TEXT`, `manual_override_actor VARCHAR(100)`, `manual_override_at TIMESTAMPTZ`, `metadata_hash VARCHAR(64)`, `last_seen_at TIMESTAMPTZ`, `version INTEGER DEFAULT 1`, `observed_latency_ms INTEGER`, `observed_latency_source VARCHAR(50)`. Proširi `model_name` na `VARCHAR(255)`. | `alembic revision --autogenerate -m "extend f_model_registry for v1-4"` |
| T1.2 | `alembic/versions/xxxx_extend_model_registry.py` — ručno proveri `down_revision` = trenutni head (`4d04c089a8c7`). Dodaj `backfill`: `provider='groq'`, `provider_model_id=model_name`, `lifecycle_state='active'` gde `is_active=true`, `source='manual'`. | `alembic upgrade head && alembic downgrade -1 && alembic upgrade head`; `alembic heads` = 1 head |
| T1.3 | `src/models/father/model_discovery_models.py` (novi) — `ModelCatalogRow`, `ModelDiscoveryRunRow`, `ModelLifecycleEventRow` sa `father` schema, named constraints. | `create_all` na svežoj bazi kreira 3 tabele na `father` shemi |
| T1.4 | `src/models/father/__init__.py` — export nove tabele. | `from src.models.father import ModelCatalogRow, ModelDiscoveryRunRow, ModelLifecycleEventRow` radi |

**Testovi:** `tests/unit/test_model_registry_migration.py` (novi) — upgrade/downgrade, backfill provera, CHECK constraint, single head.

---

### T2 — Registry service & Writer pravila (`R1`–`R4`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T2.1 | `src/father/selfimprove/model_registry.py` — `upsert_model` upisuje `provider`, `provider_model_id`, `route_key`, `lifecycle_state`, `source`, `version++`. Dodaj `get_route_descriptor(db_cfg, route_key)` → `dict` sa svim poljima. | |
| T2.2 | Writer pravilo (A17): `upsert_model` postavlja `is_active` SAMO unutar lifecycle tranzicije. Override servis (dodaj u `optimizer_ops.py` ili poseban) postavlja `is_active` SAMO zajedno sa 4 `manual_override_*` + `lifecycle_state` u istoj transakciji. Nijedan NE sme `is_active=true` na `failed`/`deprecated`. | `tests/unit/test_model_registry_writer_rules.py` (novi) — parametrizovan test za oba writera |
| T2.3 | `get_selectable_routes()` — vraća samo `is_active=true AND lifecycle_state IN ('active','canary')`. | `tests/unit/test_model_registry_selectable.py` (novi) |
| T2.4 | Backfill postojećih redova: `provider='groq'`, `provider_model_id=model_name`, `route_key=hash('groq', model_name)`. | `tests/unit/test_model_registry_backfill.py` (novi) |
| T2.5 | `route_key` = `sha256(f"{provider}:{provider_model_id}")[:16]`. | Deterministički, jedinstven |

---

### T3 — Circuit Breaker singleton (`C1`, `C2`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T3.1 | `src/father/observability/circuit_breaker.py` — dodaj `_circuit_registry: dict[str, CircuitBreaker] = {}` i `get_circuit(name: str) -> CircuitBreaker` koji vraća singleton po `name` (`groq`, `openrouter`). `CircuitBreakerConfig` iz `get_optimizer_config`. | |
| T3.2 | `src/bot/father.py` — u `_start_background_tasks()` pozovi `get_circuit("groq")` i `get_circuit("openrouter")` (A25). | |
| T3.3 | `src/crews/godfather/weekly_review.py:76` i `src/godfather/routes/ai.py:56` — zameni direktnu konstrukciju sa `get_circuit("groq")` / `get_circuit("openrouter")`. `PerBotCircuitBreaker` (fallback.py:44) ostaje netaknut. | `tests/unit/test_circuit_breaker_singleton.py` (novi) — singleton postoji na startup, gauge `circuit_breaker_state` vidljiv, PerBot nediran |

---

### T4 — Provider adapteri & Router (`P1`–`P4`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T4.1 | `src/father/selfimprove/llm_router.py` (novi) — `LLMRouter` klasa: `register_provider(name, adapter)`, `select_route(model_name, db_cfg) -> RouteDescriptor`, fallback chain Groq→OpenRouter, canary sampling 5%. | |
| T4.2 | `src/father/selfimprove/openrouter_client.py` (novi) — `OpenRouterClient` sa `chat_completion(system, user, model, temperature, agent_role, deadline, circuit, retry_metrics, route, db_cfg)` — isti interfejs kao Groq. | `tests/unit/test_openrouter_client.py` (novi) — mocked HTTP, keyless 401→`auth_unavailable` |
| T4.3 | `src/father/groq_client.py` — dodaj keyword-only `route: RouteDescriptor | None = None`, `db_cfg: Any | None = None` na `chat_completion` i `execute_variant`. `None` → postojeće ponašanje. | `tests/unit/test_groq_client_compat.py` (novi) — postojeći pozivi bez parametara rade identično |
| T4.4 | `src/father/selfimprove/variant_executor.py:27,38,55,70` — prosledi `route`, `db_cfg` kroz `execute_prompt_variant`, `execute_workflow_variant`, `execute_model_variant`, `execute_variant`. | `tests/unit/test_variant_executor_propagation.py` (novi) |
| T4.5 | `src/father/selfimprove/bandit_assignment.py:170` — prosledi pravi `db_cfg` u `select_optimizer_variant`, koristi vraćeni `_optimizer_context` (ne odbacuj). | `tests/unit/test_bandit_optimizer_context.py` (novi) |

---

### T5 — Metrike: `provider` label (`M1`, `M2`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T5.1 | `src/father/observability/metrics.py` — dodaj `provider` label na 6 `llm_*` kolektora: `llm_requests_total`, `llm_request_duration_seconds`, `llm_tokens_total`, `llm_cost_usd_total`, `llm_errors_total`, `llm_latency_percentile`. | |
| T5.2 | `src/father/groq_client.py` — emituj sa `provider="groq"`. `openrouter_client.py` — emituj sa `provider="openrouter"`. | |
| T5.3 | `tests/unit/test_observability_metrics.py` — ažuriraj asertacije za `provider` label. 4 serije bez producera (`llm_cost_usd_total`, `llm_latency_percentile`, `dependency_latency_seconds`, `dependency_errors_total`) docstring označi. | Svi 6 `llm_*` imaju `provider`; dashboardi/testovi prođu |

---

### T6 — Config & Env (`CF1`, `CF2`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T6.1 | `src/father/selfimprove/optimizer_config.py` — dodaj `model_discovery.*` flattened ključevi: `enabled`, `sync_schedule`, `price_limit_per_1k`, `canary_traffic_pct`, `min_canary_calls`, `max_canary_hours`, `eval_threshold`, `judge_model_route`, `dry_run_default`. Svi secrets samo env. | |
| T6.2 | `.env.example` — dodaj 9 varijabli: `MODEL_DISCOVERY_ENABLED=false`, `MODEL_DISCOVERY_SYNC_SCHEDULE="0 3 * * 1"`, `MODEL_DISCOVERY_PRICE_LIMIT_PER_1K=0.50`, `MODEL_DISCOVERY_CANARY_TRAFFIC_PCT=5`, `MODEL_DISCOVERY_MIN_CANARY_CALLS=100`, `MODEL_DISCOVERY_MAX_CANARY_HOURS=24`, `MODEL_DISCOVERY_EVAL_THRESHOLD=70`, `MODEL_DISCOVERY_JUDGE_MODEL_ROUTE="groq"`, `OPENROUTER_API_KEY=`. | `tests/unit/test_optimizer_config_model_discovery.py` (novi) — učitavanje, defaulti, env override |
| T6.3 | DB override putanja (A27) — NE testira se u Fazi 1, zabeleženo kao nedostupna. | — |

---

### EG1 — Faza 1 Exit Gate

```
pytest tests/unit/test_groq_* tests/unit/test_model_registry* tests/unit/test_observability_metrics.py tests/unit/test_llm_router.py tests/unit/test_openrouter_client.py -q --no-cov
```
**Kriterijum:** Svi prolaze, **0 novih network poziva**.

---

## 2. Faza 2 — Weekly catalog discovery

### T7 — Scheduler & Task ownership (`SC1`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T7.1 | `src/father/scheduler.py` — dodaj `run_weekly(coro, day_of_week, hour, minute, *args, **kwargs)` vraća `asyncio.Task`. `setup_scheduler(app)` vraća listu taskova. | |
| T7.2 | `src/bot/father.py` — `_start_background_tasks()`: `app["_scheduler_tasks"] = await setup_scheduler(app)`. `_stop_background_tasks()`: otkaži `_scheduler_tasks` POSLE `_bg_tasks`. | `tests/unit/test_scheduler_registration.py` (ažuriraj) — task se kreira, čuva, otkazuje; `tests/unit/test_father_engine.py` — 7-task ugovor ne menja se |

---

### T8 — Nove tabele (TBL1)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T8.1 | `src/models/father/model_discovery_models.py` (već kreiran u T1.3) — `ModelCatalogRow`, `ModelDiscoveryRunRow`, `ModelLifecycleEventRow`. | |
| T8.2 | Alembic revizija za 3 nove tabele (sa `father` schema, named PK/FK/UK/CHECK). | `tests/unit/test_catalog_migration.py` (novi) — upgrade/downgrade, `create_all` kreira tabele |

---

### T9 — Catalog sync (`SY1`–`SY3`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T9.1 | `src/father/selfimprove/openrouter_catalog.py` (novi) — `OpenRouterCatalogClient`: `fetch_models_page(page, api_key)` (keyless prvi), paginacija `links.next` relativan → resolve, parser: `architecture.modality`, `supported_parameters`, cene `Decimal` iz stringova, `overrides` max(base, override gde `min_prompt_tokens <= prompt`), 401/403 → `auth_unavailable` + alert, bez retry. | `tests/unit/test_openrouter_catalog_parser.py` (novi) — fixture `tests/fixtures/openrouter/models_page1.json`, `page2.json` |
| T9.2 | `src/father/selfimprove/model_catalog_service.py` (novi) — `sync_catalog(db_cfg, dry_run=False, force=False)`: poziva client, upisuje u `f_model_catalog`, `f_model_discovery_run`, `f_model_lifecycle_event`, eligibility filter (≤$0.50/1K, text-only default). `dry_run=True` → NE menja `f_model_registry`, loguje eligible/rejected count (A32). | `tests/unit/test_catalog_sync.py` (novi) — mocked multi-page, deterministički diff |
| T9.3 | Ručni sync endpoint (T11) i read-only catalog endpoint. | `tests/unit/test_optimizer_routes.py` — `/optimizer/models` GET, `/optimizer/models/sync` POST |

---

### T10 — Eligibility & Manual override (`EL1`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T10.1 | `src/father/selfimprove/model_eligibility.py` (novi) — `is_eligible(model: ModelCatalogRow, config: dict) -> bool`: cena ≤ limit, capability text-only (tools/vision opt-in), `lifecycle_state` nije `failed`/`deprecated`, manual override štiti. | `tests/unit/test_model_eligibility.py` (novi) |

---

### T11 — API Endpointi (`API1`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T11.1 | `src/father/routes/optimizer.py` — dodaj na shared `RouteTableDef`: `GET /optimizer/models` (read-only catalog), `POST /optimizer/models/sync` (manual sync), `GET /optimizer/models/{catalog_id}` (detalji). Svi sa `@require_auth`. | `tests/unit/test_optimizer_routes.py` (novi) — `create_app()` registruje, 401 bez auth, 200 sa `BOT_MASTER_KEY` |

---

### T12 — Golden-set content hash mehanizam (`GS1`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T12.1 | `src/models/father/golden_set_metadata.py` — dodaj kolonu `content_sha256 VARCHAR(64)`. | Alembic revizija (u istoj migraciji kao T1 ili poseban). |
| T12.2 | `src/father/selfimprove/golden_set_metadata.py` — u `create_golden_set_version` izračunaj SHA-256 nad UTF-8 JSON sadržajem (kao `prompt_versioning.py:18`), upiši u `content_sha256`. | |
| T12.3 | `src/father/selfimprove/eval_gate.py` — u `evaluate_variant` rekomputuje hash učitanog case set-a, upoređuje sa `golden_set_version.content_sha256`; mismatch = hard failure (exception). | `tests/unit/test_golden_set_content_hash.py` (novi) — hash se poklapa, mismatch puca |

> **Napomena:** DGR-4 odluka (DB kolona vs content-addressed fajl) **nije** potrebna za ovaj mehanizam — hash je metadata, skladištenje sadržaja se odlaže za Fazu 3.

---

### T13 — Reconciliation & Deprecation (`RC1`)

| Korak | Akcija | Verifikacija |
|---|---|---|
| T13.1 | `model_catalog_service.py` — `reconcile(db_cfg)`: za svaki aktivan catalog row, ako 2 uzastopna `sync` statusa `success` ne vide model → postavi `lifecycle_state='deprecated'`, emituj alert. Ako aktivan route nema fallback → ostane aktivan + alert. | `tests/unit/test_catalog_reconciliation.py` (novi) |

---

### EG2 — Faza 2 Exit Gate

```
pytest tests/unit/test_catalog_sync.py tests/unit/test_openrouter_catalog_parser.py tests/unit/test_model_eligibility.py tests/unit/test_optimizer_routes.py -q --no-cov
```
**Kriterijum:** Svi prolaze; mocked sync daje deterministički diff, **ne menja** `f_model_registry`.

---

## 3. Faza 3 — BLOKIRANA (DGR-4)

Ne ulazi u ovaj plan. Zahteva odluku: **DB kolona sa sadržajem** vs **content-addressed fajl + manifest**.

---

## 4. Commit proces (Varijanta B)

Svaki commit:

1. `scripts/check_house_rules.sh quick` → `PASS=8 FAIL=0`
2. `.venv/bin/ruff check` → 0 grešaka
3. Ciljani test suit za zadatak → svi prolaze
4. `git commit -m "feat(TX): ..."` **bez `--no-verify`**

---

## 5. Praćenje napretka

Koristi **CHECKLIST.md** matrica (`docs/superpowers/plans/2026-09-26-si67-v1-4-model-auto-discovery-CHECKLIST.md`). Pre svakog commit-a:

1. Pronađi ID zadatka (T1, T2...).
2. Proveri `Kod` i `Test` kolone.
3. Pokreni `Verif.` komandu.
4. Ako zeleno → commit, status → 🟢.

---

## 6. Završne napomene

- Svi `(novi)` test fajlovi se **kreiraju** u implementaciji.
- Baseline test greške (sessionmaker, BOT_MASTER_KEY) su **sistemski setup**, ne brinu se u matrici, ali se ne smeju pogoršati.
- A37 amandman (`model_name` 100→255) je ubačen u T1.1 migraciju.
- Plan je **samo faze 1 i 2**; faza 3 ostaje blokirana.