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

## ✅ Step 2: Cross-Template Analysis Tests (READY TO START)

### Target: `cross_template_analysis.py`
- `aggregate_results_cross_template` - per-template + cross-template aggregation
- Fixtures needed: `AiDecision`, `OutcomeMeasurement` records for E2E

---

## ✅ Step 3: Cross-Template Scheduler Tests (READY TO START)

### Target: `cross_template_scheduler.py`
- `cron_bridge_guardrails` - cost/outcome guardrail evaluation
- `cron_version_check` - template version conflict detection

---

## ✅ Step 4: Cross-Template API Tests (PARTIAL)

### Target: `cross_template_api.py` (godfather routes)
- [x] `test_cross_template_results_handler_invokes_aggregation`
- [x] `test_retract_handler_invokes_service`
- [ ] Full endpoint coverage (start, pause, resume, conclude, promote, status)

---

## ✅ Step 5: Dashboard Cross-Template Tab (NOT STARTED)

### Target: Dashboard cross-template tab
- E2E integration tests
- SSE events testing
- Bridge table rendering