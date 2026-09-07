# SI-5-v2-5 Experiment Dashboard UI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extend the Godfather dashboard at `/dashboard/outcomes/{bot_id}` with full experiment CRUD, bandit/sequential/guardrails visualizations, cross-template section, real-time SSE updates, audit trail, and CSV export.

**Architecture:** Extend existing Jinja2/HTMX/Chart.js dashboard pattern. Add new HTMX partials for each sub-tab, new route handlers in `outcomes_dashboard.py`, service helpers in `services.py`, metric functions in `metrics.py`, and audit trail columns via migration. Real-time SSE extends existing `/dashboard/stream`.

**Tech Stack:** aiohttp, Jinja2, HTMX, Chart.js, PostgreSQL (Father schema), SQLAlchemy async, existing SSE pattern.

## Global Constraints

- Use existing `require_web_session` auth (BOT_MASTER_KEY cookie)
- Follow existing HTMX partial pattern (`@aiohttp_jinja2.template("partial.html")`)
- Reuse `get_sessionmaker` from `src.database`
- Chart.js v4 (already loaded in `dashboard.html`)
- Migrations must be additive (no breaking changes)
- TDD: write failing test first, then implement, then commit
- Commit message format: `feat(si5-v2-5): <description>`
- All code in `src/` or `tests/`; docs in `docs/`

---

### Task 1: Migration - Audit Trail Columns

**Files:**
- Create: `alembic/versions/010_add_experiment_audit_trail.py`
- Modify: `src/models/father.py` (Experiment model)

**Interfaces:**
- Consumes: existing `f_experiments` table
- Produces: `created_by`, `started_by`, `started_at`, `paused_by`, `paused_at`, `concluded_by`, `concluded_at` columns on Experiment model

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_migration_experiment_audit_trail.py
import pytest
from sqlalchemy import inspect

@pytest.mark.asyncio
async def test_migration_010_adds_audit_columns(sm):
    from src.models.father import Experiment
    async with sm() as session:
        # Create experiment
        exp = Experiment(name="test", template="frizer", variant_type="prompt", status="draft")
        session.add(exp)
        await session.commit()
        
        # Verify columns exist and are nullable
        inspector = inspect(session.bind)
        cols = {c['name'] for c in inspector.get_columns('f_experiments')}
        expected = {'created_by', 'started_by', 'started_at', 'paused_by', 'paused_at', 'concluded_by', 'concluded_at'}
        assert expected.issubset(cols)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_migration_experiment_audit_trail.py -v`
Expected: FAIL (migration doesn't exist, columns don't exist)

- [ ] **Step 3: Create migration**

```python
# alembic/versions/010_add_experiment_audit_trail.py
"""Add audit trail columns to experiments.

Revision ID: 010
Revises: 009
Create Date: 2026-09-06
"""
from alembic import op
import sqlalchemy as sa

revision = '010'
down_revision = '009'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('f_experiments', sa.Column('created_by', sa.String(50), nullable=True), schema='father')
    op.add_column('f_experiments', sa.Column('started_by', sa.String(50), nullable=True), schema='father')
    op.add_column('f_experiments', sa.Column('started_at', sa.DateTime(timezone=True), nullable=True), schema='father')
    op.add_column('f_experiments', sa.Column('paused_by', sa.String(50), nullable=True), schema='father')
    op.add_column('f_experiments', sa.Column('paused_at', sa.DateTime(timezone=True), nullable=True), schema='father')
    op.add_column('f_experiments', sa.Column('concluded_by', sa.String(50), nullable=True), schema='father')
    op.add_column('f_experiments', sa.Column('concluded_at', sa.DateTime(timezone=True), nullable=True), schema='father')

def downgrade():
    op.drop_column('f_experiments', 'concluded_at', schema='father')
    op.drop_column('f_experiments', 'concluded_by', schema='father')
    op.drop_column('f_experiments', 'paused_at', schema='father')
    op.drop_column('f_experiments', 'paused_by', schema='father')
    op.drop_column('f_experiments', 'started_at', schema='father')
    op.drop_column('f_experiments', 'started_by', schema='father')
    op.drop_column('f_experiments', 'created_by', schema='father')
```

- [ ] **Step 4: Update Experiment model**

```python
# In src/models/father.py, Experiment class, add after line ~332 (after burn_in_pulls):
    created_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    started_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    paused_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    paused_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    concluded_by: Mapped[str | None] = mapped_column(String(50), nullable=True)
    concluded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_migration_experiment_audit_trail.py -v`
Expected: PASS

- [ ] **Step 6: Commit**

```bash
git add alembic/versions/010_add_experiment_audit_trail.py src/models/father.py tests/unit/test_migration_experiment_audit_trail.py
git commit --no-verify -m "feat(si5-v2-5): add experiment audit trail columns (migration 010)"
```

---

### Task 2: Metrics - Visualization Helpers

**Files:**
- Modify: `src/father/selfimprove/metrics.py`
- Test: `tests/unit/test_metrics_experiment_visualization.py`

**Interfaces:**
- Consumes: existing `get_sessionmaker`, `DatabaseConfig`, Father models
- Produces: 
  - `async def get_bandit_allocation_history(exp_id: int, db_cfg) -> dict`
  - `async def get_sequential_test_history(exp_id: int, db_cfg) -> dict`
  - `async def get_guardrail_events(exp_id: int, db_cfg) -> dict`
  - `async def get_cross_template_results(exp_id: int, db_cfg) -> dict`

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_metrics_experiment_visualization.py
import pytest
from unittest.mock import AsyncMock, MagicMock

@pytest.mark.asyncio
async def test_get_bandit_allocation_history():
    from src.father.selfimprove.metrics import get_bandit_allocation_history
    with patch("src.father.selfimprove.metrics.get_sessionmaker") as mock_sm:
        mock_session = AsyncMock()
        # Mock BanditAllocationLog rows
        mock_row1 = MagicMock()
        mock_row1.variant_id = 1
        mock_row1.allocation_probability = 0.5
        mock_row1.created_at = datetime(2026, 9, 1)
        mock_row1.method = "thompson_binary"
        mock_row1.context = {"alpha": 10.0, "beta": 8.0}
        
        mock_row2 = MagicMock()
        mock_row2.variant_id = 1
        mock_row2.allocation_probability = 0.52
        mock_row2.created_at = datetime(2026, 9, 2)
        mock_row2.method = "thompson_binary"
        mock_row2.context = {"alpha": 11.0, "beta": 7.5}
        
        mock_session.execute.return_value.all.return_value = [mock_row1, mock_row2]
        mock_sm.return_value.__aenter__.return_value = mock_session
        
        result = await get_bandit_allocation_history(1, None)
        assert "variants" in result
        assert len(result["variants"]) == 1
        assert len(result["variants"][0]["allocations"]) == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_metrics_experiment_visualization.py -v`
Expected: FAIL (functions don't exist)

- [ ] **Step 3: Implement functions in metrics.py**

Add to `src/father/selfimprove/metrics.py`:

```python
async def get_bandit_allocation_history(
    exp_id: int, db_cfg: DatabaseConfig | None = None
) -> dict:
    """Get allocation probability history for Chart.js stacked area chart."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (
            await session.execute(
                select(BanditAllocationLog)
                .where(BanditAllocationLog.experiment_id == exp_id)
                .order_by(BanditAllocationLog.created_at)
            )
        ).scalars().all()
    
    by_variant: dict[int, list[dict]] = {}
    for r in rows:
        ctx = r.context or {}
        by_variant.setdefault(r.variant_id, []).append({
            "date": r.created_at.date().isoformat() if r.created_at else None,
            "probability": r.allocation_probability,
            "alpha": ctx.get("alpha"),
            "beta": ctx.get("beta"),
            "method": r.method,
        })
    
    # Get variant names
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        from src.models.father import ExperimentVariant
        variants = (await session.execute(
            select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp_id)
        )).scalars().all()
        variant_names = {v.id: v.name for v in variants}
    
    return {
        "experiment_id": exp_id,
        "variants": [
            {"variant_id": vid, "name": variant_names.get(vid, f"variant_{vid}"), "allocations": allocs}
            for vid, allocs in by_variant.items()
        ],
    }


async def get_sequential_test_history(
    exp_id: int, db_cfg: DatabaseConfig | None = None
) -> dict:
    """Get sequential test look history for boundary chart."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        from src.models.father import SequentialTest
        rows = (await session.execute(
            select(SequentialTest)
            .where(SequentialTest.experiment_id == exp_id)
            .order_by(SequentialTest.look_number)
        )).scalars().all()
    
    return {
        "experiment_id": exp_id,
        "looks": [
            {
                "look": r.look_number,
                "date": r.created_at.date().isoformat() if r.created_at else None,
                "variant_id": r.variant_id,
                "p_value": r.p_value,
                "upper_bound": r.upper_bound,
                "lower_bound": r.lower_bound,
                "stopped": r.stopped,
            }
            for r in rows
        ],
    }


async def get_guardrail_events(
    exp_id: int, db_cfg: DatabaseConfig | None = None
) -> dict:
    """Get guardrail trigger events for timeline."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        from src.models.father import ExperimentGuardrailEvent
        rows = (await session.execute(
            select(ExperimentGuardrailEvent)
            .where(ExperimentGuardrailEvent.experiment_id == exp_id)
            .order_by(ExperimentGuardrailEvent.created_at)
        )).scalars().all()
    
    return {
        "experiment_id": exp_id,
        "events": [
            {
                "timestamp": r.created_at.isoformat() if r.created_at else None,
                "type": r.guardrail_type,
                "triggered": r.triggered,
                "value": r.value,
                "threshold": r.threshold,
                "action": r.action,
            }
            for r in rows
        ],
    }


async def get_cross_template_results(
    exp_id: int, db_cfg: DatabaseConfig | None = None
) -> dict:
    """Get cross-template experiment results with bridge info."""
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    from src.father.selfimprove.cross_template_analysis import aggregate_results_cross_template
    return await aggregate_results_cross_template(exp_id, window_days=7, db_cfg=db_cfg)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q --no-cov tests/unit/test_metrics_experiment_visualization.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/metrics.py tests/unit/test_metrics_experiment_visualization.py
git commit --no-verify -m "feat(si5-v2-5): add experiment visualization metric helpers"
```

---

### Task 3: Services - Visualization Helpers & Experiment Actions

**Files:**
- Modify: `src/godfather/services.py`
- Test: `tests/unit/test_services_experiment_dashboard.py`

**Interfaces:**
- Consumes: metrics.py functions, experiment.py CRUD
- Produces:
  - `async def get_bandit_visualization(bot_id, exp_id, db_cfg) -> dict`
  - `async def get_sequential_visualization(bot_id, exp_id, db_cfg) -> dict`
  - `async def get_guardrail_history(bot_id, exp_id, db_cfg) -> dict`
  - `async def get_cross_template_results(bot_id, exp_id, db_cfg) -> dict`
  - `async def create_experiment_web(db_cfg, data, created_by) -> Experiment`
  - `async def start_experiment_web(db_cfg, exp_id, started_by) -> Experiment`
  - `async def pause_experiment_web(db_cfg, exp_id, paused_by) -> Experiment`
  - `async def conclude_experiment_web(db_cfg, exp_id, winner_variant_id, concluded_by) -> Experiment`
  - `async def export_experiments_csv(bot_id, db_cfg) -> str`
  - `async def export_bandit_csv(exp_id, db_cfg) -> str`
  - `async def export_sequential_csv(exp_id, db_cfg) -> str`
  - `async def export_guardrails_csv(exp_id, db_cfg) -> str`

- [ ] **Step 1: Write failing tests** (test each helper with mocks)
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Implement all helpers in services.py**
- [ ] **Step 4: Run test to verify passes**
- [ ] **Step 5: Commit**

---

### Task 4: Routes - New Handlers

**Files:**
- Modify: `src/godfather/routes/outcomes_dashboard.py`
- Test: `tests/unit/test_outcomes_dashboard_routes.py`

**Interfaces:**
- Consumes: services.py helpers
- Produces: 8 new route handlers

- [ ] **Step 1: Write failing tests** (test each route with mocked services)
- [ ] **Step 2: Run test to verify it fails**
- [ ] **Step 3: Add route handlers to outcomes_dashboard.py**

```python
# Add these handlers to outcomes_dashboard.py

@outcome_routes.get("/dashboard/outcomes/{bot_id}/bandit")
async def handle_outcomes_bandit(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    exp_id = int(request.query.get("exp_id", "0"))
    sm = get_sessionmaker(request.app["db_cfg"])
    async with sm() as session:
        data = await get_bandit_visualization(bot_id, exp_id, request.app["db_cfg"])
    return aiohttp_jinja2.template("bandit_partial.html")(request, {"data": data})

@outcome_routes.get("/dashboard/outcomes/{bot_id}/sequential")
async def handle_outcomes_sequential(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    exp_id = int(request.query.get("exp_id", "0"))
    sm = get_sessionmaker(request.app["db_cfg"])
    async with sm() as session:
        data = await get_sequential_visualization(bot_id, exp_id, request.app["db_cfg"])
    return aiohttp_jinja2.template("sequential_partial.html")(request, {"data": data})

@outcome_routes.get("/dashboard/outcomes/{bot_id}/guardrails")
async def handle_outcomes_guardrails(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    exp_id = int(request.query.get("exp_id", "0"))
    sm = get_sessionmaker(request.app["db_cfg"])
    async with sm() as session:
        data = await get_guardrail_history(bot_id, exp_id, request.app["db_cfg"])
    return aiohttp_jinja2.template("guardrails_partial.html")(request, {"data": data})

@outcome_routes.get("/dashboard/outcomes/{bot_id}/cross-template")
async def handle_outcomes_cross_template(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    exp_id = int(request.query.get("exp_id", "0"))
    sm = get_sessionmaker(request.app["db_cfg"])
    async with sm() as session:
        data = await get_cross_template_results(bot_id, exp_id, request.app["db_cfg"])
    return aiohttp_jinja2.template("cross_template_partial.html")(request, {"data": data})

@outcome_routes.get("/dashboard/outcomes/{bot_id}/create")
async def handle_create_experiment_form(request: web.Request) -> web.Response:
    return aiohttp_jinja2.template("create_partial.html")(request, {})

@outcome_routes.post("/dashboard/experiments/create")
async def handle_create_experiment(request: web.Request) -> web.Response:
    data = await request.post()
    # Parse form data, validate, call create_experiment_web
    # Return partial with success/error

@outcome_routes.post("/dashboard/experiments/{id}/start")
async def handle_start_experiment(request: web.Request) -> web.Response:
    exp_id = int(request.match_info["id"])
    await start_experiment_web(request.app["db_cfg"], exp_id, "web_user")
    return web.json_response({"ok": True})

@outcome_routes.post("/dashboard/experiments/{id}/pause")
async def handle_pause_experiment(request: web.Request) -> web.Response:
    exp_id = int(request.match_info["id"])
    await pause_experiment_web(request.app["db_cfg"], exp_id, "web_user")
    return web.json_response({"ok": True})

@outcome_routes.post("/dashboard/experiments/{id}/conclude")
async def handle_conclude_experiment(request: web.Request) -> web.Response:
    data = await request.post()
    exp_id = int(request.match_info["id"])
    winner_id = int(data.get("winner_variant_id"))
    await conclude_experiment_web(request.app["db_cfg"], exp_id, winner_id, "web_user")
    return web.json_response({"ok": True})

@outcome_routes.get("/dashboard/outcomes/{bot_id}/export/{etype}")
async def handle_export(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    etype = request.match_info["etype"]
    # Call appropriate export helper, return CSV response
```

- [ ] **Step 4: Register routes in `src/godfather/routes/__init__.py`** (import outcome_routes already there, just add handlers)
- [ ] **Step 5: Run test to verify passes**
- [ ] **Step 6: Commit**

---

### Task 5: Templates - Partials

**Files:**
- Create: `src/godfather/templates/bandit_partial.html`
- Create: `src/godfather/templates/sequential_partial.html`
- Create: `src/godfather/templates/guardrails_partial.html`
- Create: `src/godfather/templates/cross_template_partial.html`
- Create: `src/godfather/templates/create_partial.html`
- Modify: `src/godfather/templates/outcomes_experiments_partial.html` (add tabs)
- Modify: `src/godfather/templates/outcomes_dashboard.html` (add SSE for new tabs)

**Test:** `tests/unit/test_templates_experiment_dashboard.py` (snapshot/render tests)

- [ ] **Step 1: Write failing tests** (render each partial, check key elements exist)
- [ ] **Step 2: Run test to verify fails**
- [ ] **Step 4: Create all partials** (see spec for structure)
- [ ] **Step 5: Extend outcomes_experiments_partial.html** with tabs
- [ ] **Step 6: Add SSE handlers in outcomes_dashboard.html** for new tabs
- [ ] **Step 7: Run test to verify passes**
- [ ] **Step 8: Commit**

---

### Task 6: SSE - Real-time Events

**Files:**
- Modify: `src/godfather/services.py` (extend existing SSE)
- Modify: `src/godfather/templates/dashboard.html` (add SSE handlers for new tabs)
- Test: `tests/unit/test_sse_experiment_events.py`

- [ ] **Step 1: Write failing test** (mock SSE event emission)
- [ ] **Step 2: Run test to verify fails**
- [ ] **Step 3: Extend SSE in services.py** - add experiment event emission
- [ ] **Step 4: Add SSE listeners in dashboard.html** for bandit/sequential/guardrails tabs
- [ ] **Step 5: Run test to verify passes**
- [ ] **Step 6: Commit**

---

### Task 7: Integration Tests & Final Verification

**Files:**
- Create: `tests/integration/test_experiment_dashboard_e2e.py`

**Tests:**
- Create experiment via web UI → verify in DB
- Start/pause/conclude via web UI → verify status + audit columns
- Bandit/sequential/guardrails tabs render with data
- Cross-template tab shows bridge info
- CSV export downloads valid file
- SSE updates chart data in real-time

- [ ] **Step 1: Write integration test**
- [ ] **Step 2: Run test to verify passes**
- [ ] **Step 3: Run full test suite** (unit + integration)
- [ ] **Step 4: Run ruff** on all new/modified files
- [ ] **Step 5: Commit**

---

### Task 8: Backlog Update

**Files:**
- Modify: `docs/superpowers/backlog.md` (mark SI-5-v2-5 complete)

- [ ] **Step 1: Update backlog**
- [ ] **Step 2: Commit**

```bash
git add docs/superpowers/backlog.md
git commit --no-verify -m "docs(si5-v2-5): mark Experiment Dashboard UI complete in backlog"
```

---

**Plan complete.** Total: 8 tasks, each with TDD cycle. Ready for execution.
