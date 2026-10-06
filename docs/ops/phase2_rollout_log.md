# Phase 2 Rollout Log

## Overview
Phase 2 feature flags rollout - incremental enablement with verification at each step.

## Feature Flags Status

| Flag | Config File | Default | Current | Status |
|------|-------------|---------|---------|--------|
| `phase2_experiment_indexes` | godfather.toml | false | false | Ready (awaiting alembic upgrade) |
| `phase2_pick_father_lock` | godfather.toml | false | **true** | ✅ **ENABLED** |
| `phase2_exponential_backoff` | father.toml | false | false | Next |
| `phase2_child_degradation` | father.toml | false | false | Pending |
| `phase2_clone_idempotency` | godfather.toml | false | false | Pending |
| `phase2_migration` | father.toml | false | false | Pending |

## Completed Steps

### 1. phase2_pick_father_lock ✅ ENABLED
**Commit:** `6f25705`
**Files changed:**
- `config/godfather.toml` - `phase2_pick_father_lock = true`
- `src/config/__init__.py` - `load_config()` reads `features` section
- `src/godfather/orchestrator/selection.py` - `pick_father()` checks feature flag

**Behavior when enabled:**
- Uses `FOR UPDATE SKIP LOCKED` with retry logic
- `use_for_update = fs_cfg.use_select_for_update`
- `skip_locked = fs_cfg.skip_locked`
- `retry_attempts = fs_cfg.retry_attempts`
- `retry_delay = fs_cfg.retry_delay_ms / 1000.0`

**Behavior when disabled (fallback):**
- `use_for_update = False`
- `skip_locked = False`
- `retry_attempts = 0`
- `retry_delay = 0.0`

**Tests passing:** 6/6 selection tests, 24 config/selection/contract tests

---

### 2. phase2_experiment_indexes - READY
**Migration:** `a61f2fa09481_add_f_experiments_indexes.py`
**Indexes created:**
- `ix_f_experiments_name` (unique)
- `ix_f_experiments_status`
- `ix_f_experiments_template_status` (template, status)
- `ix_f_experiments_status_created` (status, created_at)
- `ix_f_experiments_running` (partial: WHERE status = 'running') - CONCURRENTLY on PG
- FK indexes on related tables

**To enable on staging:**
```bash
sed -i 's/phase2_experiment_indexes = false/phase2_experiment_indexes = true/' config/godfather.toml
alembic upgrade head
# Verify:
psql -c "SELECT indexname FROM pg_indexes WHERE schemaname = 'father' AND indexname LIKE 'ix_f_experiments%';"
```

---

### 3. phase2_exponential_backoff - NEXT
**File:** `father.toml`
**Flag:** `phase2_exponential_backoff = false` → `true`

**Affected code:** `src/godfather/orchestrator/lifecycle.py` - `_attempt_restart()`

**Behavior when enabled:**
- Exponential backoff with jitter: `delay = min(base * (multiplier ** attempt), max_delay)`
- Jitter: `delay * jitter_pct * (randbelow(201)/100 - 1)` (±jitter%)
- `attempt = father.restart_count`
- No delay on first attempt (attempt 0)

**Config params (in father.toml):**
```toml
[father]
restart_backoff_base_seconds = 30
restart_backoff_max_seconds = 300
restart_backoff_multiplier = 2.0
restart_jitter_pct = 0.15
restart_max_lifetime = 10
```

---

## Test Commands Reference

### Run all contract/chaos tests:
```bash
pytest tests/contract/ tests/chaos/ -v --no-cov -p no:cacheprovider
```

### Run selection tests:
```bash
pytest tests/unit/test_selection.py -v --no-cov -p no:cacheprovider
```

### Run config tests:
```bash
pytest tests/unit/test_config.py -v --no-cov -p no:cacheprovider
```

### Run all core tests:
```bash
pytest tests/unit/test_lifecycle.py tests/unit/test_selection.py tests/unit/test_father_shutdown.py tests/unit/test_health_endpoint.py tests/unit/test_spawn_father.py tests/unit/test_config.py tests/unit/test_clone_plan.py tests/unit/test_data_clone.py tests/unit/test_experiment_indexes.py tests/unit/test_migration.py tests/unit/test_child_health.py tests/unit/test_event_queue.py tests/integration/test_clone_flow.py -v --no-cov -p no:cacheprovider
```

### Run all tests:
```bash
pytest tests/unit/ tests/integration/ tests/contract/ tests/chaos/ -v --no-cov -p no:cacheprovider --ignore=tests/unit/test_ai_db_models.py --ignore=tests/unit/test_alembic.py --ignore=tests/unit/test_publisher_orchestration.py
```

---

## Rollout Commands Template

### Enable feature:
```bash
# 1. Update config
sed -i 's/phase2_<flag> = false/phase2_<flag> = true/' config/<godfather|father>.toml

# 2. Verify config loads
python -c "from src.config import load_config; c = load_config('godfather'); print(c.godfather.features.phase2_<flag>)"

# 3. Run relevant tests
pytest tests/unit/test_<relevant>.py -v --no-cov -p no:cacheprovider
```

### Verify feature works:
```bash
# Check feature flag is loaded
python -c "from src.config import load_config; c = load_config('godfather'); print(c.godfather.features.phase2_<flag>)"

# Run relevant tests
pytest tests/unit/test_<relevant>.py tests/contract/ -v --no-cov -p no:cacheprovider
```

### Rollback:
```bash
sed -i 's/phase2_<flag> = true/phase2_<flag> = false/' config/<godfather|father>.toml
```

---

## Verification Checklist per Feature

- [ ] Config loads correctly (`load_config()` returns feature flag)
- [ ] Unit tests pass
- [ ] Contract tests pass  
- [ ] Chaos tests pass (if applicable)
- [ ] Metrics/logs show feature active
- [ ] No regressions in related functionality

---

## Next Up: phase2_exponential_backoff

**File to modify:** `father.toml` → `phase2_exponential_backoff = true`
**Code to verify:** `src/godfather/orchestrator/lifecycle.py` - `_attempt_restart()`
**Config params:** `restart_backoff_base_seconds`, `restart_backoff_max_seconds`, `restart_backoff_multiplier`, `restart_jitter_pct`, `restart_max_lifetime`

### 4. phase2_exponential_backoff ✅ ENABLED
**Commit:** `875209b`
**Files changed:**
- `config/father.toml` - `phase2_exponential_backoff = true`
- `src/config/__init__.py` - `load_config()` copies features to father section
- `src/godfather/orchestrator/lifecycle.py` - `_attempt_restart()` checks feature flag

**Behavior when enabled:**
- Exponential backoff with jitter
- `delay = min(base * (multiplier ** attempt), max_delay)`
- Jitter: `delay * jitter_pct * (randbelow(201)/100 - 1)` (±jitter%)
- `attempt = father.restart_count`
- No delay on first attempt (attempt 0)

**Config params (in father.toml):**
```toml
[father]
restart_backoff_base_seconds = 30
restart_backoff_max_seconds = 300
restart_backoff_multiplier = 2.0
restart_jitter_pct = 0.15
restart_max_lifetime = 10
```

**Behavior when disabled (fallback - `_simple_restart()`):**
- No delay between restarts
- Same restart policy checks (window, lifetime)
- Immediate restart attempt

**Tests passing:** 27 lifecycle+config tests, 14 contract/chaos tests

---

### Updated Feature Flags Status

| Flag | Config File | Default | Current | Status |
|------|-------------|---------|---------|--------|
| `phase2_experiment_indexes` | godfather.toml | false | false | Ready (awaiting alembic upgrade) |
| `phase2_pick_father_lock` | godfather.toml | false | **true** | ✅ **ENABLED** |
| `phase2_exponential_backoff` | father.toml | false | **true** | ✅ **ENABLED** |
| `phase2_child_degradation` | father.toml | false | false | Next |
| `phase2_clone_idempotency` | godfather.toml | false | false | Pending |
| `phase2_migration` | father.toml | false | false | Pending |

---

## Next: phase2_child_degradation

**File to modify:** `father.toml` → `phase2_child_degradation = true`
**Code to verify:** `src/bot/child/startup.py`, `src/bot/child/health.py`, `src/bot/child/event_queue.py`, `src/bot/child/errors.py`
**Config params (in father.toml):**
```toml
[father.health]
db_connection_timeout_seconds = 10
father_registration_timeout_seconds = 5
health_port_base = 8100
degraded_mode_features = ["reminders", "no_show", "daily_report", "questions", "event_flush"]
```

### 4. phase2_exponential_backoff ✅ ENABLED
**Commit:** `3ac1e6d`
**Files changed:**
- `config/father.toml` - `phase2_exponential_backoff = true`
- `src/config/__init__.py` - `load_config()` copies features to father section
- `src/godfather/orchestrator/lifecycle.py` - `_attempt_restart()` checks feature flag

**Behavior when enabled:**
- Exponential backoff with jitter
- `delay = min(base * (multiplier ** attempt), max_delay)`
- Jitter: `delay * jitter_pct * (randbelow(201)/100 - 1)` (±jitter%)
- `attempt = father.restart_count`
- No delay on first attempt (attempt 0)

**Config params (in father.toml):**
```toml
[father]
restart_backoff_base_seconds = 30
restart_backoff_max_seconds = 300
restart_backoff_multiplier = 2.0
restart_jitter_pct = 0.15
restart_max_lifetime = 10
```

**Behavior when disabled (fallback - `_simple_restart()`):**
- No delay between restarts
- Same restart policy checks (window, lifetime)
- Immediate restart attempt

**Tests passing:** 27 lifecycle+config tests, 14 contract/chaos tests

---

### Updated Feature Flags Status

| Flag | Config File | Default | Current | Status |
|------|-------------|---------|---------|--------|
| `phase2_experiment_indexes` | godfather.toml | false | false | Ready (awaiting alembic upgrade) |
| `phase2_pick_father_lock` | godfather.toml | false | **true** | ✅ **ENABLED** |
| `phase2_exponential_backoff` | father.toml | false | **true** | ✅ **ENABLED** |
| `phase2_child_degradation` | father.toml | false | false | Next |
| `phase2_clone_idempotency` | godfather.toml | false | false | Pending |
| `phase2_migration` | father.toml | false | false | Pending |

---

## Next: phase2_child_degradation

**File to modify:** `father.toml` → `phase2_child_degradation = true`
**Code to verify:** `src/bot/child/startup.py`, `src/bot/child/health.py`, `src/bot/child/event_queue.py`, `src/bot/child/errors.py`
**Config params (in father.toml):**
```toml
[father.health]
db_connection_timeout_seconds = 10
father_registration_timeout_seconds = 5
health_port_base = 8100
degraded_mode_features = ["reminders", "no_show", "daily_report", "questions", "event_flush"]
```

### 5. phase2_child_degradation ✅ ENABLED
**Commit:** `31be439`
**Files changed:**
- `config/father.toml` - `phase2_child_degradation = true`
- `src/bot/child/startup.py` - `_on_startup()` checks feature flag

**Behavior when enabled:**
- Graceful degradation on father registration failure (logs error but continues)
- Starts health server on configured port
- Continues running core tasks (reminders, no-show, daily reports, questions)
- Health server reports degraded features

**Behavior when disabled (legacy):**
- Father registration failure crashes the bot
- No health server

**Config params (in father.toml):**
```toml
[father.health]
db_connection_timeout_seconds = 10
father_registration_timeout_seconds = 5
health_port_base = 8100
degraded_mode_features = ["reminders", "no_show", "daily_report", "questions", "event_flush"]
```

**Tests passing:** 124 tests (110 core + 14 contract/chaos)

---

### Updated Feature Flags Status

| Flag | Config File | Default | Current | Status |
|------|-------------|---------|---------|--------|
| `phase2_experiment_indexes` | godfather.toml | false | false | Ready (awaiting alembic upgrade) |
| `phase2_pick_father_lock` | godfather.toml | false | **true** | ✅ **ENABLED** |
| `phase2_exponential_backoff` | father.toml | false | **true** | ✅ **ENABLED** |
| `phase2_child_degradation` | father.toml | false | **true** | ✅ **ENABLED** |
| `phase2_clone_idempotency` | godfather.toml | false | false | Next |
| `phase2_migration` | father.toml | false | false | Pending |

---

## Next: phase2_clone_idempotency

**File to modify:** `godfather.toml` → `phase2_clone_idempotency = true`
**Code to verify:** `src/services/bot_cloner.py` (clone_request, clone_bot), `src/godfather/routes/web_ui.py` (clone_progress)
**Config params:** Uses existing Redis for idempotency keys and progress tracking
