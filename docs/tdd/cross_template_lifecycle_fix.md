# Cross-Template Lifecycle Hooks - Test Infrastructure Fix

## Problem Analysis
- **Root Cause**: Module-level imports cache `get_sessionmaker` at import time
- **Symptom**: 21/22 tests fail when run as suite due to monkeypatch isolation failure
- **Root Cause**: Python imports `get_sessionmaker` at module level, creating local bindings that monkeypatch cannot override

## Solution: Option 1 - Per-Test Isolated Databases

### Approach
Replace monkeypatch with per-test isolated SQLite databases (each test gets unique `:memory:` or file-based DB)

### Pattern Reference
Already works in `test_cross_template_assignment_integration.py` (8/8 pass)

### Implementation Plan
1. Remove monkeypatch fixture `_bind_sessionmaker`
2. Create per-test isolated DB fixture
3. Use unique SQLite DB per test (unique URI per test)
3. Remove monkeypatch fixture `_bind_sessionmaker`
4. Run tests to verify all 22 pass

---

## Step 1: Fix Test Infrastructure (Current Step)

### Tasks:
- [ ] Remove `_bind_sessionmaker` fixture from test file
- [ ] Create isolated DB fixture per test
- [ ] Remove monkeypatch fixture `_bind_sessionmaker`
- [ ] Verify all 22 tests pass

### Files to Modify:
- `tests/unit/test_cross_template_lifecycle_integration.py` - Remove monkeypatch, add isolated DB fixture

---

## Step 2: Cross-Template Analysis Tests (After Step 1)

### Target: `cross_template_analysis.py`
- Aggregation logic tests
- Per-template + cross-template aggregation

---

## Step 3: Cross-Template Scheduler Tests

### Target: `cross_template_scheduler.py`
- Guardrail cron tests
- Version conflict cron tests

---

## Step 4: Cross-Template API Tests

### Target: `cross_template_api.py`
- Full API endpoint coverage

---

## Step 5: Dashboard Cross-Template Tab

### Target: Dashboard cross-template tab
- E2E integration tests
- SSE events testing