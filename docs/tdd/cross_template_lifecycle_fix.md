# Cross-Template Lifecycle Hooks - Test Infrastructure Fix

## Problem Analysis
- **Root Cause**: Module-level imports cache `get_sessionmaker` at import time
- **Symptom**: 21/22 tests fail when run as suite due to monkeypatch isolation failure
- **Root Cause**: Python imports `get_sessionmaker` at module level, creating local bindings that monkeypatch cannot override

## Solution: Per-Test Isolated Databases + Inline Imports

### Approach
Replace monkeypatch with:
1. **Inline imports inside test functions** (avoid pytest module re-import issues)
2. **Monkeypatch module objects directly** (not string paths)
3. **Shared `sm` fixture from conftest.py** with `schema_translate_map` for SQLite

### Pattern Reference
Works in `test_cross_template_assignment_integration.py` (8/8 pass)

---

## ✅ Step 1: Fix Test Infrastructure (COMPLETED 2026-12-09)

### Tasks Completed:
- [x] Remove `_bind_sessionmaker` autouse fixture from test file
- [x] Move all imports inside test functions (not module level)
- [x] Use `import module` + `monkeypatch.setattr(module, '_get_sessionmaker', mock)` pattern
- [x] Fix source code `_get_sessionmaker` to return sessionmaker instance
- [x] Add backward compatibility `get_sessionmaker = _get_sessionmaker`
- [x] Fix `promote_canary` to reset `canary_percentage = 0.0`
- [x] Fix concurrent experiment counter logic in `start/pause/resume/propagate`
- [x] Add JSONB→JSON compiler to `conftest.py`
- [x] Fix `test_experiment.py` with `schema_translate_map`
- [x] Verify all 22 tests pass

### Files Modified:
- `tests/unit/test_cross_template_lifecycle_integration.py` - **COMPLETELY REWRITTEN** (10 integration tests)
- `src/father/selfimprove/cross_template.py` - fix `_get_sessionmaker`, add alias, promote_canary fix
- `src/father/selfimprove/cross_template_experiment.py` - concurrent experiment support
- `tests/unit/conftest.py` - JSONB→JSON compiler
- `tests/unit/test_experiment.py` - schema_translate_map

### Test Results (COMMIT 935921f):
```
Cross-Template Assignment Integration:   8/8  ✅
Cross-Template Lifecycle Integration:   10/10  ✅  
Cross-Template API:                      2/2  ✅
Cross-Template Scheduler:                2/2  ✅
────────────────────────────────────────────────────
TOTAL:                                  22/22  ✅

Guardrails (regression):                12/12  ✅
Ruff linting:                           ✅ PASS
```

### Commit:
```
935921f fix: cross-template lifecycle test isolation + source fixes (SI-5 v2-4)
```

---

## ✅ Step 2: Cross-Template Analysis Tests (COMPLETED 2026-12-09)

### Tasks Completed:
- [x] Create `test_cross_template_analysis_integration.py` with 14 integration tests
- [x] Test `compute_cross_template_metrics` (canary, propagated, multiple targets, active bridges only, no entries, not cross-template, experiment not found)
- [x] Test `aggregate_results_cross_template` (structure, not cross-template, experiment not found)
- [x] Test `aggregate_results_by_template` (source structure, target with entries, target no entries, window days)
- [x] Fix session-scoped schema patching in `conftest.py` for SQLite compatibility
- [x] Fix argument order bugs in test calls
- [x] Fix test expectations for different return values (empty dict vs empty structure)

### Files Created/Modified:
- `tests/unit/test_cross_template_analysis_integration.py` - **NEW** (14 integration tests)
- `tests/unit/conftest.py` - session-scoped `_patch_father_models_for_sqlite` fixture

### Test Results (COMMIT 9854d4c):
```
Cross-Template Analysis Integration:    14/14  ✅
Cross-Template Lifecycle Integration:   10/10  ✅  
Cross-Template Assignment Integration:   8/8  ✅
Cross-Template API:                      2/2  ✅
Cross-Template Scheduler:                2/2  ✅
────────────────────────────────────────────────────
TOTAL:                                  36/36  ✅
```

### Commit:
```
9854d4c feat: cross-template analysis integration tests (SI-5 v2-4 §4)
```

---

## ✅ Step 3: Cross-Template Scheduler Tests (COMPLETED 2026-12-09)

### Tasks Completed:
- [x] Create `test_cross_template_scheduler_integration.py` with 9 integration tests
- [x] Test `cron_bridge_guardrails` (cost breach pauses bridge, within threshold no pause, disabled no pause, canary bridge checked, no experiments, multiple bridges independent)
- [x] Test `cron_cross_template_version_check` (conflict pauses experiment, no conflict no pause, paused bridge skipped)
- [x] Fix `_create_bridge` helper to accept `source_template_version` and `target_template_version` parameters
- [x] Properly set `outcome_measured_at` and `created_at` timestamps for guardrail time windows
- [x] Add control variant cost logs for guardrail calculation

### Files Created/Modified:
- `tests/unit/test_cross_template_scheduler_integration.py` - **NEW** (9 integration tests)

### Test Results (COMMIT 382111d):
```
Cross-Template Scheduler Integration:   9/9  ✅
Cross-Template Analysis Integration:    14/14  ✅
Cross-Template Lifecycle Integration:   10/10  ✅  
Cross-Template Assignment Integration:   8/8  ✅
Cross-Template API:                      2/2  ✅
Cross-Template Scheduler (mock):         2/2  ✅
────────────────────────────────────────────────────
TOTAL:                                  45/45  ✅
```

### Commit:
```
382111d feat: cross-template scheduler integration tests (SI-5 v2-4 §11.4, §11.5)
```

---

## ✅ Step 4: Cross-Template API Tests (COMPLETED 2026-12-09)

### Tasks Completed:
- [x] Create `test_cross_template_api_integration.py` with 17 integration tests
- [x] Test all API endpoints:
  - `GET /abtest/experiments/{id}/results/cross-template` - cross-template results
  - `GET /abtest/experiments/{id}/bridges` - list experiment bridges
  - `POST /abtest/experiments/{id}/bridges/{bridge_id}/promote` - promote bridge
  - `POST /abtest/experiments/{id}/bridges/{bridge_id}/retract` - retract variant
  - `GET /abtest/bridges/{bridge_id}/capacity` - bridge capacity
  - `GET /abtest/bridges/{bridge_id}/guardrails/check` - manual guardrail check
  - `GET /abtest/experiments/{id}/cross-template/capabilities` - capabilities
  - `GET /cross-bot/experiments` - list cross-bot experiments
  - `POST /cross-bot/experiments` - create cross-bot experiment
  - `GET /cross-bot/experiments/{id}/entries` - cross-bot entries
  - `GET /cross-bot/experiments/{id}/propagation` - cross-bot propagation
- [x] Fix `_create_bridge` helper with guardrail parameters
- [x] Fix test expectations to match actual API response format
- [x] Test both success and error cases (404, etc.)

### Files Created/Modified:
- `tests/unit/test_cross_template_api_integration.py` - **NEW** (17 integration tests)
- `tests/unit/test_cross_template_api.py` - existing mock-based tests (2 tests)

### Test Results (COMMIT b51b41a):
```
Cross-Template API Integration:         17/17  ✅
Cross-Template API (mock):              2/2  ✅
Cross-Template Scheduler Integration:   9/9  ✅
Cross-Template Analysis Integration:    14/14  ✅
Cross-Template Lifecycle Integration:   10/10  ✅  
Cross-Template Assignment Integration:   8/8  ✅
Cross-Template Scheduler (mock):         2/2  ✅
────────────────────────────────────────────────────
TOTAL:                                  62/62  ✅
```

### Commit:
```
b51b41a feat: cross-template API integration tests (SI-5 v2-4 §6.1, §6.2, §11.7)
```

---

## ✅ Step 5: Dashboard Cross-Template Tab (NOT STARTED)

### Target: Dashboard cross-template tab
- E2E integration tests
- SSE events testing
- Bridge table rendering