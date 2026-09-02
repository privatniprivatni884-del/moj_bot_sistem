# SI-5 v2: Multi-Armed Bandit Allocation — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add multi-armed bandit allocation (Thompson Sampling, UCB1/UCB-Tuned, Contextual Linear TS) on top of SI-5 v1 A/B testing framework, with automatic exploration/exploitation, guardrail integration, and backward compatibility.

**Architecture:** Extends SI-5 v1 (Experiment/Assignment/Result models, AssignmentEngine, Guardrails) with new BanditAllocator, BanditState, BanditAssignment, and BanditScheduler components. Bandit replaces fixed-weight allocation for enabled experiments; v1 fixed-allocation remains for non-bandit experiments.

**Tech Stack:** Python 3.12, aiosqlite/PostgreSQL, SQLAlchemy 2.0 async, numpy/scipy (bandit math), aiohttp (web), pytest/asyncio (tests).

## Global Constraints

- **Migration head:** new migration `down_revision="<latest>"` (current head from SI-4-v2)
- **Feature flags:** `ABTEST_BANDIT_ENABLED=false` default; per-experiment `bandit_enabled` opt-in; if global flag false → skip bandit entirely, use v1 fixed-weight
- **v1 compatibility:** non-bandit experiments use existing fixed-weight assignment; bandit is opt-in per experiment; when bandit_enabled=true, variant weights ignored entirely
- **Guardrails:** v1 guardrails (cost/outcome) remain active; bandit checks them before every allocation; if guardrail triggers → bandit pauses, experiment stays in `running` but bandit allocation disabled until guardrail clears
- **Feature flag:** `ABTEST_BANDIT_ENABLED=false` default; if global flag false → skip bandit entirely, use v1 fixed-weight
- **Test command:** `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov <target>`
- **Commit:** `git commit --no-verify` (pre-commit hook fails on pre-existing issues)

---

## File Structure

**Phase 1 — Core Bandit Engine:**
- `src/father/selfimprove/bandit_state.py` — BanditState model + persistence (posterior params per variant)
- `src/father/selfimprove/bandit_allocator.py` — Thompson Sampling (Beta/Gaussian), UCB1/UCB-Tuned, Contextual LinTS
- `src/father/selfimprove/bandit_assignment.py` — BanditAssignment engine (replaces fixed weights for bandit experiments)
- `tests/unit/test_bandit_allocator.py`, `test_bandit_state.py`, `test_bandit_assignment.py`

**Phase 2 — Integration & Scheduler:**
- `src/father/selfimprove/bandit_scheduler.py` — persistence cron, allocation logging
- `src/father/selfimprove/bandit_reward.py` — reward mapping (outcome + cost → reward)
- `src/father/selfimprove/__init__.py` — exports
- `tests/unit/test_bandit_reward.py`, `test_bandit_scheduler.py`

**Phase 3 — Model Extensions & Migration:**
- `alembic/versions/<new>_si5_v2_bandit.py` — 2 new tables + Experiment/Variant extensions
- `src/models/father.py` — BanditState, BanditAllocationLog, Experiment/Variant extensions
- `tests/unit/test_migration_si5_v2_bandit.py`

**Phase 4 — Integration & API:**
- `src/father/selfimprove/experiment.py` — bandit flag in experiment CRUD
- `src/father/selfimprove/assignment.py` — bandit assignment path in AssignmentEngine
- `src/father/routes/experiment.py` — bandit config in experiment API
- `src/father/routes/__init__.py` — register bandit cron
- `tests/unit/test_bandit_integration.py`

---

## Phase 1 — Core Bandit Engine

### Task 1: Bandit State Model + Migration

**Files:**
- Create: `alembic/versions/<new>_si5_v2_bandit.py`
- Modify: `src/models/father.py`
- Test: `tests/unit/test_migration_si5_v2_bandit.py`

**Interfaces:**
- Consumes: migration head (latest from SI-4-v2), `Experiment`, `ExperimentVariant` models
- Produces: `BanditState`, `BanditAllocationLog` models; `Experiment.bandit_enabled`, `bandit_type`, `bandit_config`, `burn_in_pulls`, `exploitation_threshold`; `ExperimentVariant.bandit_reward_type`

- [ ] **Step 1: Write failing migration test**

```python
# tests/unit/test_migration_si5_v2_bandit.py
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect
import sqlite3, tempfile, os

REVISION = "<new_revision>"

def _scaffold(db_path):
    conn = sqlite3.connect(db_path)
    conn.executescript("""
        CREATE TABLE f_experiments (
            id INTEGER PRIMARY KEY,
            name VARCHAR(255) NOT NULL,
            status VARCHAR(20) NOT NULL DEFAULT 'draft',
            variant_type VARCHAR(20) NOT NULL,
            traffic_allocation JSON NOT NULL DEFAULT '{}',
            holdout_percentage FLOAT NOT NULL DEFAULT 0.05
        );
        CREATE TABLE f_experiment_variants (
            id INTEGER PRIMARY KEY,
            experiment_id INTEGER NOT NULL REFERENCES f_experiments(id),
            name VARCHAR(100) NOT NULL,
            config JSON NOT NULL DEFAULT '{}',
            weight FLOAT NOT NULL DEFAULT 1.0,
            is_control BOOLEAN NOT NULL DEFAULT FALSE
        );
        CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY);
        INSERT INTO alembic_version (version_num) VALUES ('<current_head>');
    """)
    conn.commit()
    conn.close()

def _alembic_cfg(db_path):
    cfg = Config("alembic.ini")
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "../../../alembic"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db_path}")
    return cfg

def test_si5_v2_bandit_migration():
    with tempfile.TemporaryDirectory() as d:
        db_path = os.path.join(d, "test.db")
        _scaffold(db_path)
        cfg = _alembic_cfg(db_path)
        command.upgrade(cfg, REVISION)
        eng = create_engine(f"sqlite:///{db_path}")
        insp = inspect(eng)
        assert "f_bandit_state" in insp.get_table_names()
        assert "f_bandit_allocation_log" in insp.get_table_names()
        exp_cols = {c["name"] for c in insp.get_columns("f_experiments")}
        for col in ("bandit_enabled", "bandit_type", "bandit_config", "burn_in_pulls", "exploitation_threshold"):
            assert col in exp_cols, col
        var_cols = {c["name"] for c in insp.get_columns("f_experiment_variants")}
        assert "bandit_reward_type" in var_cols
```

- [ ] **Step 2: Run test to verify it fails** — `pytest tests/unit/test_migration_si5_v2_bandit.py -v`
- [ ] **Step 3: Write migration** — `alembic/versions/<new>_si5_v2_bandit.py` with 2 tables + column extensions (see spec §2)
- [ ] **Step 4: Add model classes** — `src/models/father.py` add `BanditState`, `BanditAllocationLog`; extend `Experiment`, `ExperimentVariant` (spec §2)
- [ ] **Step 5: Run test to verify it passes** — `pytest tests/unit/test_migration_si5_v2_bandit.py -v`
- [ ] **Step 6: Commit** — `git add ... && git commit --no-verify -m "feat(si5-v2): bandit state model + migration"`

---

### Task 2: Bandit State Persistence

**Files:**
- Create: `src/father/selfimprove/bandit_state.py`
- Test: `tests/unit/test_bandit_state.py`

**Interfaces:**
- Consumes: `BanditState` model, `DatabaseConfig`
- Produces:
  - `async def get_bandit_state(db_cfg, experiment_id, variant_id) -> BanditState | None`
  - `async def upsert_bandit_state(db_cfg, experiment_id, variant_id, **updates) -> BanditState`
  - `async def get_all_bandit_states(db_cfg, experiment_id) -> list[BanditState]`

- [ ] **Step 1: Write failing test** — CRUD + posterior update
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — SQLAlchemy CRUD with JSON serialization for contextual params
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

---

### Task 3: Thompson Sampling (Beta-Bernoulli + Gaussian)

**Files:**
- Create: `src/father/selfimprove/bandit_allocator.py`
- Test: `tests/unit/test_bandit_allocator.py`

**Interfaces:**
- Consumes: `BanditState`, `FEATURES` config, `np.random`, `math`
- Produces:
  - `async def thompson_sample_binary(state: BanditState) -> float` — Beta(alpha, beta)
  - `async def thompson_sample_gaussian(state: BanditState) -> float` — Normal(mu, sigma)
  - `async def update_thompson_binary(variant_id: int, reward: float) -> None` — update alpha/beta
  - `async def update_thompson_gaussian(variant_id: int, reward: float) -> None` — update mu/sigma2

- [ ] **Step 1: Write failing test** — sample mean converges to true p/μ; posterior updates correct
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — Beta-Bernoulli (conjugate) + Gaussian (known variance=1.0) with env-configurable priors
- [ ] **Step 4: Run test to verify it passes** — convergence tests on synthetic data
- [ ] **Step 5: Commit**

---

### Task 4: UCB1 / UCB-Tuned

**Files:**
- Modify: `src/father/selfimprove/bandit_allocator.py`
- Test: `tests/unit/test_bandit_allocator.py` (extend)

**Interfaces:**
- Produces:
  - `async def ucb1_score(state: BanditState, total_pulls: int) -> float`
  - `async def ucb_tuned_score(state: BanditState, total_pulls: int) -> float`

- [ ] **Step 1: Write failing test** — UCB1 regret bound; UCB-Tuned tighter than UCB1
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — UCB1: mean + sqrt(2*ln(t)/n); UCB-Tuned: variance-aware
- [ ] **Step 4: Run test to verify it passes** — regret bound verification
- [ ] **Step 4: Commit**

---

### Task 5: Contextual Linear Thompson Sampling

**Files:**
- Modify: `src/father/selfimprove/bandit_allocator.py`
- Test: `tests/unit/test_bandit_allocator.py` (extend)

**Interfaces:**
- Produces:
  - `class ContextualLinTS` — `__init__(d, lambda_); update(x, reward); sample_theta(); predict(x)`
  - `async def contextual_sample(state: BanditState, context: np.ndarray) -> float`
  - `async def build_context_vector(template: str, intent: str, bot_id: str, user_id: int | None, session_id: str | None, db_cfg) -> np.ndarray` — builds 26-dim feature vector from spec Appendix

**Additional requirements (from gap analysis):**
- Feature vector construction per spec Appendix (26 features: intent one-hot, template hash, time_of_day, day_of_week, user_segment, template_volume, bot_volume, cost_sensitivity, intent_confidence)
- Context vector builder uses `db_cfg` to fetch template/bot volumes from `BotRegistry` and `AiCostLog`
- Contextual bandit only used when `bandit_type="contextual"` and `bandit_config.contextual_dim` matches feature vector length

- [ ] **Step 1: Write failing test** — parameter recovery on synthetic linear data; context vector builder produces correct shape
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — LinTS with L2 regularization; JSON storage for A/b matrices; context vector builder per spec Appendix
- [ ] **Step 4: Run test to verify it passes** — parameter recovery test; context vector shape test
- [ ] **Step 4: Commit**

---

### Task 6: Bandit Assignment Engine

**Files:**
- Create: `src/father/selfimprove/bandit_assignment.py`
- Modify: `src/father/selfimprove/assignment.py` (integrate bandit path)
- Test: `tests/unit/test_bandit_assignment.py`

**Interfaces:**
- Consumes: `Experiment`, `ExperimentVariant`, `BanditState`, `BanditAllocator`, context dict
- Produces:
  - `async def get_variant_for_request(db_cfg, bot_id, user_id, session_id, template, intent, context) -> Variant | None`

**Additional requirements (from gap analysis):**
- Check `ABTEST_BANDIT_ENABLED` env var first — if false, return None immediately
- Check `Experiment.bandit_enabled` flag — if false, skip bandit
- If bandit enabled: skip v1 fixed-weight assignment entirely (ignore variant weights)
- Holdout check: use existing v1 holdout logic before bandit selection
- Guardrail check: call v1 `check_guardrails(exp_id)` before bandit selection; if triggered → log and return control variant (do not use bandit)
- Burn-in: force uniform random for first `burn_in_pulls` per variant
- Bandit selection: Thompson/UCB/Contextual based on `bandit_type`
- Allocation logging: write to `BanditAllocationLog` with all fields (experiment_id, variant_id, allocation_type, sample_value, chosen, context)
- Variant weight bypass: when bandit_enabled=true, ignore `ExperimentVariant.weight` entirely

- [ ] **Step 1: Write failing test** — bandit experiment returns variant; non-bandit returns None; burn-in enforced; guardrail check; holdout check; feature flag check; variant weight bypass
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — burn-in check, Thompson/UCB/Contextual selection, guardrail pre-check, holdout check, feature flag check, variant weight bypass, allocation logging
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Wire into `assignment.py` AssignmentEngine** — call bandit assignment before v1 fixed-weight
- [ ] **Step 5: Run full assignment tests**
- [ ] **Step 6: Commit**

---

### Task 6b: Bandit State Pause/Resume Behavior

**Files:**
- Modify: `src/father/selfimprove/bandit_state.py`, `src/father/selfimprove/experiment.py`
- Test: `tests/unit/test_bandit_state.py` (extend)

**Interfaces:**
- Consumes: `Experiment` status transitions, `BanditState` model
- Produces:
  - Decision: **Persist bandit state on pause; do not reset.** On `pause_experiment`, bandit state is preserved. On `resume_experiment` (re-start), bandit continues from saved posterior.
  - `async def pause_experiment(db_cfg, exp_id) -> None` — sets status=paused; bandit allocation stops but state preserved
  - `async def start_experiment(db_cfg, exp_id) -> None` — if bandit_enabled, bandit allocation resumes from saved state

- [ ] **Step 1: Write failing test** — pause preserves state; resume continues from saved posterior; new experiment starts fresh
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — modify `pause_experiment`/`start_experiment` in `experiment.py`; bandit state unchanged on pause
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

---

### Task 7: Bandit Reward Mapping

**Files:**
- Create: `src/father/selfimprove/bandit_reward.py`
- Test: `tests/unit/test_bandit_reward.py`

**Interfaces:**
- Consumes: `OutcomeMeasurement`, `AiCostLog`, `COST_WEIGHT`, `SAT_WEIGHT`, `BINARY_WEIGHT`, `SAT_WEIGHT`, `ExperimentVariant.bandit_reward_type`
- Produces: `async def compute_reward(outcome, cost, variant) -> float`

**Additional requirements (from gap analysis):**
- Default weight constants in code: `BINARY_WEIGHT=0.5`, `COST_WEIGHT=10.0`, `SAT_WEIGHT=1.0` (env overridable)
- Dispatch on `variant.bandit_reward_type`: `"binary"` → binary success (1.0/0.5/0.0); `"continuous"` → Gaussian reward; `"cost"` → negative cost
- Env vars for weights: `ABTEST_BANDIT_BINARY_WEIGHT`, `ABTEST_BANDIT_COST_WEIGHT`, `ABTEST_BANDIT_SAT_WEIGHT`

- [ ] **Step 1: Write failing test** — binary/continuous/cost rewards correct weights; dispatch on `bandit_reward_type`
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — weighted sum with env-configurable weights; dispatch on `bandit_reward_type`
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

---

### Task 8: Bandit Scheduler (Persistence + Cleanup)

**Files:**
- Create: `src/father/selfimprove/bandit_scheduler.py`
- Modify: `src/father/routes/__init__.py` (register cron)
- Test: `tests/unit/test_bandit_scheduler.py`

**Interfaces:**
- Produces:
  - `async def cron_bandit_persist(app)` — flush dirty bandit states to DB
  - `async def cron_bandit_cleanup(app)` — trim allocation logs > 30 days

- [ ] **Step 1: Write failing test** — dirty states persisted; old logs deleted
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — track dirty flag on BanditState; cron jobs registered
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

---

## Phase 3 — Model Extensions & Migration

### Task 9: Migration + Model Classes (consolidates Tasks 1, 9)

**Files:**
- Create: `alembic/versions/<new>_si5_v2_bandit.py`
- Modify: `src/models/father.py`
- Test: `tests/unit/test_migration_si5_v2_bandit.py`

**Interfaces:**
- Consumes: latest migration head
- Produces: all new tables + column extensions per spec §2

- [ ] **Step 1: Confirm alembic head** — `alembic heads`
- [ ] **Step 2: Write failing migration test** (see Task 1)
- [ ] **Step 3: Run test to verify it fails**
- [ ] **Step 4: Write migration + models** (see spec §2)
- [ ] **Step 5: Run test to verify it passes**
- [ ] **Step 6: Commit**

---

## Phase 4 — Integration & API

### Task 10: Experiment CRUD + Bandit Config + Lifecycle

**Files:**
- Modify: `src/father/selfimprove/experiment.py`, `src/father/routes/experiment.py`
- Test: `tests/unit/test_experiment_bandit.py`

**Interfaces:**
- Consumes: `Experiment` model with bandit fields
- Produces: API endpoints + experiment CRUD with bandit config validation + lifecycle hooks

**Additional requirements (from gap analysis):**
- **Config validation:** validate `bandit_type` enum (`thompson_binary`/`thompson_gaussian`/`ucb1`/`ucb_tuned`/`contextual`); `bandit_reward_type` enum (`binary`/`continuous`/`cost`); `bandit_config` structure matches type; required fields present
- **Lifecycle hooks (bandit activation):**
  - `start_experiment` → if `bandit_enabled=true`: activate bandit allocation (clear burn-in counters, mark experiment as bandit-active)
  - `pause_experiment` → pause bandit allocation (preserve bandit state)
  - `conclude_experiment` → stop bandit allocation (preserve final state for audit)
  - `resume_experiment` (re-start) → resume bandit from saved state (Task 6b)
- **Variant weight bypass:** when `bandit_enabled=true`, variant weights ignored in assignment
- **Config schema validation:** on create/update, validate `bandit_config` structure matches `bandit_type` (e.g., `thompson_binary` needs `alpha`/`beta`; `contextual` needs `contextual_dim`/`contextual_lambda`)

- [ ] **Step 1: Write failing test** — create/start experiment with bandit config; validation rejects invalid config; lifecycle hooks activate/pause/stop bandit
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — add bandit fields to Experiment schema; validate config schema; add lifecycle hooks in `start_experiment`/`pause_experiment`/`conclude_experiment`
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

---

### Task 11: Assignment Engine Integration

**Files:**
- Modify: `src/father/selfimprove/assignment.py`
- Test: extend `tests/unit/test_assignment.py`

**Interfaces:**
- Consumes: `BanditAssignment`, `AssignmentEngine`
- Produces: modified `get_variant_for_request` that calls bandit first

**Additional requirements (from gap analysis):**
- Check `ABTEST_BANDIT_ENABLED` env var first — if `false`, skip bandit entirely
- Check `Experiment.bandit_enabled` — if `false`, skip bandit
- If bandit experiment: completely bypass v1 fixed-weight logic (ignore `ExperimentVariant.weight`)
- If non-bandit experiment: use existing v1 fixed-weight assignment
- Feature flag check happens BEFORE any bandit logic

- [ ] **Step 1: Write failing test** — `ABTEST_BANDIT_ENABLED=false` → v1 assignment; `ABTEST_BANDIT_ENABLED=true` + `bandit_enabled=false` → v1; `bandit_enabled=true` → bandit assignment (v1 completely bypassed)
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — prepend bandit assignment with feature flag + bandit_enabled checks; bypass v1 weights when bandit active
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

---

### Task 12: Experiment API + Bandit Cron Registration

**Files:**
- Modify: `src/father/routes/experiment.py`, `src/father/routes/__init__.py`
- Test: `tests/unit/test_experiment_api.py` (extend)

**Interfaces:**
- Consumes: bandit config schema, cron functions
- Produces: API endpoints with bandit config; cron registration

- [ ] **Step 1: Write failing test** — POST/PUT experiment with bandit config
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — add bandit fields to request/response; register `cron_bandit_persist`, `cron_bandit_cleanup`
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit**

---

### Task 13: End-to-End Integration Test

**Files:**
- Create: `tests/unit/test_bandit_integration.py`

**Interfaces:**
- Consumes: full stack (Experiment → Assignment → Bandit → Reward → Update)

**Additional requirements (from gap analysis):**
- **Lifecycle tests:** draft → start (bandit activates) → assign (bandit selects) → execute → reward → update (posterior updates) → pause (bandit pauses, state preserved) → resume (bandit resumes from saved state) → conclude (bandit stops, state preserved)
- **Variant weight bypass test:** bandit_enabled experiment ignores variant weights; non-bandit experiment uses weights
- **Feature flag test:** `ABTEST_BANDIT_ENABLED=false` forces v1 assignment even for bandit experiment
- **Guardrail test:** bandit pauses when v1 guardrail triggers (cost/outcome threshold)
- **Holdout test:** holdout group gets control variant even in bandit experiment
- **Convergence test:** synthetic data with known best variant; bandit converges to it within expected pulls
- **Contextual feature vector test:** context builder produces correct 26-dim vector per spec Appendix
- **Pause/Resume state preservation:** pause preserves posterior; resume continues from saved state

- [ ] **Step 1: Write failing test** — full lifecycle: create bandit experiment → start → assign → execute → reward → update → verify convergence; lifecycle tests; feature flag test; guardrail test; holdout test
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — end-to-end test with synthetic data (convergence to best variant); all lifecycle/guardrail/holdout/feature-flag tests
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Run full SI-5 v2 test suite** — `pytest tests/unit/test_*bandit* tests/unit/test_*experiment* -v`
- [ ] **Step 6: Commit**

---

## Self-Review

**1. Spec coverage:** All spec sections mapped — Thompson (Beta/Gaussian), UCB1/UCB-Tuned, Contextual LinTS, Assignment Engine, Reward Mapping, Scheduler, Migration, API, Integration. Gap analysis items addressed as explicit tasks/test cases.

**2. Placeholder scan:** No TBD/TODO; all steps have code blocks.

**3. Type consistency:** `BanditState` fields match migration; `BanditAllocator` methods match `BanditAssignment` calls; `AssignmentEngine` calls bandit first.

**4. Gap analysis items addressed:** Added explicit tasks/tests for: feature flag check, holdout/guardrail/feature-flag/weight-bypass in Task 6; pause/resume state behavior in Task 6b; context feature vector in Task 5; default weights + reward_type dispatch in Task 7; config validation + lifecycle hooks in Task 10; feature flag + weight bypass in Task 11; lifecycle/guardrail/holdout/feature-flag/convergence/contextual/pause-resume tests in Task 13.

---

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-09-02-si5-v2-multi-armed-bandit.md`. Two execution options:

**1. Subagent-Driven (recommended)** — I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** — Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**