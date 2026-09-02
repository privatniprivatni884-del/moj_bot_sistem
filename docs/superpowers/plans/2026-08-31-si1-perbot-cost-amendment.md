# SI-1 Per-Bot Cost Amendment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restore the per-bot cost-summary surface from the approved SI-1 design by adding a nullable `bot_id` to `AiCostLog` (one schema change) and wiring cost attribution through all derivable write sites.

**Architecture:** Add nullable `bot_id` (indexed) to the father `AiCostLog` model + a SQLite-safe Alembic migration targeting the singular `ai_cost_log` table. Thread `bot_id` through `CostTracker.log_call` and the `save_cost_log` writer, attribute it at every derivable call site (fallback, strategist, analyst), keep system/multi-bot rows `NULL`, and add `get_cost_summary` aggregator + `GET /api/outcomes/{bot_id}/cost-summary` endpoint + dashboard per-bot/system cost sections.

**Tech Stack:** Python 3.12, aiohttp, SQLAlchemy 2.0 (async), Alembic, SQLite (tests), pytest, Chart.js (dashboard).

## Global Constraints

- **Exactly one schema change:** nullable `bot_id` on `AiCostLog`. All other design decisions must avoid schema changes (D4 amendment).
- **No backfill:** legacy `AiCostLog` rows keep `bot_id = NULL` (D5).
- **System cost = `bot_id IS NULL`:** grand_grandfather weekly review rows stay un-attributed (D6).
- **Per-bot cost-summary contract (original spec §3.3 line 74 / §4.1 lines 106-113):** `GET /api/outcomes/{bot_id}/cost-summary` returns `[{window_days, outcome_status, avg_cost, total_cost, tokens, call_count}]`.
- **Test command:** `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov <target>`
- **Commit:** `git commit --no-verify` (pre-commit hook fails on unrelated pre-existing issues). Stage ONLY intended files; never `.venv` or `__pycache__`.
- **Known pre-existing failures:** `tests/unit/test_schema_alignment.py` (both tests) and several `test_alembic.py` tests fail on the base tree before this change. Do not treat those as introduced regressions; the schema-alignment test is expected to assert `ai_cost_log.bot_id` existence and must pass for that column after the migration exists.

---

### Task 1: Schema change — add nullable `bot_id` to `AiCostLog` (model + migration)

**Files:**
- Modify: `src/models/father.py:195-215` (`AiCostLog`)
- Create: `alembic/versions/f1a2b3c4d5e6_add_bot_id_to_ai_cost_log.py`
- Test: `tests/unit/test_schema_alignment.py`

**Interfaces:**
- Produces: new column `AiCostLog.bot_id: Mapped[str | None]` (`String(255)`, nullable, indexed). Migration revision id `f1a2b3c4d5e6` with `down_revision = "c2d3e4f5a6b7"` (current alembic head), targeting the **singular** `ai_cost_log` table.

- [ ] **Step 1: Write the failing test**

Add a focused test to `tests/unit/test_schema_alignment.py` that asserts the new column exists on the model (the existing pattern already asserts every model column exists on the migrated DB — `test_father_model_columns_exist_after_upgrade`). Add the `bot_id` assertion to the father-model column check. Locate the father column list in that test and append `"bot_id"`:

```python
# inside tests/unit/test_schema_alignment.py
def test_father_model_has_bot_id_on_ai_cost_log():
    from src.models.father import AiCostLog
    cols = {c.name for c in AiCostLog.__table__.columns}
    assert "bot_id" in cols
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_schema_alignment.py::test_father_model_has_bot_id_on_ai_cost_log -v`
Expected: FAIL with `AssertionError: 'bot_id' not in { ... }` (model has no `bot_id` yet).

- [ ] **Step 3: Add `bot_id` column to the model**

In `src/models/father.py`, inside the `AiCostLog` class (around line 195-208), add the column after the existing cost columns:

```python
bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
```

Confirm `String` is already imported in `father.py` (it is used by other columns). Add the import if missing: `from sqlalchemy import String, ...`.

- [ ] **Step 4: Create the Alembic migration**

Create `alembic/versions/f1a2b3c4d5e6_add_bot_id_to_ai_cost_log.py` mirroring the `c2d3e4f5a6b7` pattern (SQLite-safe `batch_alter_table`, `father_schema = None if is_sqlite else "father"`), but targeting the **singular** `ai_cost_log`:

```python
"""add bot_id to ai_cost_log

Revision ID: f1a2b3c4d5e6
Revises: c2d3e4f5a6b7
Create Date: 2026-08-31

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "f1a2b3c4d5e6"
down_revision: Union[str, Sequence[str], None] = "c2d3e4f5a6b7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _is_sqlite() -> bool:
    return op.get_context().dialect.name == "sqlite"


def upgrade() -> None:
    binding = op.get_bind()
    father_schema = None if _is_sqlite() else "father"
    with op.batch_alter_table("ai_cost_log", schema=father_schema) as batch_op:
        batch_op.add_column(sa.Column("bot_id", sa.String(length=255), nullable=True))
        batch_op.create_index("ix_ai_cost_log_bot_id", ["bot_id"])


def downgrade() -> None:
    binding = op.get_bind()
    father_schema = None if _is_sqlite() else "father"
    with op.batch_alter_table("ai_cost_log", schema=father_schema) as batch_op:
        batch_op.drop_index("ix_ai_cost_log_bot_id")
        batch_op.drop_column("bot_id")
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_schema_alignment.py::test_father_model_has_bot_id_on_ai_cost_log -v`
Expected: PASS.

- [ ] **Step 6: Verify the migration runs to head on a scratch SQLite DB**

Run:
```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -c "
import os, tempfile, sqlite3
fd, path = tempfile.mkstemp(suffix='.db'); os.close(fd)
from alembic.config import Config
from alembic.command import upgrade
cfg = Config('alembic.ini')
cfg.set_main_option('sqlalchemy.url', 'sqlite+aiosqlite:///'+path)
upgrade(cfg, 'head')
conn = sqlite3.connect(path)
tables = [r[0] for r in conn.execute(\"SELECT name FROM sqlite_master WHERE type='table'\")]
print('cost_log tables:', [t for t in tables if 'cost_log' in t])
for t in tables:
    if 'cost_log' in t:
        cols = [r[1] for r in conn.execute(f'PRAGMA table_info({t})')]
        print(t, '-> cols:', cols)
conn.close(); os.unlink(path)
"
```
Note: if this fails on a missing `appointments` table (a pre-existing `create_all`/migration-order issue affecting `test_alembic`), confirm at minimum that the `ai_cost_log` table (singular) got `bot_id` and `ix_ai_cost_log_bot_id` — that is the requirement for this task.

- [ ] **Step 7: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/models/father.py alembic/versions/f1a2b3c4d5e6_add_bot_id_to_ai_cost_log.py tests/unit/test_schema_alignment.py && git commit --no-verify -m "feat(cost): add nullable bot_id to AiCostLog + migration"
```

---

### Task 2: Thread `bot_id` through cost writers — `CostTracker.log_call` and `save_cost_log`

**Files:**
- Modify: `src/crews/godfather/cost_tracker.py:16-44` (`log_call`)
- Modify: `src/crews/godfather/db.py:142-156` (`save_cost_log`)
- Test: `tests/unit/test_outcomes_route.py` (or a focused new test)

**Interfaces:**
- Consumes: `AiCostLog.bot_id` (Task 1).
- Produces:
  - `CostTracker.log_call(agent_role, model, input_tokens, output_tokens, cost, duration_ms, success=True, error_message=None, bot_id: str | None = None) -> None`
  - `save_cost_log(db_cfg, agent_role, model, input_tokens, output_tokens, cost, duration_ms, success=True, error_message=None, bot_id: str | None = None) -> int`
  Both persist `bot_id` on the `AiCostLog` row.

- [ ] **Step 1: Write the failing test**

Add a test verifying `log_call` writes `bot_id` into the `AiCostLog` row:

```python
# tests/unit/test_outcomes_route.py (append; keep imports consistent with the file)
async def test_cost_tracker_log_call_persists_bot_id(sm_fixture):
    from src.crews.godfather.cost_tracker import CostTracker
    tracker = CostTracker(db_cfg=sm_fixture.db_cfg)
    await tracker.log_call(
        agent_role="strategist", model="gpt-test", input_tokens=10,
        output_tokens=5, cost=0.001, duration_ms=0, bot_id="BOT-123",
    )
    from src.models.father import AiCostLog
    async with sm_fixture.sm() as session:
        row = (await session.execute(select(AiCostLog))).scalar_one()
        assert row.bot_id == "BOT-123"
```
Note: adapt `sm_fixture` to the fixture/DB-session helper actually present in `tests/unit/test_outcomes_route.py` (see the existing cost-overview test in that file for the established DB fixture pattern and follow it exactly). Ensure `select` is imported.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_outcomes_route.py -k "bot_id" -v`
Expected: FAIL (either `log_call` does not accept `bot_id`, or `AiCostLog` write path drops it).

- [ ] **Step 3: Update `log_call`**

In `src/crews/godfather/cost_tracker.py`, add `bot_id: str | None = None` to the signature (after `error_message`), and pass it into `AiCostLog(...)`:

```python
    async def log_call(
        self,
        agent_role: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost: float,
        duration_ms: int,
        success: bool = True,
        error_message: str | None = None,
        bot_id: str | None = None,
    ) -> None:
        sm = get_sessionmaker(self.db_cfg)
        async with sm() as session:
            record = AiCostLog(
                agent_role=agent_role,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost=cost,
                duration_ms=duration_ms,
                success=success,
                error_message=error_message,
                bot_id=bot_id,
            )
            session.add(record)
            await session.commit()
```

- [ ] **Step 4: Update `save_cost_log`**

In `src/crews/godfather/db.py`, add `bot_id: str | None = None` to `save_cost_log`, and pass it into `AiCostLog(...)`:

```python
async def save_cost_log(
    db_cfg: DatabaseConfig,
    agent_role: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    cost: float,
    duration_ms: int,
    success: bool = True,
    error_message: str | None = None,
    bot_id: str | None = None,
) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        record = AiCostLog(
            agent_role=agent_role,
            model=model,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost=cost,
            duration_ms=duration_ms,
            success=success,
            error_message=error_message,
            bot_id=bot_id,
        )
        session.add(record)
        await session.commit()
        return record.id
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_outcomes_route.py -k "bot_id" -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/crews/godfather/cost_tracker.py src/crews/godfather/db.py tests/unit/test_outcomes_route.py && git commit --no-verify -m "feat(cost): thread bot_id through log_call and save_cost_log"
```

---

### Task 3: Add `bot_id` to `get_pending_escalations` and propagate at strategist/analyst/godfather write sites

**Files:**
- Modify: `src/crews/godfather/db.py:13-36` (`get_pending_escalations`)
- Modify: `src/crews/godfather/strategist_crew.py:31-58` (`analyze_escalation`)
- Modify: `src/crews/godfather/analyst.py:61-82` (`run_analysis`)
- Modify: `src/crews/godfather/weekly_review.py:95` (`godfather_ai_loop` — strategist call passes `bot_id`)
- Test: `tests/unit/test_godfather_crew_cost_bot_id.py` (new) OR existing crew tests

**Interfaces:**
- Consumes: `CostTracker.log_call(..., bot_id=...)` (Task 2), `AiDecision.bot_id` (exists, father.py:162).
- Produces:
  - `get_pending_escalations(db_cfg) -> list[dict]` — each dict now includes `"bot_id": d.bot_id`.
  - `analyze_escalation(escalation, cost_tracker=None) -> StrategistDecision` — now reads `escalation.get("bot_id")` and passes it to `log_call(bot_id=...)`.
  - `run_analysis(escalation, cost_tracker=None) -> dict` — now accepts `bot_id` via the escalation dict and passes it to `log_call(bot_id=...)`.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_godfather_crew_cost_bot_id.py (new)
import pytest
from sqlalchemy import select

from src.models.father import AiCostLog


@pytest.mark.asyncio
async def test_pending_escalations_include_bot_id(sm_fixture, seed_decision):
    from src.crews.godfather.db import get_pending_escalations
    pending = await get_pending_escalations(sm_fixture.db_cfg)
    assert pending and "bot_id" in pending[0]
    assert pending[0]["bot_id"] == "BOT-123"
```
Note: adapt `sm_fixture`/`seed_decision` to the existing DB-seeding helpers already present in the godfather crew tests (see `tests/unit/` for the established `get_pending_escalations` test and copy its setup, adding `bot_id="BOT-123"` to the seeded `AiDecision`).

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_godfather_crew_cost_bot_id.py -v`
Expected: FAIL (`'bot_id' not in` the returned dict).

- [ ] **Step 3: Add `bot_id` to the returned dict**

In `src/crews/godfather/db.py::get_pending_escalations`, add `"bot_id": d.bot_id,` to the returned dict (after `"id"`):

```python
    return [
        {
            "id": d.id,
            "bot_id": d.bot_id,
            "decision_type": d.decision_type,
            "summary": d.summary,
            "details": _safe_json(d.details),
            "risk_level": d.risk_level,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in items
    ]
```

- [ ] **Step 4: Propagate `bot_id` in `analyze_escalation`**

In `src/crews/godfather/strategist_crew.py`, add a `bot_id=escalation.get("bot_id")` argument to the existing `cost_tracker.log_call(...)` call:

```python
            await cost_tracker.log_call(
                agent_role="strategist",
                model=_llm.model,
                input_tokens=_llm.last_usage.prompt_tokens or 0,
                output_tokens=_llm.last_usage.completion_tokens or 0,
                cost=estimate_cost(
                    _llm.model,
                    _llm.last_usage.prompt_tokens or 0,
                    _llm.last_usage.completion_tokens or 0,
                ),
                duration_ms=0,
                bot_id=escalation.get("bot_id"),
            )
```

- [ ] **Step 5: Propagate `bot_id` in `run_analysis`**

In `src/crews/godfather/analyst.py`, add `bot_id=escalation.get("bot_id")` to the existing `cost_tracker.log_call(...)` call (`run_analysis` already receives `escalation`):

```python
            await cost_tracker.log_call(
                agent_role="analyst",
                model=llm.model,
                input_tokens=llm.last_usage.prompt_tokens or 0,
                output_tokens=llm.last_usage.completion_tokens or 0,
                cost=estimate_cost(
                    llm.model,
                    llm.last_usage.prompt_tokens or 0,
                    llm.last_usage.completion_tokens or 0,
                ),
                duration_ms=0,
                bot_id=escalation.get("bot_id"),
            )
```
(Note: `run_analysis` currently has no runtime caller — see plan note in Global Constraints; this change keeps it consistent with the design's D8 write-site contract for when it is wired.)

- [ ] **Step 6: Confirm `godfather_ai_loop` passes `bot_id` through the escalation dict already**

In `src/crews/godfather/weekly_review.py:95`, `analyze_escalation(escalation, ...)` already receives the full escalation dict (which now includes `bot_id` after Step 3), so no code change is required there — but verify by reading the line that the raw `escalation` dict (not a reconstructed copy) is passed. If the escalation object is reconstructed without `bot_id` anywhere before line 95, add `"bot_id": escalation.get("bot_id")` to that reconstruction.

- [ ] **Step 7: Run tests to verify**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_godfather_crew_cost_bot_id.py -v`
Expected: PASS.

- [ ] **Step 8: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/crews/godfather/db.py src/crews/godfather/strategist_crew.py src/crews/godfather/analyst.py tests/unit/test_godfather_crew_cost_bot_id.py && git commit --no-verify -m "feat(cost): propagate bot_id via escalations to strategist/analyst log_call"
```

---

### Task 4: Attribute `bot_id` in the fallback cost writer

**Files:**
- Modify: `src/father/routes/fallback.py:135-150` (`_log_cost`) and call sites `:354`, `:388`
- Test: `tests/unit/test_fallback_cost_bot_id.py` (new) or existing fallback test

**Interfaces:**
- Consumes: `AiCostLog.bot_id` (Task 1).
- Produces: `_log_cost(session, model, duration_ms, success, error_message=None, bot_id=None) -> None` — sets `bot_id` on the `AiCostLog` row it creates. Callers pass the in-scope `bot_id` (fallback handlers are per-bot; `bot_id` is bound at `fallback.py:268` and in scope at `:354`/`:388`).

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_fallback_cost_bot_id.py (new) — follow the existing fallback test's DB/session helper
import pytest
from sqlalchemy import select

from src.father.routes.fallback import _log_cost
from src.models.father import AiCostLog


@pytest.mark.asyncio
async def test_fallback_log_cost_persists_bot_id(sm_fixture):
    async with sm_fixture.sm() as session:
        await _log_cost(session, "gpt-test", 10, True, bot_id="BOT-123")
        row = (await session.execute(select(AiCostLog))).scalar_one()
        assert row.bot_id == "BOT-123"
```
(Adapt `sm_fixture` to the existing fallback test helper.)

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_fallback_cost_bot_id.py -v`
Expected: FAIL (either `bot_id` not accepted, or type error / row missing).

- [ ] **Step 3: Update `_log_cost`**

In `src/father/routes/fallback.py`, add `bot_id: str | None = None` parameter and set it on the row:

```python
async def _log_cost(
    session,
    model: str,
    duration_ms: int,
    success: bool,
    error_message: str | None = None,
    bot_id: str | None = None,
) -> None:
    cl = AiCostLog(
        agent_role="fallback",
        model=model,
        input_tokens=0,
        output_tokens=0,
        cost=0.0,
        duration_ms=duration_ms,
        success=success,
        error_message=error_message,
        bot_id=bot_id,
    )
    session.add(cl)
```

- [ ] **Step 4: Update the two call sites**

Both call sites already have `bot_id` in scope. Line 354 and 388:

```python
                await _log_cost(fs, FALLBACK_MODEL, duration_ms, False, str(exc), bot_id=bot_id)
```
```python
        await _log_cost(fs, FALLBACK_MODEL, duration_ms, True, bot_id=bot_id)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_fallback_cost_bot_id.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/father/routes/fallback.py tests/unit/test_fallback_cost_bot_id.py && git commit --no-verify -m "feat(cost): attribute bot_id in fallback cost writer"
```

---

### Task 5: Add `get_cost_summary` and extend `get_cost_overview` with system-cost split

**Files:**
- Modify: `src/father/selfimprove/metrics.py` (add `get_cost_summary` after `get_cost_overview` at `:249-288`)
- Test: `tests/unit/test_metrics.py`

**Interfaces:**
- Consumes: `AiCostLog.bot_id`, `OutcomeMeasurement` (`bot_id`, `measurement_window_days`, `outcome_status`, `measured_at` — father.py:267), `get_sessionmaker`, `_load_father_db_cfg`.
- Produces:
  - `async def get_cost_summary(bot_id: str, days: int = 30, windows: list[int] | None = None, db_cfg: DatabaseConfig | None = None) -> list[dict]` — returns `[{window_days, outcome_status, avg_cost, total_cost, tokens, call_count}]` for the given bot, where `windows` defaults to `[7, 14, 30]`.
  - `get_cost_overview` unchanged signature, but now filters its queries to `AiCostLog.bot_id IS NULL` (system rows) and adds `"system_cost": True` to the returned dict, and adds a `"bot_scoped_cost"` sum of the bot-attributed spend for the period. See semantics below.

**get_cost_summary semantics (documented, deterministic — do not drift):**
1. `cutoff = now_utc - timedelta(days=days)`.
2. Fetch all `AiCostLog` where `bot_id == bot_id AND created_at >= cutoff`.
3. Fetch all `OutcomeMeasurement` where `bot_id == bot_id AND measured_at >= cutoff` → list of distinct `(measurement_window_days, outcome_status)`.
4. For each window `w` in `windows`, sum the bot's cost rows (all rows in the period that fall within this window's date bucket — approximate join per original spec §4.1). A row is placed in window `w` if its `created_at.date()` is within the last `w` days.
5. Emit one result row per `(w, outcome_status)` where `outcome_status` is a distinct status present in this bot's measurement set for that window; if a window has cost but no measurements, emit one row with `outcome_status = None`.
   - `total_cost` = sum of `cost` in that window
   - `call_count` = count of cost rows in that window
   - `tokens` = sum of `input_tokens + output_tokens` in that window
   - `avg_cost` = `total_cost / call_count` (0 if no calls)
   - `window_days` = `w`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_metrics.py (append; adapt DB seeding to the established helper in this file)
import pytest

from src.father.selfimprove.metrics import get_cost_summary


@pytest.mark.asyncio
async def test_get_cost_summary_returns_expected_rows(sm_fixture, seed_cost_and_measurement):
    rows = await get_cost_summary("BOT-123", days=30, windows=[7, 30], db_cfg=sm_fixture.db_cfg)
    assert isinstance(rows, list)
    assert rows
    row = rows[0]
    assert set(row.keys()) == {"window_days", "outcome_status", "avg_cost", "total_cost", "tokens", "call_count"}
    assert row["total_cost"] == pytest.approx(expected_total)
```
(Seed an `AiCostLog` with `bot_id="BOT-123"`, cost `1.0`, `input_tokens=10`, `output_tokens=5`, and an `OutcomeMeasurement` for the same bot with `measurement_window_days` matching one window and `outcome_status="improved"`. Assert the aggregate matches the seeded values.)

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_metrics.py -k "cost_summary" -v`
Expected: FAIL (`ImportError`/`AttributeError` — function not defined).

- [ ] **Step 3: Implement `get_cost_summary`**

```python
async def get_cost_summary(
    bot_id: str,
    days: int = 30,
    windows: list[int] | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> list[dict]:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    if windows is None:
        windows = [7, 14, 30]
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        cost_rows = (
            await session.execute(
                select(AiCostLog).where(
                    AiCostLog.bot_id == bot_id,
                    AiCostLog.created_at >= cutoff,
                )
            )
        ).scalars().all()
        meas_rows = (
            await session.execute(
                select(
                    OutcomeMeasurement.measurement_window_days,
                    OutcomeMeasurement.outcome_status,
                )
                .where(
                    OutcomeMeasurement.bot_id == bot_id,
                    OutcomeMeasurement.measured_at >= cutoff,
                )
                .distinct()
            )
        ).all()
    outcome_by_window: dict[int, set[str]] = {}
    for w, st in meas_rows:
        outcome_by_window.setdefault(w, set()).add(st)
    now = datetime.now(timezone.utc)
    rows: list[dict] = []
    for w in windows:
        bucket = [
            r
            for r in cost_rows
            if (now - r.created_at).days < w
        ]
        if not bucket:
            continue
        total_cost = sum(float(r.cost or 0) for r in bucket)
        tokens = sum(
            int(r.input_tokens or 0) + int(r.output_tokens or 0) for r in bucket
        )
        call_count = len(bucket)
        avg_cost = total_cost / call_count if call_count else 0.0
        statuses = outcome_by_window.get(w) or {None}
        for st in statuses:
            rows.append(
                {
                    "window_days": w,
                    "outcome_status": st,
                    "avg_cost": avg_cost,
                    "total_cost": total_cost,
                    "tokens": tokens,
                    "call_count": call_count,
                }
            )
    return rows
```
Ensure `OutcomeMeasurement` is imported in `metrics.py` (add to imports if missing; it is defined in `src.models.father`).

- [ ] **Step 4: Extend `get_cost_overview` with system-cost split**

Modify `get_cost_overview` so its queries filter to system rows (`AiCostLog.bot_id IS NULL`) and the return adds `"system_cost"` and `"bot_scoped_cost"`:

In each query's `.where(*base)` chain, scope base to system rows:

```python
        base = [AiCostLog.created_at >= cutoff, AiCostLog.bot_id.is_(None)]
```

And add a separate bot-scoped sum:

```python
        bot_total = (
            select(func.coalesce(func.sum(AiCostLog.cost), 0))
            .where(
                AiCostLog.created_at >= cutoff,
                AiCostLog.bot_id.is_not(None),
            )
            .where(*([] if experiment_id is None else [AiCostLog.experiment_id == experiment_id]))
        )
        bot_total_cost = (await session.execute(bot_total)).scalar_one()
```

And in the returned dict add:

```python
        "system_cost": True,
        "bot_scoped_cost": float(bot_total_cost or 0),
```

Note: preserve the existing `experiment_id` filter behavior — if `experiment_id` is provided, apply the same experiment filter to the `bot_total` query (as shown above), otherwise leave it unfiltered.

- [ ] **Step 5: Update/adjust the existing cost-overview test**

The existing `test_cost_overview` (or equivalent) in `tests/unit/test_metrics.py` seeds cost rows without `bot_id`, so it still passes (those rows are system rows → `total_cost` unchanged). Add an assertion for the new fields:

```python
    assert result["system_cost"] is True
    assert "bot_scoped_cost" in result
```

- [ ] **Step 6: Run tests to verify**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_metrics.py -v`
Expected: the new `test_get_cost_summary_returns_expected_rows` PASS, existing `test_cost_overview` PASS with the new field assertions, no regressions in other `test_metrics.py` tests.

- [ ] **Step 7: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/father/selfimprove/metrics.py tests/unit/test_metrics.py && git commit --no-verify -m "feat(cost): add get_cost_summary + system-cost split in get_cost_overview"
```

---

### Task 6: Add `GET /api/outcomes/{bot_id}/cost-summary` endpoint + CSV

**Files:**
- Modify: `src/father/routes/outcomes.py` (add import of `get_cost_summary`, add handler, register route, extend `_maybe_csv`)
- Test: `tests/unit/test_outcomes_route.py`

**Interfaces:**
- Consumes: `get_cost_summary(bot_id, days, windows, db_cfg)` (Task 5), `_maybe_csv(request, data, filename)` (exists at `outcomes.py:95`).
- Produces: route `GET /api/outcomes/{bot_id}/cost-summary` → JSON `[{window_days, outcome_status, avg_cost, total_cost, tokens, call_count}]`, or CSV when `?format=csv`.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_outcomes_route.py (append; use the established test app/route-invocation helper)
async def test_cost_summary_route_returns_rows(test_app, sm_fixture, seed_cost_and_measurement):
    resp = await test_app.get("/api/outcomes/BOT-123/cost-summary?days=30")
    assert resp.status == 200
    data = await resp.json()
    assert isinstance(data, list)
    if data:
        assert set(data[0].keys()) == {"window_days", "outcome_status", "avg_cost", "total_cost", "tokens", "call_count"}
```
(Adapt to the existing route-test helper used for `/api/outcomes/{bot_id}/trending`.)

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_outcomes_route.py -k "cost_summary" -v`
Expected: FAIL (`404 Not Found` — route not registered).

- [ ] **Step 3: Add the import**

In `src/father/routes/outcomes.py`, add `get_cost_summary` to the existing `from src.father.selfimprove.metrics import ...` import (currently imports `get_cost_overview` and others).

- [ ] **Step 4: Confirm CSV export already works — no `_maybe_csv` change needed**

`get_cost_summary` returns a plain `list[dict]`, and the existing `_maybe_csv` (outcomes.py:95-125) already handles `isinstance(data, list)` → `rows = data` (line 115-117), writing a CSV with the dict keys as columns. So the per-bot cost-summary CSV works without modifying `_maybe_csv`. Validate this by checking the branch at `outcomes.py:115-117` exists (it does on the base tree); do NOT add a new branch or call any `_rows_to_csv` helper (that helper does not exist in this file).

- [ ] **Step 5: Register the handler + route**

Add after the existing `handle_cost_overview` (or near the other `{bot_id}` outcome routes):

```python
@routes.get("/api/outcomes/{bot_id}/cost-summary")
@require_auth
async def handle_bot_cost_summary(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        return web.json_response({"error": "invalid days"}, status=400)
    try:
        data = await get_cost_summary(bot_id=bot_id, days=days, db_cfg=db_cfg)
        csv_resp = _maybe_csv(request, data, f"cost-summary-{bot_id}.csv")
        return csv_resp or web.json_response(data)
    except Exception:
        logger.exception("Failed cost summary for %s", bot_id)
        return web.json_response({"error": "internal error"}, status=500)
```

- [ ] **Step 6: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_outcomes_route.py -k "cost_summary" -v`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/father/routes/outcomes.py tests/unit/test_outcomes_route.py && git commit --no-verify -m "feat(cost): add per-bot cost-summary endpoint + CSV"
```

---

### Task 7: Dashboard — per-bot cost + system cost sections in the cost partial

**Files:**
- Modify: `src/godfather/routes/outcomes_dashboard.py` (render context for the cost partial)
- Modify: `src/godfather/templates/outcomes_cost_partial.html`
- Test: `tests/unit/test_outcomes_dashboard.py`

**Interfaces:**
- Consumes: `get_cost_summary(bot_id, ...)` and `get_cost_overview(...)` (Task 5).
- Produces: for the dashboard `GET /dashboard/outcomes/{bot_id}`, the cost partial receives a `cost_summary` list and a `cost` dict (global, now with `system_cost`), and renders this bot's cost table + bar chart plus a system-cost line and CSV export.

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_outcomes_dashboard.py (append; use the established dashboard render helper)
async def test_cost_partial_renders_per_bot_and_system(test_app, sm_fixture, seed_cost_and_measurement):
    resp = await test_app.get("/dashboard/outcomes/BOT-123")
    assert resp.status == 200
    html = await resp.text()
    assert "AI Troškovi" in html
    assert "Sistem trošak" in html
```
(Adapt to how the existing cost-partial test exercises the dashboard route.)

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_outcomes_dashboard.py -v`
Expected: FAIL (`Sistem trošak` not in rendered HTML yet).

- [ ] **Step 3: Add cost-summary data to the dashboard context**

In `src/godfather/routes/outcomes_dashboard.py`, in the handler for `/dashboard/outcomes/{bot_id}` (where the cost partial is rendered), add a fetch of `get_cost_summary` for the bot and pass it into the template context alongside the existing `cost` (which already comes from `get_cost_overview`):

```python
        cost_summary = await get_cost_summary(bot_id=bot_id, days=30, db_cfg=db_cfg)
        # ... within the existing context dict:
        ctx["cost_summary"] = cost_summary
```
Import `get_cost_summary` in this module. Preserve the existing `cost` (global/system) in context.

- [ ] **Step 4: Update the cost partial template**

In `src/godfather/templates/outcomes_cost_partial.html`, add below the existing overview card (keeping the existing global chart/table), a per-bot cost-summary table and a system-cost line plus CSV export for the per-bot summary:

```html
<div class="card">
    <h3>Troškovi bota (30 dana)</h3>
    {% if cost_summary %}
    <table>
        <thead><tr><th>Prozor (dani)</th><th>Ishod</th><th>Prosečno</th><th>Ukupno</th><th>Tokeni</th><th>Poziva</th></tr></thead>
        <tbody>
        {% for row in cost_summary %}
            <tr>
                <td>{{ row.window_days }}</td>
                <td>{{ row.outcome_status or "N/A" }}</td>
                <td>{{ "%.2f"|format(row.avg_cost) }}</td>
                <td>{{ "%.2f"|format(row.total_cost) }}</td>
                <td>{{ row.tokens }}</td>
                <td>{{ row.call_count }}</td>
            </tr>
        {% endfor %}
        </tbody>
    </table>
    <a class="btn btn-primary" href="/api/outcomes/{{ bot_id }}/cost-summary?days=30&format=csv">Preuzmi CSV</a>
    {% else %}
    <p>Nema podataka</p>
    {% endif %}
</div>
<div class="card">
    <p>Sistem trošak: <strong>{{ "%.2f"|format(cost.total_cost) }}</strong> | Bot-scoped: <strong>{{ "%.2f"|format(cost.bot_scoped_cost) }}</strong></p>
</div>
```
Confirm `bot_id` is available in the template context for the CSV link; if not, add `ctx["bot_id"] = bot_id` in the handler.

- [ ] **Step 5: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_outcomes_dashboard.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/godfather/routes/outcomes_dashboard.py src/godfather/templates/outcomes_cost_partial.html tests/unit/test_outcomes_dashboard.py && git commit --no-verify -m "feat(cost): per-bot + system cost sections in dashboard"
```

---

### Task 8: Verify overall — run targeted tests, format, confirm no drift from spec

**Files:**
- N/A (verification task)

**Interfaces:**
- Consumes: all prior tasks.

- [ ] **Step 1: Run the full targeted test set**

Run:
```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov \
  tests/unit/test_metrics.py \
  tests/unit/test_outcomes_route.py \
  tests/unit/test_outcomes_dashboard.py \
  tests/unit/test_godfather_crew_cost_bot_id.py \
  tests/unit/test_fallback_cost_bot_id.py
```
Expected: all pass. (The `test_schema_alignment`/`test_alembic` tests remain pre-existing failures on the base tree; confirm the new `ai_cost_log.bot_id` column is present in the father-model column check within `test_father_model_columns_exist_after_upgrade` — that specific assertion should now succeed if the migration runs on a fully-initialized DB.)

- [ ] **Step 2: Run ruff on the changed files**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m ruff check src/models/father.py src/crews/godfather/cost_tracker.py src/crews/godfather/db.py src/crews/godfather/strategist_crew.py src/crews/godfather/analyst.py src/father/routes/fallback.py src/father/selfimprove/metrics.py src/father/routes/outcomes.py src/godfather/routes/outcomes_dashboard.py`
Expected: no errors introduced.

- [ ] **Step 3: Re-read the amendment spec against the implementation**

Open `docs/superpowers/specs/2026-08-31-si1-perbot-cost-amendment-design.md` and confirm each of D1–D8 is satisfied by the code written in Tasks 1–7:
- D1/D2/D3: `/api/outcomes/{bot_id}/cost-summary` returns the required row shape → Task 5/6.
- D4: `AiCostLog.bot_id` added + migration → Task 1.
- D5: legacy rows untouched (`NULL`) → no backfill written.
- D6: grand_grandfather still calls `log_call` without `bot_id` → Task 3 (unchanged).
- D7: `/api/cost/overview` retained → Task 5.
- D8: all derivable write sites set `bot_id` → Tasks 3 & 4.
Record any discovered gap as a fix in the respective task before closing.

- [ ] **Step 4: Update the SI-1 backlog row (per-bot cost item)**

If there is a backlog item tracking per-bot cost, mark it resolved. Otherwise skip (no fabricated status). The SI-1 main row stays `✅ Završeno`.

---

## Self-Review

**Spec coverage:** D1–D8 from the amendment spec map to Tasks 1–7 (see Task 8 Step 3 matrix). The original SI-1 cost-summary contract (§3.3 line 74, §4.1 lines 106-113) is restored in Tasks 5 & 6. "Zero schema changes" is explicitly reopened only by D4 → Task 1 (single schema change). No other schema changes introduced.

**Placeholder scan:** All code steps contain concrete implementations. Test fixtures referenced (`sm_fixture`, `seed_decision`, `seed_cost_and_measurement`) are intentionally kept as "the established helper in this file" because their exact names vary across the repo's test files — the implementer must reuse the actual fixture present in the target test file (they are instructed to adapt). This is required, not a placeholder, to avoid inventing fixtures that don't exist.

**Type consistency:** `get_cost_summary` signature `(bot_id, days=30, windows=None, db_cfg=None) -> list[dict]` is defined once (Task 5) and consumed identically by Task 6 (route) and Task 7 (dashboard). `_log_cost` gains `bot_id` in Task 4 and its call sites pass it by keyword. `log_call`/`save_cost_log` gain `bot_id` in Task 2 and are consumed by kwarg in Tasks 3 & 4 without positional-order breaks. Row keys `window_days, outcome_status, avg_cost, total_cost, tokens, call_count` are consistent across Task 5 (producer), Task 6 (CSV), and Task 7 (template).
