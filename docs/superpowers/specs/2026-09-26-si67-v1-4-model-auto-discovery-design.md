# SI-6/7-v1-4: Provider-aware Model Discovery and Promotion

**Status:** Amended design — round 2 applied (design-gap corrections A1–A12, 2026-09-26) — awaiting final user approval  
**Date:** 2026-09-26  
**Priority:** Low  
**Related:** SI-6/7-v1 Model Selection Optimizer, SI-6/7-v1-1 Golden-set Eval Gate, SI-6/7-v1-2 Auto-rollback, SI-6/7 Observability Stack

## Approval and amendment record

This revision supersedes the initial draft dated 2026-09-26. The original draft incorrectly treated the OpenRouter model ID as a Groq model ID and attempted to activate discovered rows directly. The runtime currently calls Groq, so the scope now explicitly includes a provider-aware execution path.

The following decisions were approved during the design review on 2026-09-26:

1. Add an OpenRouter execution provider while preserving Groq.
2. Use provider-aware routes and allow cross-provider fallback for optimizer-managed traffic.
3. Keep catalog discovery separate from the runtime registry.
4. Use a strict price limit of at most USD 0.50 per 1K prompt and completion tokens, with no capability-based price bypass.
5. Require only text input/output by default; tools, vision, and other capabilities are opt-in configuration.
6. Promote candidates through shadow, golden-set evaluation, and canary stages.
7. Send only versioned synthetic golden-set data to OpenRouter during evaluation.
8. Run canary traffic at 5% for at least 100 successful calls and no more than 24 hours.
9. Apply canary only to optimizer-managed model selection; direct Groq calls remain control traffic.
10. Use a dual enablement gate: `MODEL_DISCOVERY_ENABLED=true` for scheduling and `OPENROUTER_API_KEY` for execution.
11. Allow public catalog sync without a key; fail closed for OpenRouter execution and promotion.
12. Use one approved design and one implementation plan with three dependent, reversible phases.

The original parent reference `docs/superpowers/specs/2026-09-03-si6-si7-model-selection-selfmod-design.md` is referenced by the backlog but is absent from the working tree and git history. This document does not treat that missing file as an approved source. It maps the implementation to the existing approved optimizer, golden-set, observability, and code patterns listed in the final section.

### Amendment round 2 — design-gap review corrections (2026-09-26)

A mandatory `design-gap-review` pass compared every claim in this document against the current
code, tests, migrations, and the official OpenRouter schema. Twelve gaps were found and the
owner approved all corrections on 2026-09-26. Every correction is recorded here with its code
evidence so the reason for each change stays auditable.

| ID | Sev | Gap | Code evidence | Correction applied |
|---|---|---|---|---|
| A1 | blocking | The new `/optimizer/models*` endpoints would be unreachable in production and unauthenticated | `src/bot/father.py:343` registers only `app.add_routes(routes)`; `setup_routes()` is called only from `tests/unit/test_observability_metrics.py:31`; every `/optimizer/*` handler is registered inside `setup_routes()` (`src/father/routes/__init__.py:96-123`); `src/father/routes/optimizer.py` has no `@routes.*` decorator and no `@require_auth`, unlike `src/father/routes/analytics.py:14-16` and `src/father/routes/bots.py:15-16` | §8: endpoints are declared on the shared `RouteTableDef` with `@require_auth` so `create_app()` registers them; they must not depend on `setup_routes`; reachability and auth are acceptance-tested against the real application (§11, §12) |
| A2 | blocking | “Versioned synthetic golden set” is not bound to any content | `src/father/selfimprove/eval_gate.py:28,68-76` loads JSON files from `tests/fixtures/golden_sets`; `src/father/selfimprove/golden_set_metadata.py:142-187` resolves metadata rows only; `GoldenSetMetadata` has no content or hash column | §3.6, §7.2, §7.3: every shadow/evaluation run pins `golden_set_version_id` **and** records `content_sha256`; a mismatch is a hard failure; making golden-set content content-addressed is a new requirement on the approved v1-1 design and is raised as a backlog item, not absorbed silently |
| A3 | blocking | Registry/catalog/lifecycle schema is under-specified (`route_key` derivation, constraint names, backfill rules) | `src/models/father/optimizer_models.py:67-79`; `src/father/selfimprove/model_registry.py:15-52`; migration `7779407142b1:101-120`; no existing `lifecycle_state`, `route_key`, or `catalog_id` column | §3.2 + new §3.6: normative column types, `route_key` formula, named unique/FK/CHECK constraints, backfill rules, and the single-writer rule that keeps `is_active` and `lifecycle_state` consistent |
| A4 | blocking | Provider and `db_cfg` propagation is undefined, and five existing call sites would break | `src/father/selfimprove/variant_executor.py:35,67`; `src/father/selfimprove/eval_gate.py:166,226-236`; call sites `src/father/routes/fallback.py:206`, `src/father/selfimprove/answer_generators.py:157`, `src/father/selfimprove/detect.py:93` | §6.1, §7.3, §11: optional keyword-only `route`/`db_cfg` on `chat_completion()` and `execute_variant()` with the legacy Groq path as default; every affected call site is listed and regression-tested; the judge route is configurable via `eval.judge_model_route` |
| A5 | blocking | Scheduler jobs are created but never cancelled at shutdown | `src/father/scheduler.py:127-194` uses bare `asyncio.create_task()`; `src/bot/father.py:304-315` calls `setup_scheduler(app)` while `:318-326` cancels only `_bg_tasks`; `tests/unit/test_father_engine.py:101-104,125-137` asserts exactly seven `_bg_tasks` and an exact coroutine-name set | §4.3: `setup_scheduler()` returns its tasks, `_start_background_tasks()` stores them in `app["_scheduler_tasks"]`, and `_stop_background_tasks()` cancels them; the existing seven-task contract stays unchanged and `tests/unit/test_scheduler_registration.py` is updated |
| A6 | important | Keyless catalog sync contradicts the documented `apiKey` security requirement | The OpenRouter Models API documentation lists a global `apiKey` security scheme, while an unauthenticated `GET` returned catalog data during the review | §3.3, §5.1, §10: the sync is attempted unauthenticated; 401/403 becomes the permanent run status `auth_unavailable` with `model_discovery_failed` and no retry loop, and execution still fails closed |
| A7 | important | Two different “fallback chain” concepts share a name, and `get_active_models()` has no internal caller | `model_registry.py` `get_fallback_chain` is used by `src/father/selfimprove/optimizer_assignment.py:31`; `src/father/selfimprove/eval_gate.py:79-95` builds a *golden-set* chain; `get_active_models()` has no internal caller | §6.2: the three lookups are named and separated; the LLM router is the only entry point for model-route fallback; the golden-set chain is untouched |
| A8 | important | Adding a `provider` label is a breaking Prometheus exposition change | `src/father/observability/metrics.py:23-44` defines six `llm_*` collectors labelled `agent_role`/`model`; the only producer is `src/father/groq_client.py:60-82` | §9.1: `provider` is added to all six collectors in Phase 1 in one atomic change with every producer; dashboards and alerts consuming `llm_*` are updated in the same phase |
| A9 | important | Configuration keys and cache behavior are undefined | `src/father/selfimprove/optimizer_config.py:25-36,72-135` uses flattened keys with a 60-second cache; no `model_discovery.*` key exists | §4.2: exact flattened key names are listed; `model_discovery.enabled` and every secret stay environment-only |
| A10 | important | Circuit-breaker ownership and reset semantics are undefined | `src/father/observability/circuit_breaker.py:33-195` — instances are caller-created, there is no shared instance | §10: a process-wide singleton per provider behind `get_circuit(name)`; no runtime reset; test fixtures must reset the global |
| A11 | minor | `create_all` versus Alembic drift, plus a stale hardcoded migration head in tests | `src/bot/father.py` `_init_db` uses `create_all(tables=father_tables, checkfirst=True)`; `alembic/env.py` `include_object` is limited to father/godfather schemas; real head is `4d04c089a8c7`; `tests/unit/test_migration_golden_set_metadata.py` hardcodes `CURRENT_HEAD = "20260924_120000"` | §3.6, §12: new models are exported from `src/models/father/__init__.py`, created on the `father` schema, and migrated by a revision whose `down_revision` is resolved at implementation time; `alembic heads` must report a single head |
| A12 | important | `/metrics` is itself registered only inside `setup_routes`, so §9's reuse claim depends on unwired code | `src/father/routes/__init__.py:48-51`; `create_app()` never calls `setup_routes()` | §1 non-goals + §9: the pre-existing `/optimizer/*` and `/metrics` wiring gap is out of v1-4 scope and is tracked as a separate backlog item; v1-4 does not depend on it |

Self-improvement triggers created by this round, per the review skill:

- New review dimension **runtime wiring** — for every new endpoint or scheduler job, verify how the real application entry point registers it, not only how tests do.
- New review dimension **identity and immutability** — a “versioned artifact” claim requires a content-addressed binding in code, not only a metadata row.
- New rule — a design that depends on a helper function must state who calls that helper in production.
- New backlog rows `DGR-1`…`DGR-4` in `docs/superpowers/backlog.md` for the wiring, scheduler-leak, migration-head, and golden-set-content items that stay outside v1-4.

## 1. Problem and goals

### Problem

`f_model_registry` is currently maintained as a list of provider-neutral model names. The only execution client is Groq, while new models are discovered from OpenRouter. OpenRouter model IDs, prices, and gateway availability cannot safely be placed into the current Groq route without a provider-aware execution boundary.

The system also lacks a safe lifecycle for candidates that are discovered, evaluated, canaried, activated, deprecated, or manually overridden. A direct weekly upsert into the active registry would violate the existing optimizer and rollback safety expectations.

### Goals

| Goal | Definition |
|---|---|
| Provider-aware routing | Represent a route as provider plus provider model ID and dispatch through a provider adapter. |
| Safe discovery | Fetch the complete OpenRouter model catalog weekly, normalize valid fields, and preserve malformed or partial results without changing active routes. |
| Strict cost policy | Keep only candidates whose effective prompt and completion prices are within the configured limit. |
| Gated promotion | Require shadow, golden-set evaluation, and canary success before activation. |
| Cross-provider resilience | Fall back from a failed OpenRouter route to the next permitted route, including Groq, for optimizer-managed traffic. |
| Manual control | Preserve manual deactivation and record actor, reason, and timestamp for every override. |
| Auditability | Persist sync runs, metadata versions, lifecycle transitions, evaluation results, and deprecation decisions. |
| Operational visibility | Reuse the existing metrics, retry, deadline, circuit-breaker, alert, and Pushgateway infrastructure. |

### Non-goals

- Replacing Groq as the default provider.
- Sending production user conversations to OpenRouter.
- Adding a dashboard UI for model discovery.
- Changing the external nginx exposure of `/metrics`.
- Treating OpenRouter catalog metadata as a guarantee of provider uptime, quality, or final billing.
- Automatically changing direct, non-optimizer LLM calls.
- Repairing the pre-existing production route-registration gap in `src/bot/father.py` (see A1, A12, and backlog `DGR-1`). v1-4 declares its own endpoints on the shared route table and does not fix unrelated wiring.
- Changing where golden-set content is stored, beyond the content-hash requirement in §3.6; that decision belongs to the v1-1 golden-set design (backlog `DGR-4`).

## 2. Approved architecture

### 2.1 System flow

```text
Weekly scheduler
      |
      v
OpenRouter catalog client --> f_model_catalog
      |                         |
      |                         v
      |                   discovery and filter
      |                         |
      |                         v
      |                   f_model_discovery_run
      |
      v
synthetic golden-set evaluator
      |
      v
shadow --> evaluated --> canary --> active
                           |             |
                           v             v
                    lifecycle events   f_model_registry
                                          |
                                          v
                              provider-aware LLM router
                               /                 \
                              v                   v
                        Groq adapter       OpenRouter adapter
```

### 2.2 Component boundaries

| Component | Responsibility | Must not do |
|---|---|---|
| `model_discovery.py` | Fetch, validate, normalize, filter, and reconcile catalog data. | Activate runtime routes or send user data. |
| `model_catalog_service.py` | Upsert catalog entries and metadata versions transactionally. | Decide production eligibility. |
| `model_promotion.py` | Execute lifecycle transitions and promotion gates. | Bypass a failed gate through `force_sync`. |
| `llm_router.py` | Resolve a permitted route and dispatch to an adapter. | Bypass cost budgets, manual overrides, or fallback policy. |
| `openrouter_client.py` | Execute OpenAI-compatible chat requests through OpenRouter. | Log secrets, send production traffic during evaluation, or discover models. |
| `model_registry.py` | Read/write legacy-compatible active routes and provider-aware routes. | Conflate catalog provenance with manual override. |
| Scheduler | Start and stop the weekly catalog job. | Use APScheduler or add a second scheduler framework. |
| Observability stack | Record metrics, retries, deadlines, circuit state, alerts, and Pushgateway data. | Define a second incompatible metrics registry. |

### 2.3 Three phases

#### Phase 1: Provider-aware route and router

- Add provider identity and route identity to the existing registry model.
- Add a route descriptor reader alongside the existing `get_active_models()` compatibility function.
- Add Groq and OpenRouter adapters behind one router contract.
- Keep direct `chat_completion()` callers on Groq by default. `chat_completion()` and `execute_variant()` gain optional keyword-only `route` and `db_cfg` parameters, where `None` preserves today's Groq path exactly (A4).
- Add the process-wide provider circuit breaker and its `get_circuit(name)` factory (A10).
- Add the `provider` label to the six existing `llm_*` collectors together with every producer in the same change (A8).
- Keep all feature flags off and preserve existing Groq behavior.

**Exit gate:** all existing Groq unit and targeted integration tests pass with no new network calls.

#### Phase 2: Weekly catalog discovery

- Add the custom weekly scheduler primitive and gated registration; scheduler jobs must be handed back to the caller so they can be cancelled on shutdown (A5).
- Add catalog, sync-run, and lifecycle-event storage using the normative constraints in §3.6.
- Add parsing, pagination, price normalization, filtering, dry-run, and reconciliation.
- Add a manual sync endpoint and a read-only model catalog endpoint, declared on the shared `RouteTableDef` with `@require_auth` so that `create_app()` actually registers them (A1).
- Do not create active runtime routes from discovered candidates.

**Exit gate:** a mocked multi-page sync produces a deterministic catalog diff and does not alter `f_model_registry`.

#### Phase 3: Promotion, canary, and fallback

- Add provider-aware model selection to optimizer-managed variants.
- Add shadow, evaluation, and canary state transitions.
- Add OpenRouter execution only after the feature and key gates pass.
- Add cross-provider fallback and rollback events.
- Enable traffic gradually using the existing optimizer and guardrail mechanisms.

**Exit gate:** a candidate can only become active after every required gate, and an OpenRouter failure can select the next permitted route.

## 3. Data model and identity

### 3.1 `f_model_catalog`

This table stores the normalized OpenRouter catalog independently from runtime eligibility.

Required fields:

- `id`
- `provider`, fixed to `openrouter` for this source
- `provider_model_id`, the exact OpenRouter `id`
- `canonical_slug`
- `display_name`
- `description`
- `context_length`
- `max_prompt_tokens` from `per_request_limits.prompt_tokens` when present
- `max_completion_tokens` from `per_request_limits.completion_tokens` or `top_provider.max_completion_tokens` when available
- `prompt_cost_per_token`, `completion_cost_per_token`, and fixed/request pricing as `NUMERIC` values
- `input_modalities`, `output_modalities`, and `supported_parameters`
- `raw_payload` for reproducibility, with secrets excluded
- `metadata_hash`
- `api_created_at`
- `api_expiration_at`
- `first_seen_at`, `last_seen_at`, `missing_since`, and `deprecated_at`
- `sync_run_id`

The unique identity is `(provider, provider_model_id)`. A new API payload with the same identity and a different hash creates a new metadata version or updates the current version according to the catalog version policy. The implementation must never identify a model only by its display name.

`context_length` is a context-window field. It is not stored as the maximum completion allowance. The existing single `max_tokens` registry field remains for compatibility but is not populated from context length as if it were an output limit.

### 3.2 `f_model_registry`

Retain the existing `model_name`, `provider`, cost, capability, latency, and `is_active` fields. Add:

- `provider_model_id`
- `route_key`, a deterministic unique hash of provider and provider model ID
- `catalog_id`
- `lifecycle_state` with values `inactive`, `canary`, `active`, `deprecated`, and `failed`
- `source` with provenance values such as `manual`, `catalog`, and `imported`
- `manual_override`
- `manual_override_reason`
- `manual_override_actor`
- `manual_override_at`
- `metadata_hash`
- `last_seen_at`
- `version`
- `observed_latency_ms` and `observed_latency_source`

`source` records provenance only. Manual override is represented by the dedicated override fields and lifecycle state. A sync cannot infer a manual override from `source`.

The migration widens or otherwise safely accommodates the existing model-name length if required. For discovered models, the runtime alias is deterministic and collision-safe. If a catalog ID would collide with a manual route, the catalog remains separate and promotion requires an explicit alias mapping; the sync must not silently merge the rows.

Existing registry rows are backfilled as Groq routes with `provider_model_id` equal to their current model name. The default model list remains a compatibility fallback for direct Groq calls. The new route reader does not reinterpret an unnamespaced legacy name as an OpenRouter ID.

The exact column types, the `route_key` derivation, named constraints, backfill rules, and the rule that keeps `is_active` and `lifecycle_state` consistent are normative in §3.6 (A3).

### 3.3 `f_model_discovery_run`

Persist one row per scheduled or manual sync:

- run ID and trigger type
- start and finish timestamps
- `running`, `success`, `partial`, `failed`, `auth_unavailable`, or `dry_run` status
- fetched, parsed, rejected, added, updated, unchanged, and missing counts
- page count and completion flag
- request/response metadata excluding the key and raw user data
- configuration snapshot with the secret omitted
- error class and sanitized message
- correlation ID

A dry run may create a run record for auditability but must not mutate catalog or registry rows.

### 3.4 `f_model_lifecycle_event`

Append an event for every state transition:

- `discovered`
- `rejected`
- `shadow_started`
- `shadow_completed`
- `evaluation_passed`
- `evaluation_failed`
- `canary_started`
- `canary_passed`
- `canary_failed`
- `activated`
- `deprecated`
- `manual_override`
- `fallback_selected`

Each event stores provider, provider model ID, prior and next state, actor or automation rule, reason, metadata hash, evaluation/canary reference, and timestamp.

### 3.5 OpenRouter response normalization

The official Models API returns a `data` array. A model entry has `id`, `canonical_slug`, `name`, `created`, `context_length`, `architecture`, `pricing`, `per_request_limits`, `supported_parameters`, and `top_provider`. It does not provide a reliable top-level `capabilities` object.

The normalizer therefore maps capabilities as follows:

- `text` requires `text` in both `architecture.input_modalities` and `architecture.output_modalities`.
- `vision` requires `image` in `input_modalities`.
- `tools` requires `tools` or `tool_choice` in `supported_parameters`.
- `json_mode` requires `response_format` or `structured_outputs` in `supported_parameters`.
- Unknown capabilities remain in raw metadata but do not satisfy a configured requirement.
- `latency_tier` is not inferred from architecture or a hard-coded standard value. It is populated only from observed evaluation or runtime measurements.

Prices are USD per token in the API. The database stores USD per 1K token after multiplying by 1000 using decimal arithmetic. Conditional pricing overrides are retained. Eligibility uses the maximum applicable prompt and completion price across the base price and supported overrides; ambiguous or unavailable prices are rejected rather than treated as free.

The model API supports `offset`, `limit` up to 1000, and `links.next`. The sync follows the next link until it is null and verifies that `data`, `total_count`, and pagination links are structurally valid.

### 3.6 Normative schema, backfill, and storage wiring (A2, A3, A11)

`f_model_registry` additions, all in the `father` schema:

| Column | Type and constraint | Rule |
|---|---|---|
| `provider_model_id` | `VARCHAR(255) NOT NULL` | Exact provider model ID; backfilled from `model_name` for existing rows |
| `route_key` | `VARCHAR(32) NOT NULL`, unique constraint `uq_f_model_registry_route_key` | `sha256(provider + ":" + provider_model_id).hexdigest()[:32]` |
| `catalog_id` | `Integer`, FK `fk_f_model_registry_catalog` → `f_model_catalog.id` `ON DELETE SET NULL` | `NULL` for manual and legacy routes |
| `lifecycle_state` | `VARCHAR(16) NOT NULL DEFAULT 'inactive'`, CHECK `ck_f_model_registry_lifecycle_state` | One of `inactive`, `canary`, `active`, `deprecated`, `failed` |
| `source` | `VARCHAR(16) NOT NULL DEFAULT 'manual'`, CHECK `ck_f_model_registry_source` | `manual`, `catalog`, `imported` |
| `manual_override`, `manual_override_reason`, `manual_override_actor`, `manual_override_at` | as §3.2 | Written only by the override service |
| `metadata_hash` | `VARCHAR(64)` | Catalog metadata hash captured at promotion time |
| `version` | `Integer NOT NULL DEFAULT 1` | Optimistic-lock counter, incremented by the single writer |

`is_active` stays for compatibility and is kept consistent with `lifecycle_state` by exactly one
writer, the registry service. Lifecycle transitions never write `is_active` directly and
sync/upsert paths never write `lifecycle_state` directly. A route is selectable only when
`is_active = true` **and** `lifecycle_state = 'active'`.

`f_model_catalog`, `f_model_discovery_run`, and `f_model_lifecycle_event` are created in the
`father` schema with named constraints `uq_f_model_catalog_identity`,
`fk_f_model_catalog_run`, and `fk_f_model_lifecycle_event_catalog`, plus a correlation-ID index
on the run table. All three models are exported from `src/models/father/__init__.py` so the
runtime `create_all(tables=father_tables, checkfirst=True)` path in `src/bot/father.py` creates
them on a fresh database.

`f_golden_set_metadata` (`src/models/father/golden_set_metadata.py:16-29`) gains a
`content_sha256 VARCHAR(64)` column so a version row is bound to the exact case set that was
evaluated. When no content-addressed source exists yet, shadow and
evaluation still record the resolved `golden_set_version_id`, the loaded content hash, and the
source path, and promotion remains blocked until the hash matches the hash bound to that version
(A2). Choosing where golden-set content lives is an amendment to the v1-1 design and is tracked
as backlog `DGR-4` rather than decided here.

The Alembic revision is generated against the head that exists at implementation time;
`alembic heads` must report exactly one head before the revision is created, and that head is
never copied from this document. It reports `4d04c089a8c7` at review time, but it is re-checked
at implementation time rather than trusted. `tests/unit/test_migration_golden_set_metadata.py`
currently hardcodes `CURRENT_HEAD = "20260924_120000"`, which is stale against that head; the
constant is corrected as part of the migration task (A11).

## 4. Configuration and enablement

### 4.1 Environment variables

| Variable | Default | Purpose |
|---|---:|---|
| `MODEL_DISCOVERY_ENABLED` | `false` | Enables the weekly catalog scheduler and manual sync route. |
| `OPENROUTER_API_KEY` | unset | Required for OpenRouter execution, shadow, evaluation, canary, and promotion. |
| `MODEL_DISCOVERY_MAX_PRICE_PER_1K` | `0.50` | Maximum USD per 1K for both prompt and completion. |
| `MODEL_DISCOVERY_REQUIRE_CAPABILITIES` | `text` | Comma-separated normalized capabilities. |
| `MODEL_DISCOVERY_DRY_RUN` | `false` | Computes and audits a diff without catalog or registry mutation. |
| `MODEL_DISCOVERY_FORCE_SYNC` | `false` | Forces a fresh fetch; it does not bypass filters or gates. |
| `MODEL_DISCOVERY_CANARY_PERCENT` | `5` | Percentage of optimizer-managed traffic eligible for canary. |
| `MODEL_DISCOVERY_CANARY_MIN_SUCCESSES` | `100` | Minimum successful canary calls before activation. |
| `MODEL_DISCOVERY_CANARY_MAX_HOURS` | `24` | Maximum canary duration. |
| `METRICS_ENABLED` | existing default | Controls the existing shared Prometheus registry. |
| `PUSHGATEWAY_URL` | unset | Enables existing cron metric push. |

The key is read only from the process environment. It is never stored in optimizer config, catalog payloads, run snapshots, metrics, logs, or API responses. The runtime base URL is a code constant for the production OpenRouter endpoint; tests inject a client/session rather than accepting an arbitrary user-provided URL.

### 4.2 Database-backed runtime configuration

Runtime-tunable non-secret values use the existing flattened key lookup in `get_optimizer_config()`. Add a `DEFAULT_MODEL_DISCOVERY_CONFIG` group and flatten it into `_DEFAULT_CONFIG` with `model_discovery.*` keys. Do not add a nested dictionary under a single key.

Environment values are bootstrap defaults. A database value can override non-secret runtime policy when explicitly set through the existing optimizer configuration mechanism. The key and feature gate remain environment-controlled.

The flattened keys are `model_discovery.max_price_per_1k`, `model_discovery.require_capabilities`,
`model_discovery.canary_percent`, `model_discovery.canary_min_successes`,
`model_discovery.canary_max_hours`, `model_discovery.stale_days`, `model_discovery.dry_run`, and
`model_discovery.force_sync`. One existing eval key is extended: `eval.judge_model_route`
selects the judge route and defaults to the current Groq `eval.judge_model` behavior.
`model_discovery.enabled` exists only as an environment flag, is never read from or written to the
database, and no database value can supply a secret (A9). The
existing 60-second configuration cache in `optimizer_config.py` applies unchanged, so a database
override takes effect within one cache interval; `dry_run` and `force_sync` from a manual request
apply only to that run and are not persisted.

### 4.3 Scheduler

The scheduler is the existing custom asyncio scheduler. Add a weekly helper with UTC weekday and time inputs rather than introducing APScheduler. Register the job from `setup_scheduler(app)` only when discovery is enabled. The job wraps execution with the existing `_run_with_metrics` path under the stable job name `model_discovery`.

The current `src/father/selfimprove/scheduler.py` owns `daily_outcome_job`; it is not the scheduler registration point. The existing cross-template task count must not change when discovery is disabled.

`setup_scheduler()` must return the list of tasks it created. `_start_background_tasks()` stores
that list in `app["_scheduler_tasks"]` and `_stop_background_tasks()` cancels and awaits it after
cancelling `_bg_tasks`. Today every job in `setup_scheduler()` is created with a bare
`asyncio.create_task()` and is therefore never cancelled explicitly, so a weekly discovery loop
would otherwise survive shutdown (A5). The contract asserted by
`tests/unit/test_father_engine.py` — exactly seven `_bg_tasks` with an exact set of coroutine
names — must remain valid, and `tests/unit/test_scheduler_registration.py`, which currently
expects exactly two `asyncio.create_task` calls when cross-template jobs are enabled, is updated
to expect the discovery job only when the feature is enabled. Generalizing the fix to every
existing scheduler job is backlog `DGR-2`, not v1-4 scope.

## 5. Discovery and reconciliation

### 5.1 Sync algorithm

1. Create a `running` discovery run with a correlation ID and redacted config snapshot.
2. Fetch `https://openrouter.ai/api/v1/models` using the documented pagination fields and `links.next`.
3. Validate the response envelope before processing any page.
4. Parse each model defensively. Invalid individual entries are counted and redacted; they do not abort valid entries.
5. Normalize provider ID, canonical slug, modalities, supported parameters, limits, prices, overrides, and metadata hash.
6. Apply the strict eligibility policy.
7. Reconcile valid entries in one database transaction using the unique provider/model identity.
8. Mark previously seen entries missing only after a complete successful fetch.
9. Mark a missing entry deprecated only after two consecutive complete successful syncs.
10. Commit catalog and run results together where possible.
11. Emit metrics and sanitized alerts, then close the run as `success`, `partial`, or `failed`.

Catalog sync is attempted first without an `Authorization` header. A 200 response with a valid
envelope is a successful keyless sync. A 401 or 403 response is the permanent run status
`auth_unavailable`: it is recorded, it alerts through `model_discovery_failed`, and it is retried
on the next scheduled run. It never advances missing counters and never degrades into a retry
loop. The OpenRouter Models API documentation lists a global `apiKey` security requirement, so
this is a tested contract rather than an assumption (A6).

A timeout, cancellation, invalid envelope, incomplete pagination, or database failure must not advance missing counters. A partial item parse is recorded as `partial` and is not sufficient for deactivation.

### 5.2 Eligibility

A candidate is eligible when all required capabilities are present and:

- prompt and completion prices are numeric and non-negative;
- the maximum applicable prompt price per 1K is at most the configured limit;
- the maximum applicable completion price per 1K is at most the configured limit;
- fixed request and conditional costs are stored and passed to the cost budget;
- required text modalities are present under the default policy;
- an alias or expiring model is not promoted without its stable target and expiration being recorded.

A model is not made active merely because it is free, cheap, new, or has a capability. Discovery creates a candidate only. The phrase “free models” in the original acceptance criteria is removed because model pricing changes and the API did not support the draft's examples as a stable eligibility rule.

### 5.3 Manual override

An operator can deactivate or reactivate a route through an authenticated optimizer route. The request must include an actor and reason. The service writes the dedicated override fields and a lifecycle event in the same transaction.

A manual deactivation wins over every sync, promotion, canary, and fallback reactivation. Manual reactivation is also audited and does not erase the previous deactivation history.

### 5.4 Dry run and force sync

`dry_run=true` returns the exact catalog additions, updates, missing candidates, rejected entries, and policy decisions without mutating catalog or registry data. `force_sync=true` bypasses only the unchanged-payload short circuit. It does not bypass price, capability, pagination, manual override, evaluation, or canary rules.

## 6. Execution and fallback

### 6.1 Provider adapter contract

The router passes a route descriptor, messages, temperature, deadline, circuit name, and retry metrics to an adapter. Each adapter returns normalized text and usage data.

- The Groq adapter delegates to the existing `src/father/groq_client.py` behavior and default model.
- The OpenRouter adapter uses the OpenAI-compatible chat endpoint, the exact provider model ID, and the environment key.
- The OpenRouter adapter does not log authorization headers, request bodies, or user content.
- The OpenRouter adapter fails closed when the key is absent.
- The router records provider and route identity without changing the public direct-call API.

The existing `chat_completion()` function remains a Groq-compatible wrapper for direct callers. Provider-aware callers use the router explicitly. This prevents an imported OpenRouter ID from being accidentally sent to Groq.

`chat_completion()` and `execute_variant()` accept optional keyword-only `route` and `db_cfg`
arguments. With both omitted or `None` they behave exactly as today, a direct Groq call. When
`route` is supplied the router dispatches to that provider; when only `db_cfg` is supplied the
router resolves the default managed route. Every existing call site is updated in the same phase
and covered by regression tests: `src/father/routes/fallback.py:206`,
`src/father/selfimprove/answer_generators.py:157`, `src/father/selfimprove/detect.py:93`,
`src/father/selfimprove/variant_executor.py:35,67`, and
`src/father/selfimprove/eval_gate.py:166` (A4). The LLM-as-Judge route stays on Groq by default
and is configurable through the flattened key `eval.judge_model_route`.

### 6.2 Route resolution and fallback

`get_active_models()` continues to return legacy names for existing consumers. New code uses `get_active_routes()` and `get_route_chain()`. A route chain accepts provider-aware entries and converts legacy strings to Groq routes.

Three lookups exist and must not be conflated (A7). `get_fallback_chain()` in
`model_registry.py` builds a chain of runtime model routes and is consumed by
`optimizer_assignment.py:31`. `_get_fallback_chain()` in `eval_gate.py:79-95` builds a chain of
golden-set fixture names and is unrelated to model routing. `get_active_routes()` and
`get_route_chain()` are the new provider-aware readers. The LLM router is the only entry point
for model-route fallback, and `get_active_models()`, which has no internal caller, stays as a
compatibility helper.

For optimizer-managed model selection, the router:

1. Resolves the selected model variant's provider-aware route.
2. Checks active lifecycle state, manual override, capability requirements, and cost budget.
3. Calls the provider adapter with deadline, retry, and circuit protection.
4. On a permanent route failure or an open circuit, advances to the next permitted route.
5. Records the selected fallback and the failed route in lifecycle/audit events.
6. Stops when no permitted route remains and raises the existing typed failure to the caller.

A fallback never bypasses the manual override, a cost budget, or the promotion state. Direct Groq calls do not silently enter an OpenRouter fallback chain.

### 6.3 Optimizer integration

`optimizer_assignment.resolve_optimizer_config()` returns a provider-aware route alongside the existing prompt and budget context. `select_optimizer_variant()` returns the route and makes it available to the model variant executor.

The current optimizer layer is shadow-only in `bandit_assignment.py`. Phase 3 must materialize and select an optimizer-managed model route before canary traffic can be measured. Direct model calls outside that managed path remain Groq control traffic.

The 5% canary uses a stable assignment key scoped to the optimizer-managed request. It applies only to eligible active/canary routes. The minimum successful-call count and maximum duration are evaluated by the promotion service.

## 7. Promotion lifecycle

### 7.1 State machine

```text
discovered
    |
    v
shadow --> failed
    |
    v
evaluated --> failed
    |
    v
canary --> evaluated
    |
    v
active --> deprecated
```

A manual override can move a route to `inactive` from any non-terminal state and records the reason. A failed route can be retried only after a new catalog version or a new evaluation run.

### 7.2 Shadow

Shadow uses only the versioned synthetic golden set. It verifies that the route is reachable through the OpenRouter adapter, returns valid structured output where the fixture requires it, and records latency, token usage, and estimated cost. It does not send production conversations, user IDs, or live application payloads.

Every shadow and evaluation run records the resolved `golden_set_version_id` together with the
`content_sha256` of the exact case set that was loaded. Today the loader reads JSON files from
`tests/fixtures/golden_sets` (`eval_gate.py:28,68-76`) and `GoldenSetMetadata` stores no content
hash, so a version row alone does not prove which cases were sent to a third-party provider
(A2). Promotion is blocked unless the recorded hash matches the hash bound to that version.

### 7.3 Evaluation

Evaluation reuses the existing `eval_gate.py` contract and thresholds from flattened optimizer config:

- minimum quality from `eval.min_quality`, default `0.7`;
- maximum p99 latency from `eval.max_latency_p99_ms`, default `5000`;
- the existing golden-set fallback and version resolution;
- the existing LLM-as-Judge behavior for the judge route.

The evaluated model route must be passed through the provider-aware executor. `evaluate_variant()` already accepts `db_cfg` but does not forward it to `execute_variant()` (`eval_gate.py:173-240`); the provider-aware call receives both `db_cfg` and the route, and the resolved `golden_set_version_id` plus `content_sha256` are written to the evaluation result and lifecycle event. A failed threshold, missing golden set, content-hash mismatch, unknown version ID, invalid response, missing key, or provider error leaves the candidate in `evaluated` or `failed` and prevents activation.

### 7.4 Canary and activation

Canary traffic is 5% of optimizer-managed traffic, requires at least 100 successful calls, and expires after 24 hours. The route must also have no active guardrail regression, no unresolved provider circuit, and no cost-budget breach. Passing all conditions creates an `activated` event and makes the route eligible for the configured fallback chain.

A canary regression returns the route to `evaluated`, pauses canary traffic, and emits an alert. It does not silently switch the candidate back to active.

### 7.5 Missing models and deprecation

After two consecutive complete successful syncs, a missing catalog entry is marked `deprecated`. An active route with a valid permitted fallback is removed from new assignments. If no valid fallback exists, the route remains active temporarily and emits a critical alert. Manual overrides are never overwritten.

The catalog's `expiration_date` is retained. A route whose expiration is inside the canary window cannot be promoted automatically without an explicit policy decision and a new evaluation.

## 8. API and operator controls

The routes follow the existing authenticated route model. No new unauthenticated public endpoint is introduced.

Each endpoint is declared on the shared `RouteTableDef` with the `@require_auth` decorator,
following `src/father/routes/analytics.py:14-16` and `src/father/routes/bots.py:15-16`, so the
production entry point `create_app()` in `src/bot/father.py:343` registers it. `require_auth`
compares the `X-API-Key` request header against the `BOT_MASTER_KEY` environment variable and
returns 401 when they do not match (`src/father/auth.py:14-22`), so no new credential mechanism
is introduced. The endpoints must not be added only inside `setup_routes()`: that function is not
called by the application, which is why the pre-existing `/optimizer/*` handlers and `/metrics`
are currently unreachable in production (A1, A12, backlog `DGR-1`). Reachability and
authentication are tested against the real `create_app()` application, not against
`setup_routes()`.

- `GET /optimizer/models` returns catalog candidates, normalized policy results, lifecycle state, last seen time, and provider identity.
- `POST /optimizer/models/sync` accepts `dry_run` and `force_sync` and records the actor and run ID.
- `POST /optimizer/models/{route_key}/override` accepts `is_active`, `reason`, and `actor`; it writes the override and audit event atomically.
- `GET /optimizer/models/{route_key}/history` returns lifecycle events without exposing raw secrets or request bodies.

The API does not return `OPENROUTER_API_KEY`, raw authorization headers, or user conversation data.

## 9. Observability and alerts

### 9.1 Reused infrastructure

Use the existing shared registry in `src/father/observability/metrics.py`, the existing `with_retry()` policies, `DeadlineContext`, `CircuitBreaker`, `Alert`/`AlertNotifier`, `/metrics`, and `push_job_metrics()`.

The OpenRouter dependency uses `dependency="openrouter"`. The weekly job uses the existing `cron_job_success` and `cron_job_duration_seconds` gauges with job name `model_discovery`.

`provider` is added as a label to all six `llm_*` collectors: `llm_requests_total`,
`llm_request_duration_seconds`, `llm_tokens_total`, `llm_cost_usd_total`, `llm_errors_total`, and
`llm_latency_percentile`. Today they are labelled `agent_role`, `model`, and an optional third
label, and the only producer is `src/father/groq_client.py:60-82` (A8). This changes the exposition
contract, so the collectors and every producer change in one commit in Phase 1, and any dashboard
or alert consuming `llm_*` series is updated in the same phase. No call site may emit an unlabelled
series afterwards. The `cb_state{circuit_name=...}` gauge, the 60-second configuration cache, and
`push_job_metrics()` are unchanged. `/metrics` itself is registered only inside `setup_routes()`;
that pre-existing wiring gap is backlog `DGR-1` and v1-4 does not depend on it.

Add only the metrics needed for lifecycle state, discovery outcomes, and canary progress. Do not create duplicate counters for functionality already represented by cron, dependency, retry, timeout, or circuit-breaker metrics.

### 9.2 Alerts

The following alerts use the existing `Alert` signature and `AlertNotifier`:

- `model_discovery_stale`: no successful complete run within the configured interval, default 10 days;
- `model_discovery_failed`: consecutive sync failures;
- `model_discovery_partial`: invalid items or incomplete pagination;
- `model_candidate_missing_fallback`: a missing active route has no valid fallback;
- `model_canary_regression`: canary guardrail or cost regression;
- `model_promotion_blocked`: missing key, failed evaluation, or unresolved gate;
- `openrouter_circuit_open`: provider circuit remains open beyond recovery policy.

Alert summaries contain route IDs and run IDs, not secrets or request bodies. Pushgateway delivery follows the existing job convention and is best-effort after job completion.

## 10. Error handling and security

- Missing `OPENROUTER_API_KEY` permits only public catalog sync; it blocks OpenRouter execution and promotion.
- `MODEL_DISCOVERY_ENABLED=false` prevents scheduler registration and manual promotion side effects.
- Invalid API responses, incomplete pagination, timeouts, cancellation, and database failures are recorded without advancing missing state.
- Invalid individual model records are rejected and counted; they are not silently converted to free models.
- Retryable HTTP failures include connection errors, timeouts, 429, 408, and 5xx responses. `Retry-After` is honored when present.
- Authentication, validation, and schema errors are permanent for the run and do not retry indefinitely.
- The circuit breaker is process-wide per provider, not recreated per request. `circuit_breaker.py:33-195` has no shared instance today because every caller constructs its own, so a `get_circuit(name)` factory returns a lazily created process-wide breaker for `groq` and `openrouter`, `cb_state{circuit_name="openrouter"}` exposes its state, breaker settings come from the flattened discovery config, and there is no runtime reset path. State is cleared by process restart, and test fixtures reset the global so suites do not inherit a tripped breaker (A10).
- The API host is fixed to the documented OpenRouter production host; tests use dependency injection rather than arbitrary remote URLs.
- All authorization headers and request bodies are excluded from logs, metrics, exception text, and persisted snapshots.
- The system never sends production conversations to OpenRouter during shadow or evaluation.
- Existing cost budgets are checked before a managed OpenRouter call. Catalog prices are estimates and are labeled as such when cost metrics are recorded.

## 11. Testing strategy

### 11.1 Unit tests

Add focused tests for:

- OpenRouter response envelope and `data` parsing;
- offset/limit and `links.next` pagination;
- malformed individual records;
- real price-to-per-1K decimal conversion;
- conditional pricing overrides and unavailable prices;
- strict price and capability filtering;
- text, tools, vision, and JSON capability normalization;
- dry-run and force-sync behavior;
- provider/model identity and alias collision handling;
- manual override precedence;
- missing-model debounce and deprecation;
- all lifecycle transitions and invalid transitions;
- synthetic-only shadow payload selection;
- evaluation threshold failure;
- canary sampling, minimum sample, timeout, and regression;
- provider adapter success, missing-key failure, timeout, retry, and circuit behavior;
- cross-provider fallback selection;
- direct Groq calls remaining on Groq;
- weekly scheduler registration, task ownership, and cancellation during cleanup;
- `create_app()` exposing `/optimizer/models*` and rejecting unauthenticated requests, plus a regression guard that `setup_routes()` is not the production registration path;
- golden-set `content_sha256` pinning and mismatch rejection;
- unauthenticated catalog sync returning 401/403 and recording `auth_unavailable` without advancing missing state;
- the unchanged seven-task `_bg_tasks` contract alongside the new tracked scheduler task;
- the legacy Groq default path of `chat_completion()` and `execute_variant()` for every existing call site;
- presence of the `provider` label on every `llm_*` series;
- migration model and constraint metadata, named constraints, and a single `alembic heads` result.

Use fixture payloads based on the official OpenRouter schema. Tests must not call the live OpenRouter service.

### 11.2 Integration tests

Add mocked integration coverage for:

- a complete multi-page catalog sync;
- catalog transaction rollback on database failure;
- no registry mutation during catalog-only sync;
- optimizer-managed route selection through Groq and OpenRouter adapters;
- fallback from an OpenRouter circuit-open response to Groq;
- operator override and lifecycle history endpoint behavior, exercised through the real `create_app()` application with and without a valid `X-API-Key` header compared against `BOT_MASTER_KEY` (`src/father/auth.py:14-22`);
- shutdown cancelling the weekly discovery task;
- `/metrics` and Pushgateway emission for a discovery job;
- migration upgrade and downgrade in the repository's supported database test setup.

### 11.3 Regression and quality gates

Run the relevant targeted tests with:

```text
.venv/bin/python -m pytest -q --no-cov <paths>
```

Run lint on every changed Python file with:

```text
.venv/bin/python -m ruff check <paths>
```

The repository currently has unrelated baseline failures involving the integration sessionmaker, missing `BOT_MASTER_KEY`, existing father-schema tests, and a full-suite timeout. New work must not hide or reclassify those failures. The completion report must list targeted evidence separately from the pre-existing full-suite baseline.

## 12. Acceptance criteria

| Criterion | Verification |
|---|---|
| Feature disabled by default | No weekly task is registered and no discovery side effect occurs when `MODEL_DISCOVERY_ENABLED` is false. |
| Endpoint reachability and auth | `create_app()` registers `/optimizer/models*`; unauthenticated requests get 401 and authenticated requests succeed. |
| Golden-set content pinning | Shadow/evaluation records `golden_set_version_id` plus `content_sha256`; a mismatch blocks promotion. |
| Clean shutdown | The weekly discovery task is cancelled during cleanup and no scheduler task survives. |
| Public catalog can run without key | An unauthenticated 200 syncs successfully; 401/403 records `auth_unavailable` and alerts; OpenRouter execution and promotion stay blocked. |
| Provider-safe identity | Catalog and registry use provider plus exact provider model ID; no unnamespaced OpenRouter ID is sent to Groq. |
| Correct pricing | API per-token prices are converted to per-1K values with decimal arithmetic; unavailable prices are not treated as free. |
| Strict policy | Candidates over the configured token limit are rejected even if they advertise tools or vision. |
| Real capabilities | Parser uses architecture modalities and supported parameters, not a fabricated top-level capabilities object. |
| No direct activation | A successful catalog sync creates candidates and audit data but does not activate a runtime route. |
| Manual protection | A manually deactivated route remains inactive after sync, promotion, canary, and fallback processing. |
| Promotion gates | A route cannot become active without successful shadow, golden-set evaluation, and canary criteria. |
| Privacy | Shadow/evaluation sends only versioned synthetic golden-set data. |
| Provider fallback | A managed OpenRouter failure can select a permitted Groq fallback and records the transition. |
| Deprecation safety | Two complete missing syncs deprecate a candidate; an active route without fallback remains active and alerts. |
| Observability | Existing metrics, retry, circuit, alert, and Pushgateway paths receive the new provider/job data. |
| Migration | The new revision is generated against the head that exists at implementation time, `alembic heads` reports a single head, new tables exist on a fresh `create_all` database, and the downgrade is tested. |
| Quality gates | New targeted tests and Ruff checks pass; unrelated baseline failures remain explicitly documented. |

## 13. Rollout and rollback

### Rollout

1. Deploy migration and provider-aware models with all feature flags disabled.
2. Deploy Groq adapter compatibility and provider-aware metrics.
3. Run catalog sync in dry-run mode and compare the diff.
4. Enable weekly catalog sync without an OpenRouter key.
5. Provision the key through the process environment and run synthetic shadow/evaluation.
6. Enable canary for optimizer-managed traffic only.
7. Activate only routes that pass all gates.
8. Review metrics, cost, alerts, and lifecycle history before increasing exposure.

### Rollback

1. Set `MODEL_DISCOVERY_ENABLED=false` and stop canary/promotion processing.
2. Remove the route from managed fallback configuration through the audited override path.
3. Preserve catalog, run, and lifecycle history for diagnosis.
4. Revert application code only after active traffic is returned to the previous Groq route.
5. Do not automatically run `alembic downgrade`; any destructive migration rollback requires a separate explicit confirmation and data-safety check.

## 14. Decision mapping to principal design and code

Every decision that changes or extends the earlier design is marked as an amendment.

| Decision | Approved design or code source | Existing architecture pattern | Rationale and status |
|---|---|---|---|
| Add OpenRouter execution | User approval 2026-09-26; `src/father/groq_client.py:17-84`; `src/father/selfimprove/optimizer_assignment.py:31-50` | Provider adapter boundary around the existing Groq client | AMANDMAN: fixes the original provider mismatch; execution is not added until the key and gates pass. |
| Preserve Groq and allow cross-provider fallback | `src/father/groq_client.py:27-84`; `src/father/selfimprove/model_registry.py:18-49` | Existing fallback-chain lookup and Groq default | AMANDMAN: prevents a failed OpenRouter route from taking down managed traffic. |
| Keep discovery separate from runtime registry | `src/models/father/optimizer_models.py:67-79`; migration `7779407142b1:101-120` | Existing SQLAlchemy registry and explicit optimizer tables | AMANDMAN: catalog metadata, promotion, and manual override have different lifecycles. |
| Provider-aware identity | `model_registry.py:31-45` currently keys by `model_name` | Legacy `upsert_model` and `DEFAULT_MODELS` compatibility | AMANDMAN: add provider plus exact provider model ID and a deterministic route key; do not silently merge names. |
| Backfill existing rows as Groq | `src/father/groq_client.py:17`; `model_registry.py:15` | Existing direct Groq default and fallback list | AMANDMAN: preserves current behavior while making old routes explicit. |
| Use custom weekly scheduler | `src/father/scheduler.py:36-119,121-195`; `src/bot/father.py:20-22` | `run_daily_at`, `run_hourly`, `setup_scheduler` | AMANDMAN: add a weekly helper to the existing asyncio scheduler, not APScheduler. |
| Register only under feature gate | `scheduler.py:123-195`; `src/father/selfimprove/optimizer_config.py:72-135` | Existing app flags and environment flags | AMANDMAN: discovery is off by default; public catalog sync and runtime execution have separate gates. |
| Follow documented pagination | Official URL below; OpenRouter Models API `offset`, `limit`, `links.next`, `data` | Existing retry/deadline patterns in `src/father/observability/retry.py:64-90` and `timeout.py:14-44` | AMANDMAN: the original draft parsed the wrong top-level collection and omitted pagination. |
| Parse actual model schema | Official URL below; live response example | `eval_gate.py:30-65` defensive fixture validation | AMANDMAN: replace invented `capabilities` and `max_tokens` assumptions with architecture, supported parameters, context, and per-request limits. |
| Convert price units | Official URL below; `model_registry.py:18-29` cost consumers | Decimal-safe persistence and existing optimizer cost budget | AMANDMAN: OpenRouter prices are USD per token; registry catalog costs are USD per 1K. Conditional overrides are retained and conservatively filtered. |
| Strict price filter | User approval 2026-09-26 | `optimizer_config.py:25-36` flattened eval defaults | AMANDMAN: no capability bypass; default limit is 0.50 USD per 1K for prompt and completion. |
| Text-only default | User approval 2026-09-26; `eval_gate.py:173-235` | Existing text-oriented model variants | AMANDMAN: tools, vision, and JSON mode are opt-in normalized capabilities. |
| Synthetic-only evaluation | User approval 2026-09-26; `2026-09-14...golden-set...:17-24` | Existing versioned golden-set evaluator | AMANDMAN: no production user data is sent to OpenRouter. |
| Reuse golden-set thresholds | `optimizer_config.py:25-36`; `eval_gate.py:203-207,257-285` | `eval.min_quality`, `eval.max_latency_p99_ms`, and `evaluate_variant` | AMANDMAN: discovery promotion uses the approved evaluator rather than a second scoring implementation. |
| Three-stage promotion | User approval 2026-09-26; `eval_gate.py:173-286`; `optimizer_ops.py:456-468` | Existing evaluator, rollback, and `ExperimentEvent` audit | AMANDMAN: shadow, evaluation, and canary are mandatory before activation. |
| Canary scope | User approval 2026-09-26; `bandit_assignment.py:166-173` | Existing shadow-only optimizer boundary | AMANDMAN: only optimizer-managed model selection receives 5% canary; direct calls remain Groq control traffic. |
| Canary values | User approval 2026-09-26; `optimizer_config.py:38-43` | Existing auto-rollback and budget configuration | AMANDMAN: 5%, 100 successful calls, 24-hour maximum, with guardrail rollback. |
| Manual override fields | `optimizer_ops.py:515-603,606-649` | Existing reviewed-by, reason, and audit event patterns | AMANDMAN: provenance no longer doubles as override state; every override has actor, reason, and time. |
| Missing-model debounce | User approval 2026-09-26; `src/father/observability/alerts.py:17-43` | Existing typed alerts and notifier | AMANDMAN: two complete successful syncs are required; no valid fallback means retain and alert. |
| Audit and history | `optimizer_ops.py:456-468,574-589,635-647` | `ExperimentEvent` payload audit | AMANDMAN: add model-specific lifecycle events so discovery and promotion history is queryable. |
| Reuse metrics | `src/father/observability/metrics.py:23-119`; `2026-09-23...observability...:52-92` | Shared `REGISTRY`, pull `/metrics`, Pushgateway | AMANDMAN: reuse existing collectors and add only lifecycle/discovery-specific series. |
| Provider label on LLM metrics | `metrics.py:23-44`; `groq_client.py:60-82` | Existing LLM metric taxonomy | AMANDMAN: update the provider-aware LLM metric contract and all call sites together so provider identity is not lost. |
| Reuse retry/circuit/deadline | `retry.py:26-90`; `circuit_breaker.py:33-195`; `timeout.py:14-44` | Component policies and HALF_OPEN circuit | AMANDMAN: extend HTTP classification for 429/408/5xx and use a process-wide OpenRouter circuit. |
| Use `Alert` and `AlertNotifier` | `alerts.py:17-99`; observability design `§8` | Structured log, Alertmanager, Slack, Telegram | AMANDMAN: no new alert signature or direct channel implementation. |
| Manual sync and override routes | `src/father/routes/__init__.py:96-123`; `src/father/routes/optimizer.py:60-74` | Existing optimizer route registration and config override | AMANDMAN: expose auditable model controls through the existing authenticated route family. |
| Use current migration head | `alembic/versions/4d04c089a8c7...:1-35` | Alembic revision chain | AMANDMAN: no placeholder revision; verify the actual head before generating the migration. |
| Remove false free-model acceptance | Original draft lines 651-663; OpenRouter live pricing | Evidence-based acceptance criteria | AMANDMAN: no hard-coded claim that named models are free; eligibility is data-driven and price changes over time. |
| Preserve test baseline | `tests/integration/conftest.py:38`; repository AGENTS known limitations | Targeted pytest plus Ruff commands | AMANDMAN: new success evidence must distinguish targeted tests from unrelated baseline failures. |
| Do not use missing parent spec | `docs/superpowers/backlog.md:78-88` references a file absent from git | Existing approved docs and source code | AMANDMAN: correct document links; do not cite a nonexistent principal design as evidence. |
| A1 — Declare endpoints on the shared route table with auth | `src/bot/father.py:343`; `src/father/routes/__init__.py:33,96-123`; `tests/unit/test_observability_metrics.py:31`; `src/father/routes/analytics.py:14-16` | Decorator-based `RouteTableDef` plus `require_auth` | AMANDMAN (round 2): the existing optimizer handlers are reachable only through an uncalled `setup_routes()`; new model endpoints follow the pattern production actually registers, and the gap itself is backlog `DGR-1`. |
| A2 — Pin golden-set content by hash | `eval_gate.py:28,68-76`; `golden_set_metadata.py:142-187`; `src/models/father/golden_set_metadata.py:16-29` | Existing versioned evaluator plus metadata service | AMANDMAN (round 2): a version row without a content hash cannot prove what was sent to a third party; `content_sha256` is required and the storage decision is escalated to the v1-1 design as `DGR-4`. |
| A3 — Normative registry schema | `optimizer_models.py:67-79`; `model_registry.py:15-52`; migration `7779407142b1:101-120` | Named constraints and explicit backfill, as in the existing optimizer migration | AMANDMAN (round 2): `route_key`, `lifecycle_state`, and `catalog_id` get deterministic derivation, named constraints, and a single-writer rule against `is_active`. |
| A4 — Optional `route`/`db_cfg` propagation | `variant_executor.py:35,67`; `eval_gate.py:166,226-236`; `fallback.py:206`; `answer_generators.py:157`; `detect.py:93` | Existing Groq wrapper kept as the default path | AMANDMAN (round 2): provider awareness must be additive; every call site is listed and regression-tested so no direct call silently changes provider. |
| A5 — Track and cancel scheduler tasks | `scheduler.py:127-194`; `bot/father.py:304-326`; `tests/unit/test_father_engine.py:101-137` | Existing `_bg_tasks` ownership pattern | AMANDMAN (round 2): a weekly job must not survive shutdown; the seven-task test contract stays intact, and generalizing the fix is `DGR-2`. |
| A6 — Explicit keyless-sync contract | OpenRouter Models API documentation `apiKey` security; unauthenticated `GET` during review | Existing permanent-versus-retryable error classification | AMANDMAN (round 2): 401/403 becomes `auth_unavailable` instead of an undocumented assumption, and never advances missing state. |
| A7 — Separate the three lookups | `model_registry.py` `get_fallback_chain`; `eval_gate.py:79-95`; no internal caller for `get_active_models` | Existing registry and evaluator services | AMANDMAN (round 2): prevents an implementation from reusing the golden-set chain for model routing. |
| A8 — Atomic `provider` metric label | `metrics.py:23-44`; `groq_client.py:60-82` | Shared registry with a single producer | AMANDMAN (round 2): the exposition change is breaking, so collectors and producers move together and consumers are listed for the same phase. |
| A9 — Named configuration keys | `optimizer_config.py:25-36,72-135` | Flattened key lookup with a 60-second cache | AMANDMAN (round 2): exact keys are fixed, and `enabled` plus secrets stay environment-only. |
| A10 — Process-wide circuit singleton | `circuit_breaker.py:33-195` | Existing `HALF_OPEN` state machine and `cb_state` gauge | AMANDMAN (round 2): one breaker per provider instead of one per request, with a test-reset hook. |
| A11 — Migration and `create_all` wiring | `bot/father.py` `_init_db`; `alembic/env.py` `include_object`; head `4d04c089a8c7`; `tests/unit/test_migration_golden_set_metadata.py` | Existing dual path: runtime `create_all` plus Alembic | AMANDMAN (round 2): new tables must be exported for `create_all` and migrated from the head that actually exists; the stale test constant is corrected. |
| A12 — Do not depend on `/metrics` wiring | `src/father/routes/__init__.py:48-51`; `create_app()` | Existing metrics handler behind `metric_enabled()` | AMANDMAN (round 2): v1-4 observability is described as Pushgateway and registry reuse; scraping stays an open item (`DGR-1`). |

## 15. Principal references and implementation map

- OpenRouter Models API: https://openrouter.ai/docs/api/api-reference/models/list-all-models-and-their-properties
- Approved golden-set design: `docs/superpowers/specs/2026-09-14-si67-v1-1-golden-set-eval-gate.md`
- Approved observability design: `docs/superpowers/specs/2026-09-23-observability-stack-design.md`
- Existing SI-6/7 gap analysis: `docs/superpowers/specs/2026-09-12-si67-v1-1-2-gap-analysis.md`
- Current registry model: `src/models/father/optimizer_models.py:67-79`
- Current registry service: `src/father/selfimprove/model_registry.py:1-57`
- Current Groq client: `src/father/groq_client.py:1-84`
- Current custom scheduler: `src/father/scheduler.py:1-195`
- Current optimizer assignment: `src/father/selfimprove/optimizer_assignment.py:20-67`
- Current golden-set evaluator: `src/father/selfimprove/eval_gate.py:1-286`
- Current optimizer audit patterns: `src/father/selfimprove/optimizer_ops.py:456-468,574-589,635-647`
- Current observability metrics: `src/father/observability/metrics.py:21-127`
- Current alert delivery: `src/father/observability/alerts.py:17-99`
- Current Pushgateway helper: `src/father/observability/pushgateway.py:13-31`
- Current optimizer routes: `src/father/routes/__init__.py:96-123` (registered only by the uncalled `setup_routes()`)
- Production route registration: `src/bot/father.py:343`
- Background-task ownership: `src/bot/father.py:304-326`
- Golden-set metadata service: `src/father/selfimprove/golden_set_metadata.py:142-187`
- Golden-set metadata model: `src/models/father/golden_set_metadata.py:16-29`
- Route authentication: `src/father/auth.py:10-22`
- Scheduler registration tests: `tests/unit/test_father_engine.py:101-137`, `tests/unit/test_scheduler_registration.py`
- Migration test with the stale head constant: `tests/unit/test_migration_golden_set_metadata.py`
- Current Alembic head: `4d04c089a8c7`

## 16. Final approval gate

This document is an amended design, not an implementation plan. Round 1 added the provider-aware scope after the initial draft; round 2 applied the twelve design-gap corrections `A1`–`A12` on 2026-09-26, each recorded in the amendment table with its code evidence. Before writing the plan, the user must review this file and approve the provider-aware scope, the three-phase rollout, the strict price policy, the synthetic-only evaluation boundary, the 5% optimizer-managed canary, and the round-2 corrections. After approval, the next workflow step is `writing-plans`; implementation and subagent execution remain gated until that plan is complete.
