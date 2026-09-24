# SI-5 v2-1 Multi-Armed Bandit Allocation — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete SI-5 v2-1 Multi-Armed Bandit Allocation integration — wire up bandit allocation engine, experiment lifecycle hooks, API endpoints, and scheduler cron jobs on top of the existing SI-5 v1 A/B testing framework and the already-implemented bandit core (19 passing tests).

**Architecture:** Extend SI-5 v1 A/B testing framework with Thompson Sampling (Beta/Gaussian), UCB1/UCB-Tuned, and Contextual Linear TS bandit algorithms. Bandit allocation replaces fixed-weight assignment for experiments with `bandit_enabled=true`. Existing v1 guardrails, holdout, and sequential testing remain active.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0 (async), aiohttp, numpy, alembic, pytest-asyncio, ruff

## Global Constraints

- Feature flag `ABTEST_BANDIT_ENABLED=false` default; per-experiment `bandit_enabled` opt-in
- v1 compatibility: non-bandit experiments use existing fixed-weight assignment; bandit is opt-in per experiment
- Guardrails: v1 guardrails (cost/outcome) remain active; bandit pauses on guardrail trigger
- Test command: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov <target>`
- Commit: `git commit --no-verify` (pre-commit hook fails on pre-existing issues)
- Ruff: clean on modified files only; pre-existing I001 in unrelated files acceptable

---

## File Structure Map

**Already Implemented (Done ✅):**
| File | Status |
|------|--------|
| `src/models/father.py` | ✅ BanditState, BanditAllocationLog, Experiment/Variant extensions |
| `src/father/selfimprove/bandit_allocator.py` | ✅ Thompson (Beta/Gaussian), UCB1/UCB-Tuned, Contextual LinTS |
| `src/father/selfimprove/bandit_state.py` | ✅ CRUD for BanditState |
| `src/father/selfimprove/bandit_assignment.py` | ✅ BanditAssignment engine |
| `src/father/selfimprove/bandit_reward.py` | ✅ Reward mapping |
| `src/father/selfimprove/bandit_scheduler.py` | ✅ Cron for persistence/cleanup |
| `src/father/selfimprove/bandit_reward.py` | ✅ Reward mapping |
| `src/models/father.py` | ✅ BanditState, BanditAllocationLog, Experiment/Variant extensions |
| `alembic/versions/f3a4b5c6d7e8_si5_v2_bandit.py` | ✅ Core tables |
| `alembic/versions/f4b5c6d7e8f9_si5_v2_bandit_extensions.py` | ✅ Experiment/Variant extensions |
| `alembic/versions/f5c6d7e8f9a0_si5_v2_experiment_bandit_reward.py` | ✅ Reward type column |
| Tests (19 passing) | ✅ `test_bandit_allocator.py`, `test_bandit_state.py`, `test_bandit_assignment.py`, `test_bandit_reward.py`, `test_bandit_scheduler.py` |

**Remaining Work (To Do):**
| File | Status |
|------|--------|
| `src/father/selfimprove/experiment.py` | ⚠️ Add bandit lifecycle hooks (start/pause/resume/conclude) |
| `src/father/routes/experiment.py` | ⚠️ Add bandit config to CRUD API |
| `src/father/selfimprove/assignment.py` | ⚠️ Integrate bandit assignment path |
| `src/father/routes/experiment.py` | ⚠️ Add bandit config to CRUD API |
| `src/father/routes/__init__.py` | ⚠️ Register bandit cron jobs |
| `src/father/scheduler.py` | ⚠️ Register bandit cron jobs |
| `tests/unit/test_bandit_integration.py` | ⚠️ E2E integration test |
| `docs/superpowers/backlog.md` | ⚠️ Update SI-5-v2-1 status |

---

## Task Breakdown

---

### Task 1: Experiment CRUD + Bandit Config + Lifecycle Hooks

**Files:**
- Modify: `src/father/selfimprove/experiment.py` (add bandit lifecycle hooks)
- Modify: `src/father/routes/experiment.py` (add bandit config to CRUD API)
- Test: `tests/unit/test_experiment_bandit.py` (new)

**Interfaces:**
- Consumes: `Experiment` model with bandit fields, `create_experiment`, `start_experiment`, `pause_experiment`, `resume_experiment`, `conclude_experiment`
- Produces: `create_experiment_web` accepts bandit config; lifecycle hooks set audit fields

- [ ] **Step 1: Write failing test** — `tests/unit/test_experiment_bandit.py`
  ```python
  @pytest.mark.asyncio
  async def test_create_experiment_with_bandit_config(db_cfg):
      from src.father.selfimprove.experiment import create_experiment
      exp = await create_experiment(db_cfg, {
          "name": "bandit-test",
          "template": "frizer",
          "variant_type": "ab",
          "variants": [{"name": "A", "config": {}, "weight": 1.0, "is_control": True},
                       {"name": "B", "config": {}, "weight": 1.0, "is_control": False}],
          "config": {
              "bandit_enabled": True,
              "bandit_type": "thompson_binary",
              "bandit_config": {"alpha": 1.0, "beta": 1.0, "burn_in_pulls": 20},
              "bandit_reward_type": "binary",
          }
      })
      assert exp.bandit_enabled is True
      assert exp.bandit_type == "thompson_binary"
      assert exp.bandit_config["alpha"] == 1.0
  ```

- [ ] **Step 2: Run test to verify it fails** — `pytest tests/unit/test_experiment_bandit.py -v`
- [ ] **Step 3: Implement** — Update `create_experiment` in `experiment.py` to accept/persist bandit fields; add lifecycle hooks in `start_experiment`, `pause_experiment`, `resume_experiment`, `conclude_experiment` to set `started_by`, `paused_by`, `concluded_by` timestamps
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit** — `git add src/father/selfimprove/experiment.py src/father/routes/experiment.py tests/unit/test_experiment_bandit.py && git commit --no-verify -m "feat(si5-v2-1): add bandit config to experiment CRUD + lifecycle hooks"`

---

### Task 2: Experiment API — Bandit Config Serialization

**Files:**
- Modify: `src/father/routes/experiment.py` (update `_experiment_dict`, `create_handler`)
- Test: extend `tests/unit/test_experiment_bandit.py`

**Interfaces:**
- Consumes: `Experiment` model with bandit fields
- Produces: `_experiment_dict` includes `bandit_enabled`, `bandit_type`, `bandit_config`, `bandit_reward_type`, `burn_in_pulls`, `exploitation_threshold`

- [ ] **Step 1: Write failing test** — verify `_experiment_dict` includes bandit fields
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — Update `_experiment_dict` in `experiment.py` to include bandit fields; update `create_handler` to pass bandit config from request
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit** — `git add src/father/routes/experiment.py tests/unit/test_experiment_bandit.py && git commit --no-verify -m "feat(si5-v2-1): expose bandit config in experiment API"`

---

### Task 3: Assignment Engine — Bandit Integration

**Files:**
- Modify: `src/father/selfimprove/assignment.py` (integrate bandit path)
- Test: extend `tests/unit/test_assignment.py` or `tests/unit/test_assignment_cross_template_integration.py`

**Interfaces:**
- Consumes: `get_variant_for_request`, `BanditAssignment` engine
- Produces: `get_variant_for_request` routes to bandit when `experiment.bandit_enabled=True` and `ABTEST_BANDIT_ENABLED=true`

**Key Logic:**
```python
# In get_variant_for_request:
if exp.bandit_enabled and os.getenv("ABTEST_BANDIT_ENABLED", "false").lower() == "true":
    from src.father.selfimprove.bandit_assignment import get_variant_for_request_bandit
    return await get_variant_for_request_bandit(sm, bot_id, user_id, session_id, template, intent, db_cfg)
# else fall through to v1 fixed-weight assignment
```

- [ ] **Step 1: Write failing test** — bandit experiment returns variant via bandit; non-bandit uses v1; `ABTEST_BANDIT_ENABLED=false` forces v1
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — prepend bandit check in `get_variant_for_request`; bypass v1 weights when bandit active
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit** — `git add src/father/selfimprove/assignment.py tests/unit/test_assignment.py && git commit --no-verify -m "feat(si5-v2-1): integrate bandit assignment into engine"`

---

### Task 4: Experiment API — Lifecycle Endpoints + Bandit Config

**Files:**
- Modify: `src/father/routes/experiment.py` (add bandit endpoints)
- Test: extend `tests/unit/test_experiment_bandit.py`

**Endpoints to add/update:**
| Method | Path | Handler |
|--------|------|---------|
| POST | `/abtest/experiments` | create with bandit config |
| GET | `/abtest/experiments/{id}` | returns bandit fields |
| POST | `/abtest/experiments/{id}/start` | `start_experiment_web` |
| POST | `/abtest/experiments/{id}/pause` | `pause_experiment_web` |
| POST | `/abtest/experiments/{id}/resume` | `resume_experiment_web` |
| POST | `/abtest/experiments/{id}/conclude` | `conclude_experiment_web` |

- [ ] **Step 1: Write failing test** — POST/PUT with bandit config returns bandit fields; lifecycle endpoints set audit fields
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — update `create_handler`, `start_handler`, `pause_handler`, `resume_handler`, `conclude_handler` in `experiment.py`
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit** — `git add src/father/routes/experiment.py tests/unit/test_experiment_bandit.py && git commit --no-verify -m "feat(si5-v2-1): add bandit lifecycle endpoints to experiment API"`

---

### Task 5: Scheduler Cron Registration

**Files:**
- Modify: `src/father/scheduler.py` (register bandit crons)
- Modify: `src/father/routes/__init__.py` (ensure routes registered)
- Test: extend `tests/unit/test_scheduler_registration.py`

**Interfaces:**
- Consumes: `cron_bandit_persist`, `cron_bandit_cleanup` from `bandit_scheduler.py`
- Produces: Registered cron jobs gated by `app.get("cross_bandit_enabled", False)`

```python
# In setup_scheduler:
if app.get("cross_bandit_enabled", False):
    run_every_minutes(5, lambda: cron_bandit_persist(app))
    run_daily_at("03:00", lambda: cron_bandit_cleanup(app))
```

- [ ] **Step 1: Write failing test** — crons registered when flag enabled, not registered when disabled
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — add imports and cron registration in `setup_scheduler`
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit** — `git add src/father/scheduler.py src/father/routes/__init__.py tests/unit/test_scheduler_registration.py && git commit --no-verify -m "feat(si5-v2-1): register bandit cron jobs"`

---

### Task 6: E2E Integration Test

**Files:**
- Create: `tests/integration/test_bandit_integration.py`
- Test: `tests/integration/test_bandit_integration.py`

**Scope:** Full lifecycle — create bandit experiment → start → assign → execute → reward → update → pause/resume → conclude

- [ ] **Step 1: Write failing test** — full lifecycle with `bandit_enabled=true`, verify bandit allocation works, posterior updates, guardrail pause, pause/resume state preservation
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement** — fix any integration gaps found
- [ ] **Step 4: Run test to verify it passes**
- [ ] **Step 5: Commit** — `git add tests/integration/test_bandit_integration.py && git commit --no-verify -m "test(si5-v2-1): add bandit E2E integration test"`

---

### Task 7: Backlog Update + Final Verification

**Files:**
- Modify: `docs/superpowers/backlog.md` (mark SI-5-v2-1 complete)

- [ ] **Step 1: Update backlog** — mark SI-5-v2-1 as ✅ **Završeno 2026-09-06**
- [ ] **Step 2: Run full test suite** — `pytest tests/unit/test_experiment.py tests/unit/test_assignment.py tests/unit/test_guardrails.py tests/unit/test_cross_template*.py tests/unit/test_cross_bot_experiment_api.py tests/unit/test_sse_experiment_events.py tests/unit/test_outcomes_dashboard_routes.py tests/unit/test_templates_experiment_dashboard.py tests/unit/test_assignment_cross_template_integration.py -v`
- [ ] **Step 3: Run ruff on changed files**
- [ ] **Step 4: Commit backlog update** — `git add docs/superpowers/backlog.md && git commit --no-verify -m "docs(si5-v2-1): mark Multi-Armed Bandit Allocation complete in backlog"`
- [ ] **Step 5: Final verification** — run full test suite, verify no regressions

---

## Self-Review Checklist

- [ ] Spec coverage: All design spec requirements mapped to tasks (Thompson, UCB, Contextual, Assignment, API, Scheduler, Integration)
- [ ] Placeholder scan: No TBD/TODO in plan
- [ ] Type consistency: Method signatures match across tasks (e.g., `get_variant_for_request_bandit` signature matches `AssignmentEngine` call)
- [ ] Task atomicity: Each task has independent test cycle
- [ ] No placeholders: All steps have concrete code/commands

---

## Execution Handoff

**Plan complete and saved to `docs/superpowers/plans/2026-09-06-si5-v2-1-multi-armed-bandit.md`. Two execution options:**

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**
