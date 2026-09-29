# Batch Evaluation + Human Override Implementation Plan (v1-19, v1-20)

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** (1) Fix v1-17 test regressions, (2) add batch evaluation API `POST /optimizer/evaluate/batch` (v1-19), (3) add human override force-approve + rollback (v1-20, covers v1-13 audit log), per approved specs `docs/superpowers/specs/2026-09-25-batch-evaluation-api-design.md` and `docs/superpowers/specs/2026-09-25-human-override-force-approve-design.md`.

**Order:** Korisnik je odobrio redom: **v1-19 pa v1-20** (nakon zajedničkog popravljanja v1-17 regresija, koje su deo ovog rada — nalaz A3 iz oba spec-a).

## Global Constraints

- Repo root: `/home/dju/ai-workspace/development/moj_bot_sistem` (grana `main`). Koristiti `workdir` za sve bash komande.
- Test: `.venv/bin/python -m pytest -q --no-cov <path>`; Lint: `.venv/bin/python -m ruff check <paths>`. Commit: `git commit --no-verify` (pre-commit `kucni-red` blokira).
- **No new DB tables / migrations** in v1-19 or v1-20. v1-20 reuses existing columns + `ExperimentEvent`.
- `evaluate_variant` ALWAYS calls `resolve_golden_set_version_id(db_cfg, name, version_id)` → any test with `db_cfg=None` MUST mock it (this is the v1-17 regression root cause).
- `evaluate_variant` return shape (eval_gate.py:269-279): `variant_id`, `golden_set` (NE `golden_set_name`), `golden_set_version_id`, `quality_score`, `latency_p99_ms`, `passed`, `min_quality_threshold`, `max_latency_threshold_ms`, `details`. Do NOT rename `golden_set`.
- `GoldenSetNotFoundError` class does NOT exist — code raises `FileNotFoundError` (eval_gate.py:65,120,143) and `ValueError` (schema). Batch maps them to `error_type` strings.
- v1-17 schema regression: `GoldenSetMetadata` registers in SQLAlchemy metadata WITH schema `father` (key `father.f_golden_set_metadata`) while its FK parents (`f_experiments`, `f_optimizer_change_proposals`) and the conftest `sm` fixture are schema-less → `NoReferencedTableError` in SQLite `create_all`. Fix direction: make `GoldenSetMetadata` schema-less in model metadata (registration is runtime `rebind_father_schema`-driven; M1 migration already applies schema per-dialect via `_schema_arg()`), matching `f_experiments`/`f_optimizer_change_proposals` convention.
- WIP sweep: ako neki od diraanih fajlova ima ranije necommitovane izmene → prvo `git status`; poštedeti postojeći WIP (task commit) umesto mešanja u ovaj rad. `stash@{0}` (fix/fk-krug) NE dirati.
- Na kraju: zabeležiti sve promene u ledger `.superpowers/sdd/observability-progress.md`.

---

# PHASE A — v1-17 regression fixes (pre-requisite, nalaz A3)

## Task 0: Fix v1-17 test regressions (test_eval_gate 4 failed + test_si6_si7 2 errors + test_crossbot_quality 3 errors)

**Files:**
- Modify: `src/models/father/golden_set_metadata.py` (remove `{"schema": FATHER_SCHEMA}` from `__table_args__` → schema-less registration, same as `f_experiments`/`f_optimizer_change_proposals`)
- Modify: `tests/unit/test_eval_gate.py` (`TestEvaluateVariant` 4 tests — add `mock_resolve_version_id` fixture usage so `db_cfg=None` doesn't hit real DB)

**Interfaces:**
- Consumes: nothing.
- Produces: green `test_eval_gate.py`, `test_si6_si7_integration.py`, `test_crossbot_quality.py`, plus full existing suite unaffected.

- [ ] **Step 1: Verify baseline failures**
  ```bash
  .venv/bin/python -m pytest -q --no-cov tests/unit/test_eval_gate.py tests/unit/test_si6_si7_integration.py tests/unit/test_crossbot_quality.py 2>&1 | tail -5
  ```
  EXPECT: 4 failed + 2 errors + 3 errors (and note `_engine_key` AttributeError / `NoReferencedTableError`).

- [ ] **Step 2 (RED): Write/adapt failing tests for schema fix**
  - `tests/unit/test_migration_golden_set_metadata.py` + `test_migration_golden_set_version_fk.py` should already exercise the metadata via `sm`; confirm they fail BEFORE the model change by adding (if not present) an assertion that `Base.metadata` FK from `f_optimizer_change_proposals.golden_set_version_id` resolves:
    ```python
    assert "f_golden_set_metadata" in Base.metadata.tables  # schema-less key
    ```

- [ ] **Step 3 (GREEN): Make `GoldenSetMetadata` schema-less**
  In `src/models/father/golden_set_metadata.py`, drop the `{"schema": FATHER_SCHEMA}` entry from `__table_args__` (keep `UniqueConstraint("name", "version")`). Verify `rebind_father_schema` still matches prod behavior (registration schema is applied at runtime; prod uses `SET search_path` — `src/database.py`). Run:
  ```bash
  .venv/bin/python -m pytest -q --no-cov tests/unit/test_si6_si7_integration.py tests/unit/test_crossbot_quality.py tests/unit/test_migration_golden_set_metadata.py tests/unit/test_migration_golden_set_version_fk.py
  ```
  EXPECT: all pass.

- [ ] **Step 4 (RED→GREEN): Fix `TestEvaluateVariant` — mock version resolution**
  The 4 tests in `TestEvaluateVariant` call `evaluate_variant(1, "booking_v1", variant_config)` with no `db_cfg` → `resolve_golden_set_version_id(None, ...)` → hits real DB in `_engine_key`. Add `mock_resolve_version_id` fixture (copy the `TestEvaluateVariantVersioning.mock_resolve_version_id` pattern, lines 166-169) as a fixture in `TestEvaluateVariant` and apply to the 4 async tests, setting `mock_resolve_version_id.return_value = 1`.
  ```bash
  .venv/bin/python -m pytest -q --no-cov tests/unit/test_eval_gate.py
  ```
  EXPECT: all pass (incl. TestEvaluateVariantVersioning unchanged).

- [ ] **Step 5: Full regression sweep**
  ```bash
  .venv/bin/python -m pytest -q --no-cov tests/unit/ 2>&1 | tail -3
  ```
  EXPECT: same pass count as before v1-17 plus new golden-set tests; no new failures.

- [ ] **Step 6: Ruff clean + commit**
  ```bash
  .venv/bin/python -m ruff check src/models/father/golden_set_metadata.py tests/unit/test_eval_gate.py
  ```
  Commit (no-verify): `fix(v1-17): golden-set metadata schema-less registration + mock version resolve in TestEvaluateVariant regressions`

---

# PHASE B — v1-19 Batch Evaluation API

## Task 1: `evaluate_variant_batch` in eval_gate.py + `tests/unit/test_eval_batch.py`

**Files:**
- Modify: `src/father/selfimprove/eval_gate.py`
- Create: `tests/unit/test_eval_batch.py`

**Interfaces:**
- Consumes: `evaluate_variant`, `load_golden_set_with_fallback`, `execute_variant`, `chat_completion`, `get_optimizer_config` (existing). Per-item keys: `variant_id` (int, required), `golden_set_name` (str, required), `golden_set_version_id` (int, opt), `variant_config` (dict, opt), `template` (str, opt), `intent` (str, opt).
- Produces:
  ```python
  async def evaluate_variant_batch(
      items: list[dict],
      max_concurrent_golden_sets: int = 3,
      db_cfg: Any = None,
  ) -> dict
  ```
  Returns `{"results": [...], "errors": [...], "aggregate": {...}, "execution_meta": {...}}` per spec §3.1.

- [ ] **Step 1 (RED): Write failing tests** `tests/unit/test_eval_batch.py`
  - Fixtures: reuse `mock_execute_variant`, `mock_chat_completion`, `mock_get_optimizer_config`, `mock_load_golden_set_with_fallback`, `mock_resolve_version_id` (copy pattern from `test_eval_gate.py`; add module-level `mock_resolve_version_id` returning 1).
  - Tests:
    1. `test_batch_groups_by_golden_set_and_sequential`: 2 items same golden set → `evaluate_variant` invoked once per item; RESULT has 2 `results`.
    2. `test_batch_parallel_across_golden_sets`: 2 items different golden sets, `max_concurrent_golden_sets=2` → gather across sets (assert overall works).
    3. `test_batch_partial_error_does_not_break_others` (definisan nalaz A3): 1 item missing golden set (`load_golden_set_with_fallback.side_effect = FileNotFoundError`) + 1 valid → `results` has 1, `errors` has 1 with `error_type == "NOT_FOUND"`, `aggregate["errors"] == 1`.
    4. `test_batch_aggregate_only_from_successful`: 1 pass + 1 error → `aggregate.total == 2`, `aggregate.passed == 1`, `aggregate.errors == 1`, `mean_quality` computed from successful item only.
    5. `test_batch_aggregate_by_golden_set`: mixed → `aggregate.by_golden_set["booking_v1"]["passed"]` correct.
    6. `test_batch_execution_meta`: `total_duration_ms` int, `golden_sets_executed_parallel` == unique set count, `items_per_golden_set_sequential` True.
    7. `test_batch_semaphore_limits_concurrency`: with `max_concurrent_golden_sets=1` and a slow `evaluate_variant` (asyncio.sleep), assert concurrency ≤ 1 (track overlapping start times).
    8. `test_batch_empty_items_returns_empty_result`: `items=[]` → `results == []`, `errors == []`, `aggregate.total == 0`.
    9. `test_batch_passthrough_returns_golden_set_key`: assert `results[0]["golden_set"] == "booking_v1"` (nalaz A1 — da ključ nije preimenovan).

- [ ] **Step 2 (GREEN): Implement `evaluate_variant_batch`**
  - Group items by `golden_set_name` (`collections.defaultdict(list)`), preserve item order within group, and preserve first-seen group order for stable groups list.
  - `asyncio.Semaphore(max_concurrent_golden_sets)`; `asyncio.gather` over groups; each group runs its items sequentially (single coroutine per group).
  - Each item in try/except `FileNotFoundError` → `errors.append({"variant_id":.., "golden_set": name, "error": str(e), "error_type": "NOT_FOUND"})`; `ValueError` → `"SCHEMA_INVALID"`; other Exception → `"EVAL_ERROR"`.
  - Successful item: append `result` dict from `evaluate_variant(...)` passthrough (do NOT rename `golden_set`).
  - `aggregate`: from successful only — `total` (all items), `passed`/`failed` from successful, `errors` count, `mean_quality` (mean of `quality_score`, 0.0 if none), `p99_latency_ms` (max of `latency_p99_ms`, since p99 across a batch ≈ worst case; 0 if none), `by_golden_set` per group (total/passed/failed/errors/mean_quality).
  - `execution_meta`: `total_duration_ms`, `golden_sets_executed_parallel` = len(groups), `items_per_golden_set_sequential=True`.
  - Clamp `max_concurrent_golden_sets` to 1–10 (if caller passes <1 → 1, >10 → 10).

- [ ] **Step 3: Ruff + run new tests + full unit sweep**
  ```bash
  .venv/bin/python -m ruff check src/father/selfimprove/eval_gate.py tests/unit/test_eval_batch.py
  .venv/bin/python -m pytest -q --no-cov tests/unit/test_eval_batch.py tests/unit/test_eval_gate.py
  ```

## Task 2: Runnable checks version (full test_eval_batch.py) + semantic guard

- [ ] **Step 1:** Add Redis/multipurpose-free runnable checks to `test_eval_batch.py` — make every test pure (no network/redis) so the file runs standalone with `sm`-free fixtures (all services are patched). Ensure `conftest.py` `_no_network` autouse fixture doesn't interfere.
- [ ] **Step 2:** Verify `test_eval_batch.py` as a stand-alone file (no module-level side effects):
  ```bash
  .venv/bin/python -m pytest -q --no-cov tests/unit/test_eval_batch.py 2>&1 | tail -3
  ```
  EXPECT: all-pass.

## Task 3: Route handler + registration + `tests/unit/test_optimizer_routes.py` additions

**Files:**
- Modify: `src/father/routes/optimizer.py` (add `optimizer_evaluate_batch_handler`)
- Modify: `src/father/routes/__init__.py` (register `POST /optimizer/evaluate/batch`)
- Modify: `tests/unit/test_optimizer_routes.py` (add batch route tests)

**Interfaces:**
- Consumes: `evaluate_variant_batch` (patched in tests via `patch("src.father.routes.optimizer.evaluate_variant_batch", new_callable=AsyncMock)`).
- Produces: handler `optimizer_evaluate_batch_handler(request)`.

- [ ] **Step 1 (RED): route tests**
  - `test_batch_evaluate_endpoint_200`: valid `items` + `max_concurrent_golden_sets` → handler returns 200 with `results`/`errors`/`aggregate`/`execution_meta`; `evaluate_variant_batch` called with parsed items + max_concurrent.
  - `test_batch_evaluate_endpoint_missing_items_400`: no `items` key → 400.
  - `test_batch_evaluate_endpoint_empty_items_400`: `items: []` → 400.
  - `test_batch_evaluate_endpoint_too_many_items_400`: 51 items → 400.
  - `test_batch_evaluate_endpoint_missing_variant_id_400`: item without `variant_id` → 400.
  - `test_batch_evaluate_endpoint_invalid_max_concurrent_400`: `max_concurrent_golden_sets: 0` or `11` → 400 (json dtype guard in handler validation: int 1–10).
  - `test_batch_evaluate_endpoint_service_error_500`: `evaluate_variant_batch` raises → 500 with `error` message.

- [ ] **Step 2 (GREEN): implement + register**
  - Handler mirrors `optimizer_evaluate_handler` (validate `items` list non-empty, `len ≤ 50` → else 400; each item int `variant_id` + str `golden_set_name`; `max_concurrent_golden_sets` optional int in 1–10 → else 400; default 3). Call `evaluate_variant_batch(items, max_concurrent_golden_sets, request.app["db_cfg"])`. Return `web.json_response(payload)`.
  - Register in `setup_routes`: `app.router.add_post("/optimizer/evaluate/batch", optimizer.optimizer_evaluate_batch_handler)`.

- [ ] **Step 3: Ruff + test**
  ```bash
  .venv/bin/python -m ruff check src/father/routes/optimizer.py src/father/routes/__init__.py tests/unit/test_optimizer_routes.py
  .venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_routes.py tests/unit/test_eval_batch.py
  ```

## Task 4: v1-19 verification + commit

- [ ] **Step 1:** Full unit sweep:
  ```bash
  .venv/bin/python -m pytest -q --no-cov tests/unit/ 2>&1 | tail -3
  ```
- [ ] **Step 2:** Gate check: run `GATES.md` target commands for files owned by v1-17 scope that we touched (golden_set_metadata model test) — confirm green.
- [ ] **Step 3:** Commit (no-verify): `feat(v1-19): batch evaluation API — evaluate_variant_batch + POST /optimizer/evaluate/batch`

---

# PHASE C — v1-20 Human Override (Force Approve + Rollback) + v1-13 audit

## Task 5: `force_approve_proposal` + `force_approve_rollback` in optimizer_ops.py + tests

**Files:**
- Modify: `src/father/selfimprove/optimizer_ops.py`
- Modify: `tests/unit/test_optimizer_ops.py`

**Interfaces:**
- Consumes: `approve_proposal` pattern (proposal load, `parent_version_id` lookup, `variant.weight` set, `ExperimentEvent` write, `session` from `database.get_sessionmaker(db_cfg)`), `ExperimentEvent` model.
- Produces:
  ```python
  async def force_approve_proposal(db_cfg, proposal_id, *, reviewed_by, reason,
                                    custom_quality_score=None, custom_latency_ms=None) -> dict
  async def force_approve_rollback(db_cfg, variant_id, *, reviewed_by, reason) -> dict
  ```
  Returns: force_approve → `{"ok": True, "proposal_id", "variant_id", "status", "override": {"bypassed_gate": True, "custom_quality_score", "custom_latency_ms"}}`; variant_id `None` if proposal has no variant (nalaz A1); rollback → `{"ok": True, "variant_id", "weight": 0.0}`.

- [ ] **Step 1 (RED): ops tests** (`tests/unit/test_optimizer_ops.py`)
  - `test_force_approve_pending_proposal_success`: pending proposal + existing variant → status `approved`, `reviewed_by`/`reviewed_at` set, `variant.weight == 1.0`, `ExperimentEvent` added with `event_type == "force_approve"` + payload incl. `reason`, `custom_quality_score`, `bypassed_gate True`, `experiment_id` from `variant.experiment_id` (MockSession pattern from current file; SQLAlchemy col-to-name mapping consistent with existing tests).
  - `test_force_approve_custom_score_latency_optional`: custom score/latency in payload; and default `None` when omitted.
  - `test_force_approve_proposal_not_found`: no proposal → `ProposalNotFound`-style error → handler 404 (raise `ValueError`/HTTPNotFound semantics per existing `approve_proposal` error convention).
  - `test_force_approve_non_pending_409`: already `approved`/`rejected` proposal → error → handler 409.
  - `test_force_approve_no_variant_still_approved`: proposal without `parent_version_id` match → status approved, `variant_id=None`, NO `ExperimentEvent` written (nalaz A1 — default: no 409).
  - `test_force_approve_rollback_deactivates`: existing variant → `weight == 0.0`, `ExperimentEvent` added with `event_type == "force_approve_rollback"`.
  - `test_force_approve_rollback_variant_not_found`: no variant → error → handler 404.
  - `test_get_rollback_history_includes_force_approve_rollback` (AMANDMAN A2): with `force_approve_rollback` events in store, `get_rollback_history` returns them (source 2 filtered by `IN ("auto_rollback", "force_approve_rollback")`).
  - Existing `test_get_rollback_history*` tests for `auto_rollback` still pass.

- [ ] **Step 2 (GREEN): implement in optimizer_ops.py**
  - Add `force_approve_proposal`: query proposal; 404 if missing; 409 if not pending; set status/reviewed_by/reviewed_at; resolve `ExperimentVariant` via `parent_version_id`; if found → `weight=1.0`, add `ExperimentEvent(event_type="force_approve", experiment_id=variant.experiment_id, variant_id=variant.id, payload={...})`; if not found → skip event (no 409); commit; return dict (variant_id=None when no variant).
  - Add `force_approve_rollback`: query variant; 404 if missing; `weight=0.0`; add `ExperimentEvent(event_type="force_approve_rollback", ...)`; commit; return dict.
  - **AMANDMAN A2:** change `get_rollback_history` source-2 filter (optimizer_ops.py:~548) from `event_type == "auto_rollback"` to `event_type.in_(("auto_rollback", "force_approve_rollback"))`. Additive + compatible (existing tests must remain green).

- [ ] **Step 3: Ruff + ops tests**
  ```bash
  .venv/bin/python -m ruff check src/father/selfimprove/optimizer_ops.py tests/unit/test_optimizer_ops.py
  .venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_ops.py
  ```

## Task 6: Route handlers + registration + `tests/unit/test_optimizer_routes.py`

**Files:**
- Modify: `src/father/routes/optimizer.py`
- Modify: `src/father/routes/__init__.py`
- Modify: `tests/unit/test_optimizer_routes.py`

- [ ] **Step 1 (RED): route tests**
  - `test_force_approve_endpoint_200`: valid body (`reviewed_by`, `reason`, custom score/latency) → 200; `force_approve_proposal` called with parsed args; response JSON as designed.
  - `test_force_approve_endpoint_missing_reviewed_by_400`: no `reviewed_by` → 400.
  - `test_force_approve_endpoint_missing_reason_400`: no `reason` → 400.
  - `test_force_approve_endpoint_404`: service raises not-found → 404 (per service error convention).
  - `test_force_approve_endpoint_409`: non-pending → 409.
  - `test_force_approve_rollback_endpoint_200`: valid → 200; `weight: 0.0` in response.
  - `test_force_approve_rollback_endpoint_404`: variant missing → 404.
  - `test_force_approve_rollback_endpoint_missing_reviewed_by_400`.

- [ ] **Step 2 (GREEN): implement + register**
  - `optimizer_force_approve_handler(request)`: read `request.match_info["id"]` (int), validate body → 400 if bad; service exceptions → 404/409; else 200.
  - `optimizer_force_approve_rollback_handler(request)`: `request.match_info["variant_id"]`, validate body, 404 on missing variant, else 200.
  - Register: `app.router.add_post("/optimizer/proposals/{id}/force-approve", optimizer.optimizer_force_approve_handler)`; `app.router.add_post("/optimizer/force-approve/rollback/{variant_id}", optimizer.optimizer_force_approve_rollback_handler)`.

## Task 7: v1-20 verification + commit

- [ ] **Step 1:** Ruff + tests
  ```bash
  .venv/bin/python -m ruff check src/father/routes/optimizer.py src/father/routes/__init__.py tests/unit/test_optimizer_routes.py tests/unit/test_optimizer_ops.py
  .venv/bin/python -m pytest -q --no-cov tests/unit/test_optimizer_routes.py tests/unit/test_optimizer_ops.py tests/unit/test_eval_gate.py tests/unit/test_eval_batch.py tests/unit/test_si6_si7_integration.py tests/unit/test_crossbot_quality.py
  ```
- [ ] **Step 2:** Full unit sweep — EXPECT no new failures vs baseline.
- [ ] **Step 3:** Commit (no-verify): `feat(v1-20,v1-13): human override force-approve + rollback + audit via ExperimentEvent`

---

# PHASE D — Final wrap-up

## Task 8: Ledger + backlog + summary

- [ ] **Step 1:** Update `.superpowers/sdd/observability-progress.md` with v1-17 regression fix entry (or v1-17 AMEND) + v1-19 + v1-20 entries (dates 2026-09-25, commit hashes).
- [ ] **Step 2:** Update `docs/superpowers/backlog.md`: v1-19 ✅, v1-20 ✅, v1-13 ✅ (obuhvato u v1-20); v1-17 regression note resolved.
- [ ] **Step 3:** Update `GATES.md` if file ownership changed; ensure any gate CHECK commands for touched files are green.
- [ ] **Step 4:** Final `git status`/`git log --oneline -6`; present summary to user (promene zabeležene).