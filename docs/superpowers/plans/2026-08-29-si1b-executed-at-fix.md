# SI-1b: executed_at Fix Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix latent SI-1 gap — ensure `executed_at` is set on ALL applied decisions (both manual and auto), so OutcomeTracker can measure them.

**Architecture:** Two simple one-line fixes in existing functions that set `status="applied"`:
1. `_record_applied` in `apply.py` (used by auto-apply path)
2. `update_decision_status` in `godfather/db.py` (used by manual owner approval path)

**Tech Stack:** Python 3.11+, SQLAlchemy 2.0 (async), pytest, ruff

---

## Global Constraints

- No DB schema changes needed — `executed_at` column already exists in `AiDecision` model
- Use `datetime.now(timezone.utc)` for timezone-aware timestamps (consistent with existing `autoapprove.py:186`)
- Only set `executed_at` when status transitions TO "applied" (not on other status changes)
- Maintain existing behavior for auto-approve (already has `executed_at` via `autoapprove.py:186`)
- Suite coverage gate: `--cov-fail-under=90`; single-file runs use `--no-cov`

---

## File Structure

```
src/father/selfimprove/
├── apply.py                          # MODIFY: _record_applied + executed_at
└── tests/unit/test_selfimprove_apply.py  # MODIFY: add executed_at assertions

src/crews/godfather/
├── db.py                             # MODIFY: update_decision_status + executed_at
└── tests/unit/test_godfather_proposal_callbacks.py  # MODIFY: add executed_at assertions
```

---

## Task 1: Fix `_record_applied` in `apply.py`

**Files:**
- Modify: `src/father/selfimprove/apply.py:49`
- Test: `tests/unit/test_selfimprove_apply.py`

**Interfaces:**
- Consumes: `datetime`, `timezone` (imports)
- Produces: `row.executed_at = datetime.now(timezone.utc)` after `row.status = "applied"`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_selfimprove_apply.py — append
async def test_record_applied_sets_executed_at(child_sm):
    """_record_applied should set executed_at on the decision."""
    from src.father.selfimprove.apply import _record_applied
    from src.models.father import AiDecision

    async with child_sm() as session:
        dec = AiDecision(decision_type="content_gap", status="pending", summary="test")
        session.add(dec)
        await session.commit()
        decision_id = dec.id

    decision = {"id": decision_id, "details": json.dumps({"gap_type": "service", "name": "test", "price": 100, "duration_minutes": 30})}
    
    await _record_applied(db_cfg, decision)
    
    async with child_sm() as session:
        row = await session.get(AiDecision, decision_id)
        assert row.status == "applied"
        assert row.executed_at is not None
        assert row.executed_at.tzinfo is not None  # timezone-aware
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_selfimprove_apply.py::test_record_applied_sets_executed_at -v --no-cov`
Expected: FAIL with `AssertionError: assert None is not None` (executed_at is None)

- [ ] **Step 3: Write minimal implementation**

```python
# src/father/selfimprove/apply.py — add import at top
from datetime import datetime, timezone

# In _record_applied function, after line 49 (row.status = "applied"):
row.executed_at = datetime.now(timezone.utc)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_selfimprove_apply.py::test_record_applied_sets_executed_at -v --no-cov`
Expected: PASS

- [ ] **Step 5: Run all apply tests to ensure no regression**

Run: `pytest tests/unit/test_selfimprove_apply.py --no-cov -v`
Expected: All PASS

- [ ] **Step 6: Commit**

```bash
git add src/father/selfimprove/apply.py tests/unit/test_selfimprove_apply.py
git commit -m "fix(selfimprove): set executed_at in _record_applied for SI-1 measurement"
```

---

## Task 2: Fix `update_decision_status` in `godfather/db.py`

**Files:**
- Modify: `src/crews/godfather/db.py:49-59`
- Test: `tests/unit/test_godfather_proposal_callbacks.py`

**Interfaces:**
- Consumes: `datetime`, `timezone` (imports)
- Produces: `executed_at=datetime.now(timezone.utc)` in `.values()` when `new_status == "applied"`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_godfather_proposal_callbacks.py — append
import pytest
from datetime import timezone
from unittest.mock import AsyncMock

from src.crews.godfather.db import update_decision_status
from src.models.father import AiDecision


@pytest.mark.asyncio
async def test_update_decision_status_sets_executed_at_on_applied(sm, db_cfg):
    """update_decision_status should set executed_at when status becomes 'applied'."""
    async with sm() as session:
        dec = AiDecision(
            decision_type="content_gap",
            status="pending",
            summary="test",
            details="{}",
            solution="{}",
            escalated_to="godfather",
        )
        session.add(dec)
        await session.commit()
        decision_id = dec.id

    await update_decision_status(db_cfg, decision_id, "applied", "owner")
    
    async with sm() as session:
        row = await session.get(AiDecision, decision_id)
        assert row.status == "applied"
        assert row.executed_at is not None
        assert row.executed_at.tzinfo is not None


@pytest.mark.asyncio
async def test_update_decision_status_no_executed_at_on_rejected(sm, db_cfg):
    """update_decision_status should NOT set executed_at when status is NOT 'applied'."""
    async with sm() as session:
        dec = AiDecision(
            decision_type="content_gap",
            status="pending",
            summary="test",
            details="{}",
            solution="{}",
            escalated_to="godfather",
        )
        session.add(dec)
        await session.commit()
        decision_id = dec.id

    await update_decision_status(db_cfg, decision_id, "rejected", "owner")
    
    async with sm() as session:
        row = await session.get(AiDecision, decision_id)
        assert row.status == "rejected"
        assert row.executed_at is None  # NOT set on rejection
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_godfather_proposal_callbacks.py::test_update_decision_status_sets_executed_at_on_applied tests/unit/test_godfather_proposal_callbacks.py::test_update_decision_status_no_executed_at_on_rejected -v --no-cov`
Expected: FAIL — executed_at not set on applied, or incorrectly set on rejected

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/godfather/db.py — add import at top
from datetime import datetime, timezone

# In update_decision_status function, modify the values dict:
async def update_decision_status(
    db_cfg: DatabaseConfig,
    decision_id: int,
    new_status: str,
    reviewed_by: str,
    solution: dict | None = None,
) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        values = {
            "status": new_status,
            "reviewed_by": reviewed_by,
            "solution": json.dumps(solution or {}),
            "updated_at": datetime.now(timezone.utc),
        }
        # SI-1b: set executed_at when decision is applied
        if new_status == "applied":
            values["executed_at"] = datetime.now(timezone.utc)
        
        stmt = (
            update(AiDecision)
            .where(AiDecision.id == decision_id)
            .values(**values)
        )
        await session.execute(stmt)
        await session.commit()
```

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_godfather_proposal_callbacks.py::test_update_decision_status_sets_executed_at_on_applied tests/unit/test_godfather_proposal_callbacks.py::test_update_decision_status_no_executed_at_on_rejected -v --no-cov`
Expected: PASS

- [ ] **Step 5: Run all proposal callback tests to ensure no regression**

Run: `pytest tests/unit/test_godfather_proposal_callbacks.py --no-cov -v`
Expected: All PASS

- [ ] **Step 6: Commit**

```bash
git add src/crews/godfather/db.py tests/unit/test_godfather_proposal_callbacks.py
git commit -m "fix(godfather): set executed_at on applied decisions for SI-1 measurement"
```

---

## Task 3: Add test assertions to existing tests (regression guard)

**Files:**
- Modify: `tests/unit/test_selfimprove_apply.py`
- Modify: `tests/unit/test_godfather_proposal_callbacks.py`

- [ ] **Step 1: Add `executed_at` assertions to existing apply tests**

In `test_apply_records_applied_log_and_status` (apply.py test), add:
```python
assert row.executed_at is not None
assert row.executed_at.tzinfo is not None
```

- [ ] **Step 2: Add `executed_at` assertions to proposal callback tests**

In `gap_approve_handler` test, add:
```python
assert row.executed_at is not None
assert row.executed_at.tzinfo is not None
```

- [ ] **Step 3: Run tests**

Run: `pytest tests/unit/test_selfimprove_apply.py tests/unit/test_godfather_proposal_callbacks.py --no-cov -v`
Expected: All PASS

- [ ] **Step 4: Commit**

```bash
git add tests/unit/test_selfimprove_apply.py tests/unit/test_godfather_proposal_callbacks.py
git commit -m "test(si1b): add executed_at assertions to regression tests"
```

---

## Task 4: Final verification

- [ ] **Step 1: Run full unit suite with coverage**

Run: `pytest tests/unit/`
Expected: All PASS, coverage ≥90%

- [ ] **Step 2: Ruff check**

Run: `ruff check src/father/selfimprove/apply.py src/crews/godfather/db.py`
Expected: Clean

- [ ] **Step 3: Verify imports work**

Run: `python -c "from src.father.selfimprove.apply import _record_applied; from src.crews.godfather.db import update_decision_status; print('OK')"`
Expected: OK

- [ ] **Step 4: Final commit (if any remaining changes)**

```bash
git add -A
git commit -m "fix(si1b): executed_at fix complete - SI-1 measurement now works for all applied decisions"
```

---

## Verification Checklist

- [ ] `_record_applied` sets `executed_at` (timezone-aware)
- [ ] `update_decision_status` sets `executed_at` ONLY when `new_status == "applied"`
- [ ] `update_decision_status` does NOT set `executed_at` on "rejected"
- [ ] Auto-approve path unchanged (already had `executed_at`)
- [ ] All existing tests pass
- [ ] New tests pass
- [ ] Coverage ≥90%
- [ ] Ruff clean
- [ ] SI-1 `get_decisions_ready_for_measurement` now sees both manual and auto applied decisions

---

**Plan complete and saved to `docs/superpowers/plans/2026-08-29-si1b-executed-at-fix.md`. Two execution options:**

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**