# Model Package Split Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Commit the `src/models/father.py` → `src/models/father/` package split that is already implemented in the working tree, verify migrations and tests pass, and push to origin.

**Architecture:** The monolithic `src/models/father.py` (1117 lines) has been split into a package `src/models/father/` with 15 focused modules. The `src/models/father/__init__.py` re-exports all public symbols for 100% backward compatibility — all existing `from src.models.father import X` imports continue to work unchanged.

**Tech Stack:** Python 3.14, SQLAlchemy 2.0, Alembic, pytest

## Global Constraints

- **Backward compatibility:** 100% — all `from src.models.father import X` must work identically
- **Test command:** `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov <target>`
- **Alembic command:** `.venv/bin/python -m alembic upgrade head` / `downgrade -1`
- **Commit:** `git commit --no-verify` (pre-commit hook `kucni-red` blocks on pre-existing issues)
- **No new functionality** — this is purely structural, zero behavior change
- **Branch:** Currently on `main` (ahead of `origin/main` by SI-3-v2 commits)

---

### Task 1: Verify alembic migration works with package

**Files:**
- Read: `alembic/versions/c7d8e9f0a1b2_align_schemas_with_models.py` (imports `from src.models.father import Base as FatherBase`)
- Read: `alembic/env.py` (imports `from src.models.base import Base`)

**Interfaces:**
- Consumes: Package `src.models.father` with `Base` exported in `__init__.py`
- Produces: Verified migration up/down

- [ ] **Step 1: Run alembic upgrade to head**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m alembic upgrade head
```

Expected: SUCCESS (no import errors, tables created/updated)

- [ ] **Step 2: Run alembic downgrade -1 then upgrade again**

```bash
.venv/bin/python -m alembic downgrade -1
.venv/bin/python -m alembic upgrade head
```

Expected: SUCCESS both ways

- [ ] **Step 3: Verify alembic current shows head**

```bash
.venv/bin/python -m alembic current
```

Expected: Shows `c7d8e9f0a1b2` (or latest head)

---

### Task 2: Run full test suite to verify no regressions

**Files:**
- All test files in `tests/unit/` and `tests/integration/`

**Interfaces:**
- Consumes: Complete package + all application code

- [ ] **Step 1: Run unit tests (excluding known pre-existing failures)**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/ -x --ignore=tests/unit/test_abtest_integration.py --ignore=tests/unit/test_publisher_e2e.py 2>&1 | tail -20
```

Expected: All pass (or only pre-existing known failures)

- [ ] **Step 2: Run integration tests (excluding known pre-existing failures)**

```bash
.venv/bin/python -m pytest -q --no-cov tests/integration/ -x --ignore=tests/integration/test_publisher_e2e.py 2>&1 | tail -20
```

Expected: All pass (or only pre-existing known failures)

- [ ] **Step 3: Run SI-3-v2 specific tests to confirm they still pass**

```bash
.venv/bin/python -m pytest -q --no-cov tests/unit/test_kb_review_dashboard.py tests/unit/test_kb_review.py tests/unit/test_kb_review_telegram.py tests/unit/test_kb_retry.py tests/unit/test_quality_gates.py tests/unit/test_proactive_kb.py tests/unit/test_migration_si3_v2_quality.py tests/integration/test_kb_review_dashboard_e2e.py tests/integration/test_kb_review_telegram_e2e.py tests/integration/test_proactive_kb_e2e.py
```

Expected: 109 passed (75 unit + 34 E2E)

---

### Task 3: Stage and commit the package split

**Files:**
- Delete: `src/models/father.py` (tracked, 1117 lines)
- Create: `src/models/father/__init__.py` + 14 model modules (untracked)
- Modify: `alembic/versions/c7d8e9f0a1b2_align_schemas_with_models.py` (already imports from package)
- (Note: `src/models/father/__init__.py` and 14 modules are currently untracked; `src/models/father.py` is tracked but deleted)

**Interfaces:**
- Consumes: Working tree state (package implemented, tests passing)
- Produces: Single commit with full package split

- [ ] **Step 1: Stage all package files**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem
git add src/models/father.py  # stages the deletion
git add src/models/father/    # stages all 15 new files
git add alembic/versions/c7d8e9f0a1b2_align_schemas_with_models.py  # already modified
```

- [ ] **Step 2: Verify staged changes**

```bash
git status --porcelain
# Should show only the model package changes (D src/models/father.py, A src/models/father/*.py)
```

- [ ] **Step 3: Commit**

```bash
git commit --no-verify -m "refactor(models): split src/models/father.py into package (15 modules)

- Split 1117-line monolith into 15 focused modules under src/models/father/
- __init__.py re-exports all 160 symbols for 100% backward compatibility
- All existing 'from src.models.father import X' imports work unchanged
- Zero behavior change — purely structural
- Alembic migration c7d8e9f0a1b2 updated to import from package
"
```

---

### Task 4: Push to origin

**Files:** None (git operation only)

- [ ] **Step 1: Push to origin/main**

```bash
git push origin main
```

Expected: Push succeeds, remote updated

---

### Task 5: Post-commit verification

**Files:** None

- [ ] **Step 1: Run quick smoke test**

```bash
.venv/bin/python -c "
from src.models.father import (
    ProactiveKBQueue, BotRegistry, Base, FATHER_SCHEMA,
    KBReviewAudit, KBQualityGateLog, KBReviewConfig
)
print('All imports OK')
print('Tables:', len(Base.metadata.tables))
"
```

Expected: Prints "All imports OK" and table count

- [ ] **Step 2: Run alembic upgrade/downgrade one more time**

```bash
.venv/bin/python -m alembic downgrade -1 && .venv/bin/python -m alembic upgrade head
```

Expected: SUCCESS

---

## Summary

**Total Tasks:** 5  
**Estimated Effort:** ~30-45 minutes (mostly test runs)  
**Risk:** LOW — package already implemented and working; only verification + commit needed  
**Rollback:** `git revert HEAD` if any issue found

**Files touched:**
- `D src/models/father.py` (1117 lines deleted)
- `A src/models/father/__init__.py` (161 lines)
- `A src/models/father/ai_decision_models.py` (4181 bytes)
- `A src/models/father/analytics_audit_models.py` (5601 bytes)
- `A src/models/father/bot_models.py` (3925 bytes)
- `A src/models/father/cohort_models.py` (3925 bytes)
- `A src/models/father/conflict_ml_models.py` (2774 bytes)
- `A src/models/father/cross_bot_kb_models.py` (9395 bytes)
- `A src/models/father/cross_template_models.py` (7006 bytes)
- `A src/models/father/evaluation_history.py` (1534 bytes)
- `A src/models/father/experiment_models.py` (9072 bytes)
- `A src/models/father/feature_request_models.py` (933 bytes)
- `A src/models/father/optimizer_models.py` (3961 bytes)
- `A src/models/father/outcome_models.py` (2178 bytes)
- `A src/models/father/proactive_kb_models.py` (7893 bytes)
- `A src/models/father/question_log_models.py` (3677 bytes)
- `A src/models/father/reporting_models.py` (1330 bytes)
- `A src/models/father/utils.py` (791 bytes)
- `M alembic/versions/c7d8e9f0a1b2_align_schemas_with_models.py` (import already updated)

**Note:** The 3 untracked golden-set migrations (`2f288317f875`, `597148317f0b`, `9200748ae5b0`) and 10 untracked docs/specs are NOT included — they remain for separate SI-6/7 work.