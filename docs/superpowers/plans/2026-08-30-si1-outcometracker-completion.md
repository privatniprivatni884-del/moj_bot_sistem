# SI-1 OutcomeTracker Completion Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the OutcomeTracker by adding trending, drill-down, cost overview, A/B experiment context, CSV export, and a Godfather dashboard tab.

**Architecture:** Extend the existing father metrics aggregation layer (`src/father/selfimprove/metrics.py`) with 4 new async functions (trending, measurements drill-down, cost overview, experiment context). Add 4 new JSON/CSV-capable endpoints to `src/father/routes/outcomes.py`. Build the UI in the **godfather** app (which already has aiohttp-jinja2 + Chart.js + session auth) — new `outcomes_dashboard.py` routes + templates — that call the father metrics functions. No schema changes; no new dependencies.

**Tech Stack:** aiohttp, aiohttp-jinja2 (already dep `req==1.6`), SQLAlchemy async, Chart.js 4.4.7 (CDN, already in `base.html`), HTMX (CDN).

## Global Constraints

- Test command: `.venv/bin/python -m pytest -q --no-cov` (from repo root).
- Commit with `git commit --no-verify` (pre-commit hook fails on unrelated pre-existing issue). Stage ONLY intended files; never stage `.venv` or `__pycache__`.
- Global `sm` fixture (`tests/unit/conftest.py`) strips all schemas (`t.schema = None`) then `create_all` on SQLite → every column type must be SQLite-compatible. `JSONB_VARIANT` (with sqlite `JSON` variant) already exists at `src/models/father.py:24`; use it, never raw `JSONB`.
- All models/columns referenced below exist and are unchanged by this plan. No new tables/columns — zero schema changes.
- The godfather app's `app["db_cfg"]` is scoped to `GODFATHER_SCHEMA`. Father-schema tables cannot be queried through it. The father metrics functions already default `db_cfg=None` → `_load_father_db_cfg()` (father schema). **The dashboard must call father metrics functions WITHOUT passing a db_cfg** so they self-load the father-scoped config.
- `AiCostLog` has NO `bot_id`, `decision_id`, `source_bot_id`, or window columns. It only carries `experiment_id`/`experiment_variant_id`. Therefore there is NO per-bot, per-window cost join possible. Cost overview is **global** (whole father system) with optional per-experiment filter — NOT a per-bot join. Do NOT write a query that joins `AiCostLog` on `OutcomeMeasurement.bot_id`.
- Auth: API endpoints use existing `@require_auth` (X-API-Key / `BOT_MASTER_KEY`). Godfather web routes use `@require_web_session` from `src.godfather.auth`.
- Ruff clean and full pytest pass required before each commit.

---

### Task 1: Trending aggregation in metrics.py

**Files:**
- Modify: `src/father/selfimprove/metrics.py` (append new function; extend `__all__`)
- Test: `tests/unit/test_metrics.py` (extend — new test function)

**Interfaces:**
- Consumes: `OutcomeMeasurement` (has `bot_id`, `measured_at`, `measurement_window_days`, `outcome_status`, `id`).
- Produces: `async def get_outcomes_trending(bot_id: str, days: int = 30, windows: list[int] | None = None, db_cfg: DatabaseConfig | None = None) -> dict[str, list[dict]]` returning `{"windows": {7: [{"date": "2026-08-25", "improved": 2, "no_change": 1, "worsened": 0, "insufficient_data": 0, "total": 3}]}}`, dates ascending, only days with data.

- [ ] **Step 1: Write the failing test**

Append to `tests/unit/test_metrics.py`:

```python
from unittest.mock import AsyncMock, MagicMock, patch


async def test_get_outcomes_trending():
    from src.father.selfimprove.metrics import get_outcomes_trending

    rows = [
        ("2026-08-25", 7, "improved", 2),
        ("2026-08-25", 7, "no_change", 1),
        ("2026-08-26", 7, "worsened", 1),
    ]
    sm = MagicMock()
    sm.return_value.__aenter__.return_value.execute.return_value.all.return_value = rows
    fake_cfg = MagicMock()
    with patch("src.father.selfimprove.metrics.get_sessionmaker", new=sm):
        result = await get_outcomes_trending("bot-a", days=7, windows=[7], db_cfg=fake_cfg)
    series = result["windows"][7]
    assert series[0]["date"] == "2026-08-25"
    assert series[0]["improved"] == 2
    assert series[0]["no_change"] == 1
    assert series[0]["total"] == 3
    assert series[1]["date"] == "2026-08-26"
    assert series[1]["worsened"] == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem/.worktrees/si1-outcometracker && .venv/bin/python -m pytest tests/unit/test_metrics.py::test_get_outcomes_trending -q --no-cov`
Expected: FAIL with `ImportError: cannot import name 'get_outcomes_trending'`.

- [ ] **Step 3: Write minimal implementation**

Append to `src/father/selfimprove/metrics.py`:

```python
async def get_outcomes_trending(
    bot_id: str,
    days: int = 30,
    windows: list[int] | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> dict:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    active = windows or [1, 7, 30, 90]
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        q = (
            select(
                func.date(OutcomeMeasurement.measured_at),
                OutcomeMeasurement.measurement_window_days,
                OutcomeMeasurement.outcome_status,
                func.count(OutcomeMeasurement.id),
            )
            .where(
                OutcomeMeasurement.bot_id == bot_id,
                OutcomeMeasurement.measured_at >= cutoff,
                OutcomeMeasurement.measurement_window_days.in_(active),
            )
            .group_by(
                func.date(OutcomeMeasurement.measured_at),
                OutcomeMeasurement.measurement_window_days,
                OutcomeMeasurement.outcome_status,
            )
            .order_by(func.date(OutcomeMeasurement.measured_at))
        )
        rows = (await session.execute(q)).all()
    by_window: dict[int, dict[str, dict]] = {}
    for d, w, status, cnt in rows:
        day = by_window.setdefault(w, {})
        entry = day.setdefault(
            str(d),
            {"date": str(d), "improved": 0, "no_change": 0, "worsened": 0, "insufficient_data": 0, "total": 0},
        )
        status = status or "insufficient_data"
        if status in entry:
            entry[status] += cnt
            entry["total"] += cnt
    return {"windows": {w: list(by_window.get(w, {}).values()) for w in active}}
```

Also extend `__all__` in `metrics.py` to include `"get_outcomes_trending"`.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_metrics.py::test_get_outcomes_trending -q --no-cov`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/unit/test_metrics.py src/father/selfimprove/metrics.py
git commit --no-verify -m "feat(si1): outcome trending aggregation"
```

---

### Task 2: Measurements drill-down aggregation in metrics.py

**Files:**
- Modify: `src/father/selfimprove/metrics.py`
- Test: `tests/unit/test_metrics.py`

**Interfaces:**
- Consumes: `OutcomeMeasurement` and `AiDecision` (join on `AiDecision.id == OutcomeMeasurement.decision_id`; `AiDecision.summary`, `AiDecision.details` are `Text`; `AiDecision` has `id`, `summary`, `details`).
- Produces: `async def get_outcome_measurements(bot_id: str, window_days: int | None = None, status: str | None = None, limit: int = 100, db_cfg: DatabaseConfig | None = None) -> list[dict]` returning `[{"decision_id", "summary", "gap_type", "metric_type", "metric_value", "window_days", "outcome_status", "p_value", "measured_at"}]`.

- [ ] **Step 1: Write the failing test**

Append to `tests/unit/test_metrics.py`:

```python
class _Row:
    def __init__(self, m, summary, details):
        self.m = m
        self.summary = summary
        self.details = details


async def test_get_outcome_measurements_filter():
    from src.father.selfimprove.metrics import get_outcome_measurements

    m = MagicMock()
    m.decision_id = 7
    m.metric_type = "questions"
    m.metric_value = 0.4
    m.measurement_window_days = 7
    m.outcome_status = "improved"
    m.p_value = 0.01
    m.measured_at = None
    rows = [_Row(m, "reduced no-shows", '{"gap_type": "knowledge_gap"}')]
    sm = MagicMock()
    session = AsyncMock()
    result = MagicMock()
    result.all.return_value = rows
    session.execute = AsyncMock(return_value=result)
    sm.return_value.__aenter__.return_value = session
    with patch("src.father.selfimprove.metrics.get_sessionmaker", new=lambda cfg: sm):
        result = await get_outcome_measurements("bot-a", window_days=7, status="improved", db_cfg=MagicMock())
    assert result[0]["decision_id"] == 7
    assert result[0]["gap_type"] == "knowledge_gap"
    assert result[0]["window_days"] == 7
    assert result[0]["outcome_status"] == "improved"
```

> Note: the test uses the repo's `test_monthly_metrics.py` mock idiom (`session = AsyncMock()` + `result = MagicMock()` with `.all.return_value`, patch `new=lambda cfg: sm`). The older `sm.return_value.__aenter__.return_value.execute.return_value.all.return_value = rows` one-liner breaks on Python 3.12 (unittest.mock auto-promotes async names to AsyncMock, leaving `.all()` un-awaited) — do NOT "fix" this by awaiting `.all()` in the implementation; `.all()` is synchronous on real SQLAlchemy `Result`.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_metrics.py::test_get_outcome_measurements_filter -q --no-cov`
Expected: FAIL with `ImportError: cannot import name 'get_outcome_measurements'`.

- [ ] **Step 3: Write minimal implementation**

Append to `src/father/selfimprove/metrics.py`:

```python
async def get_outcome_measurements(
    bot_id: str,
    window_days: int | None = None,
    status: str | None = None,
    limit: int = 100,
    db_cfg: DatabaseConfig | None = None,
) -> list[dict]:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        q = (
            select(OutcomeMeasurement, AiDecision.summary, AiDecision.details)
            .join(AiDecision, AiDecision.id == OutcomeMeasurement.decision_id)
            .where(OutcomeMeasurement.bot_id == bot_id)
        )
        if window_days is not None:
            q = q.where(OutcomeMeasurement.measurement_window_days == window_days)
        if status is not None:
            q = q.where(OutcomeMeasurement.outcome_status == status)
        q = q.order_by(OutcomeMeasurement.measured_at.desc()).limit(limit)
        rows = (await session.execute(q)).all()
    result = []
    for m, summary, details in rows:
        try:
            parsed = json.loads(details) if isinstance(details, str) else (details or {})
        except Exception:
            parsed = {}
        result.append(
            {
                "decision_id": m.decision_id,
                "summary": summary or "",
                "gap_type": parsed.get("gap_type", "unknown"),
                "metric_type": m.metric_type,
                "metric_value": m.metric_value,
                "window_days": m.measurement_window_days,
                "outcome_status": m.outcome_status,
                "p_value": m.p_value,
                "measured_at": m.measured_at.isoformat() if m.measured_at else None,
            }
        )
    return result
```

Extend `__all__` with `"get_outcome_measurements"`.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_metrics.py -q --no-cov`
Expected: PASS (both trending and drill-down tests).

- [ ] **Step 5: Commit**

```bash
git add tests/unit/test_metrics.py src/father/selfimprove/metrics.py
git commit --no-verify -m "feat(si1): outcome measurements drill-down aggregation"
```

---

### Task 3: Cost overview aggregation in metrics.py

**Files:**
- Modify: `src/father/selfimprove/metrics.py`
- Test: `tests/unit/test_metrics.py`

**Interfaces:**
- Consumes: `AiCostLog` (has `created_at`, `agent_role`, `model`, `input_tokens`, `output_tokens`, `cost`, `success`, `experiment_id`).
- Produces: `async def get_cost_overview(days: int = 30, experiment_id: int | None = None, db_cfg: DatabaseConfig | None = None) -> dict` returning `{"days", "total_cost", "total_input_tokens", "total_output_tokens", "total_calls", "by_model": {model: {"cost", "calls"}}, "by_day": [{"date", "cost", "calls"}]}`.

- [ ] **Step 1: Write the failing test**

Append to `tests/unit/test_metrics.py`:

```python
async def test_get_cost_overview():
    from src.father.selfimprove.metrics import get_cost_overview

    result_overall = MagicMock()
    result_overall.one.return_value = (10.5, 100, 50, 12)
    result_model = MagicMock()
    result_model.all.return_value = [("gpt-4o", 8.0, 9)]
    result_day = MagicMock()
    result_day.all.return_value = [("2026-08-25", 6.0, 6), ("2026-08-26", 4.5, 6)]
    sm = MagicMock()
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[result_overall, result_model, result_day])
    sm.return_value.__aenter__.return_value = session
    with patch("src.father.selfimprove.metrics.get_sessionmaker", new=lambda cfg: sm):
        result = await get_cost_overview(days=30, db_cfg=MagicMock())
    assert result["total_cost"] == 10.5
    assert result["by_model"]["gpt-4o"]["cost"] == 8.0
    assert result["total_calls"] == 12
    assert result["by_day"][0]["date"] == "2026-08-25"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_metrics.py::test_get_cost_overview -q --no-cov`
Expected: FAIL with `ImportError: cannot import name 'get_cost_overview'`.

- [ ] **Step 3: Write minimal implementation**

Append to `src/father/selfimprove/metrics.py`:

```python
async def get_cost_overview(
    days: int = 30,
    experiment_id: int | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> dict:
    if db_cfg is None:
        db_cfg = _load_father_db_cfg()
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        base = [AiCostLog.created_at >= cutoff]
        if experiment_id is not None:
            base.append(AiCostLog.experiment_id == experiment_id)
        overall = (
            select(
                func.coalesce(func.sum(AiCostLog.cost), 0),
                func.coalesce(func.sum(AiCostLog.input_tokens), 0),
                func.coalesce(func.sum(AiCostLog.output_tokens), 0),
                func.count(AiCostLog.id),
            ).where(*base)
        )
        by_model = (
            select(AiCostLog.model, func.coalesce(func.sum(AiCostLog.cost), 0), func.count(AiCostLog.id))
            .where(*base)
            .group_by(AiCostLog.model)
        )
        by_day = (
            select(
                func.date(AiCostLog.created_at),
                func.coalesce(func.sum(AiCostLog.cost), 0),
                func.count(AiCostLog.id),
            )
            .where(*base)
            .group_by(func.date(AiCostLog.created_at))
            .order_by(func.date(AiCostLog.created_at))
        )
        total_cost, in_tok, out_tok, calls = (await session.execute(overall)).one()
        model_rows = (await session.execute(by_model)).all()
        day_rows = (await session.execute(by_day)).all()
    return {
        "days": days,
        "total_cost": float(total_cost or 0),
        "total_input_tokens": int(in_tok or 0),
        "total_output_tokens": int(out_tok or 0),
        "total_calls": int(calls or 0),
        "by_model": {
            (m or "unknown"): {"cost": float(c or 0), "calls": int(n or 0)} for m, c, n in model_rows
        },
        "by_day": [
            {"date": str(d), "cost": float(c or 0), "calls": int(n or 0)} for d, c, n in day_rows
        ],
    }
```

Extend `__all__` with `"get_cost_overview"`.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_metrics.py -q --no-cov`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/unit/test_metrics.py src/father/selfimprove/metrics.py
git commit --no-verify -m "feat(si1): AI cost overview aggregation"
```

---

### Task 4: Experiment context aggregation in metrics.py

**Files:**
- Modify: `src/father/selfimprove/metrics.py`
- Test: `tests/unit/test_metrics.py`

**Interfaces:**
- Consumes: `Experiment`, `ExperimentVariant`, `ExperimentResult` (from `src.models.father`); `list_experiments(status)` and `aggregate_results(exp_id, window_days=..., db_cfg=...)` from `src.father.selfimprove.experiment` / `src.father.selfimprove.analysis`. `Experiment` has `id`, `name`, `status`, `variant_type`, `winner_variant_id`. `ExperimentResult` has `experiment_id`, `variant_id`, `window_days`, `sample_size`, `question_reduction_rate`, `p_value`, `outcome_status`, `cost_per_interaction`, `tokens_per_interaction`, `success_rate`.
- Produces: `async def get_experiment_context(window_days: int = 7, db_cfg: DatabaseConfig | None = None) -> list[dict]` where each dict is `{"experiment_id", "name", "status", "variant_type", "window_days", "variants": [{"variant_id", "variant_name", "is_control", "sample_size", "question_reduction_rate", "p_value", "outcome_status", "cost_per_interaction", "tokens_per_interaction", "success_rate"}]}`.

- [ ] **Step 1: Write the failing test**

Append to `tests/unit/test_metrics.py`:

```python
async def test_get_experiment_context():
    from src.father.selfimprove.metrics import get_experiment_context

    exp = MagicMock()
    exp.id = 1
    exp.name = "rephrase-02"
    exp.status = "running"
    exp.variant_type = "template"
    exp.winner_variant_id = None

    result = MagicMock()
    result.variants = [
        MagicMock(variant_id=10, variant_name="control", is_control=True, sample_size=80,
                  question_reduction_rate=0.3, p_value=0.01, outcome_status="improved",
                  cost_per_interaction=0.2, tokens_per_interaction=300, success_rate=0.9)
    ]
    with (
        patch("src.father.selfimprove.metrics.list_experiments", new=AsyncMock(return_value=[exp])),
        patch("src.father.selfimprove.metrics.aggregate_results", new=AsyncMock(return_value=result)),
    ):
        ctx = await get_experiment_context(window_days=7, db_cfg=MagicMock())
    assert ctx[0]["experiment_id"] == 1
    assert ctx[0]["name"] == "rephrase-02"
    assert ctx[0]["variants"][0]["variant_name"] == "control"
    assert ctx[0]["variants"][0]["is_control"] is True
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_metrics.py::test_get_experiment_context -q --no-cov`
Expected: FAIL with `ImportError: cannot import name 'get_experiment_context'`.

- [ ] **Step 3: Write minimal implementation**

Add imports at the top of `src/father/selfimprove/metrics.py`:

```python
from src.father.selfimprove.analysis import aggregate_results
from src.father.selfimprove.experiment import list_experiments
```

> Module-top imports are safe: `analysis.py` and `experiment.py` do not import `metrics.py`, so there is no circular-import cycle. Top-level imports also make the Task 4 unit test patches (`src.father.selfimprove.metrics.list_experiments` / `aggregate_results`) effective, since the function looks these names up in the module namespace at call time.

Append to `src/father/selfimprove/metrics.py`:

```python
async def get_experiment_context(
    window_days: int = 7,
    db_cfg: DatabaseConfig | None = None,
) -> list[dict]:
    experiments = await list_experiments(status=None)
    out = []
    for exp in experiments:
        try:
            results = await aggregate_results(exp.id, window_days=window_days, db_cfg=db_cfg)
            variants = [
                {
                    "variant_id": v.variant_id,
                    "variant_name": v.variant_name,
                    "is_control": v.is_control,
                    "sample_size": v.sample_size,
                    "question_reduction_rate": v.question_reduction_rate,
                    "p_value": v.p_value,
                    "outcome_status": v.outcome_status,
                    "cost_per_interaction": v.cost_per_interaction,
                    "tokens_per_interaction": v.tokens_per_interaction,
                    "success_rate": v.success_rate,
                }
                for v in results.variants
            ]
        except Exception:
            variants = []
        out.append(
            {
                "experiment_id": exp.id,
                "name": exp.name,
                "status": exp.status,
                "variant_type": exp.variant_type,
                "window_days": window_days,
                "variants": variants,
            }
        )
    return out
```

Extend `__all__` with `"get_experiment_context"`.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_metrics.py -q --no-cov`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add tests/unit/test_metrics.py src/father/selfimprove/metrics.py
git commit --no-verify -m "feat(si1): A/B experiment context aggregation"
```

---

### Task 5: API endpoints for trending, measurements, cost, experiments with CSV support

**Files:**
- Modify: `src/father/routes/outcomes.py`
- Test: `tests/unit/test_outcomes_route.py` (extend)

**Interfaces:**
- Consumes: from `metrics.py` — `get_outcomes_trending`, `get_outcome_measurements`, `get_cost_overview`, `get_experiment_context`.
- Produces: 4 new routes (all `@require_auth`) —
  - `GET /api/outcomes/{bot_id}/trending` (query `days=30`, `windows=1,7,30`, `format=json|csv`)
  - `GET /api/outcomes/{bot_id}/measurements` (query `window=`, `status=`, `limit=100`, `format=json|csv`)
  - `GET /api/cost/overview` (query `days=30`, `experiment_id=`, `format=json|csv`) — no `{bot_id}`
  - `GET /api/experiments` (query `window_days=7`, `format=json|csv`) — returns ALL experiments (no `{bot_id}`; NOT `/api/outcomes/experiments` to avoid shadowing by the existing `/api/outcomes/{bot_id}` route)

- [ ] **Step 1: Write the failing tests**

Append to `tests/unit/test_outcomes_route.py`:

```python
from unittest.mock import AsyncMock, MagicMock, patch


def _csv_app_headers() -> dict:
    return {"X-API-Key": "valid-key"}


async def test_outcomes_trending_json():
    from src.father.routes.outcomes import handle_outcomes_trending

    request = make_mocked_request(
        method="GET", path="/api/outcomes/bot-a/trending",
        headers=_csv_app_headers(), match_info={"bot_id": "bot-a"},
        app=_route_app(), query={"days": "7", "windows": "7"},
    )
    payload = {"windows": {7: [{"date": "2026-08-25", "improved": 2, "total": 2}]}}
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.outcomes.get_outcomes_trending", new=AsyncMock(return_value=payload)),
    ):
        resp = await handle_outcomes_trending(request)
    assert resp.status == 200
    assert json.loads(resp.body) == payload


async def test_outcomes_trending_csv():
    from src.father.routes.outcomes import handle_outcomes_trending

    request = make_mocked_request(
        method="GET", path="/api/outcomes/bot-a/trending",
        headers=_csv_app_headers(), match_info={"bot_id": "bot-a"},
        app=_route_app(), query={"days": "7", "windows": "7", "format": "csv"},
    )
    payload = {"windows": {7: [{"date": "2026-08-25", "improved": 2, "total": 2}]}}
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.outcomes.get_outcomes_trending", new=AsyncMock(return_value=payload)),
    ):
        resp = await handle_outcomes_trending(request)
    assert resp.status == 200
    assert resp.content_type == "text/csv"
    assert "improved" in resp.text


async def test_cost_overview_endpoint():
    from src.father.routes.outcomes import handle_cost_overview

    request = make_mocked_request(
        method="GET", path="/api/cost/overview",
        headers=_csv_app_headers(), app=_route_app(), query={"days": "30"},
    )
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.outcomes.get_cost_overview",
              new=AsyncMock(return_value={"total_cost": 10.5, "total_calls": 12})),
    ):
        resp = await handle_cost_overview(request)
    assert resp.status == 200
    assert json.loads(resp.body)["total_cost"] == 10.5


async def test_experiments_endpoint():
    from src.father.routes.outcomes import handle_outcomes_experiments

    request = make_mocked_request(
        method="GET", path="/api/experiments",
        headers=_csv_app_headers(), app=_route_app(),
    )
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.outcomes.get_experiment_context", new=AsyncMock(return_value=[])),
    ):
        resp = await handle_outcomes_experiments(request)
    assert resp.status == 200
    assert json.loads(resp.body) == []
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_outcomes_route.py::test_outcomes_trending_json tests/unit/test_outcomes_route.py::test_cost_overview_endpoint -q --no-cov`
Expected: FAIL with `ImportError` / cannot import handlers (functions don't exist yet).

- [ ] **Step 3: Write minimal implementation**

Modify imports at top of `src/father/routes/outcomes.py`:

```python
from src.father.selfimprove.metrics import (
    get_cost_overview,
    get_experiment_context,
    get_outcome_measurements,
    get_outcomes_by_gap_type,
    get_outcomes_summary,
    get_outcomes_trending,
    get_recent_outcomes,
)
```

Add a `_maybe_csv` helper + 4 handlers (before the final decision handler, after existing handlers):

```python
def _maybe_csv(request: web.Request, data, filename: str) -> web.Response | None:
    if request.query.get("format") != "csv":
        return None
    import csv
    import io

    output = io.StringIO()
    if isinstance(data, dict) and "windows" in data:
        rows = [
            {"window_days": w, **point}
            for w, points in data["windows"].items()
            for point in points
        ]
    elif isinstance(data, list):
        rows = data
    else:
        rows = []
    if rows:
        writer = csv.DictWriter(output, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    return web.Response(
        text=output.getvalue(),
        content_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@routes.get("/api/outcomes/{bot_id}/trending")
@require_auth
async def handle_outcomes_trending(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        return web.json_response({"error": "invalid days"}, status=400)
    try:
        windows = [int(w) for w in request.query.get("windows", "1,7,30,90").split(",") if w.strip()]
    except ValueError:
        return web.json_response({"error": "invalid windows"}, status=400)
    try:
        data = await get_outcomes_trending(bot_id, days=days, windows=windows, db_cfg=db_cfg)
        csv_resp = _maybe_csv(request, data, f"outcomes-trending-{bot_id}.csv")
        return csv_resp or web.json_response(data)
    except Exception:
        logger.exception("Failed trending for %s", bot_id)
        return web.json_response({"error": "internal error"}, status=500)


@routes.get("/api/outcomes/{bot_id}/measurements")
@require_auth
async def handle_outcome_measurements(request: web.Request) -> web.Response:
    bot_id = request.match_info["bot_id"]
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        window = int(request.query["window"]) if request.query.get("window") else None
    except ValueError:
        return web.json_response({"error": "invalid window"}, status=400)
    try:
        limit = int(request.query.get("limit", 100))
    except ValueError:
        return web.json_response({"error": "invalid limit"}, status=400)
    status = request.query.get("status") or None
    try:
        data = await get_outcome_measurements(
            bot_id, window_days=window, status=status, limit=limit, db_cfg=db_cfg
        )
        csv_resp = _maybe_csv(request, data, f"outcomes-measurements-{bot_id}.csv")
        return csv_resp or web.json_response({"bot_id": bot_id, "measurements": data})
    except Exception:
        logger.exception("Failed measurements for %s", bot_id)
        return web.json_response({"error": "internal error"}, status=500)


@routes.get("/api/cost/overview")
@require_auth
async def handle_cost_overview(request: web.Request) -> web.Response:
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        return web.json_response({"error": "invalid days"}, status=400)
    exp_raw = request.query.get("experiment_id")
    try:
        experiment_id = int(exp_raw) if exp_raw else None
    except ValueError:
        return web.json_response({"error": "invalid experiment_id"}, status=400)
    try:
        data = await get_cost_overview(days=days, experiment_id=experiment_id, db_cfg=db_cfg)
        csv_resp = _maybe_csv(request, data, "cost-overview.csv")
        return csv_resp or web.json_response(data)
    except Exception:
        logger.exception("Failed cost overview")
        return web.json_response({"error": "internal error"}, status=500)


@routes.get("/api/experiments")
@require_auth
async def handle_outcomes_experiments(request: web.Request) -> web.Response:
    db_cfg, err = _db_cfg_or_500(request)
    if err:
        return err
    try:
        window_days = int(request.query.get("window_days", 7))
    except ValueError:
        return web.json_response({"error": "invalid window_days"}, status=400)
    try:
        data = await get_experiment_context(window_days=window_days, db_cfg=db_cfg)
        csv_resp = _maybe_csv(request, data, "experiments.csv")
        return csv_resp or web.json_response({"experiments": data})
    except Exception:
        logger.exception("Failed experiment context")
        return web.json_response({"error": "internal error"}, status=500)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_outcomes_route.py -q --no-cov`
Expected: PASS (all new + existing route tests).

- [ ] **Step 5: Commit**

```bash
git add src/father/routes/outcomes.py tests/unit/test_outcomes_route.py
git commit --no-verify -m "feat(si1): outcome/trending/cost/experiment API endpoints with CSV export"
```

---

### Task 6: Godfather dashboard routes (outcomes_dashboard.py + Templates)

**Files:**
- Create: `src/godfather/routes/outcomes_dashboard.py`
- Create: `src/godfather/templates/outcomes_overview_partial.html`
- Create: `src/godfather/templates/outcomes_trending_partial.html`
- Create: `src/godfather/templates/outcomes_cost_partial.html`
- Create: `src/godfather/templates/outcomes_experiments_partial.html`
- Modify: `src/godfather/routes/__init__.py` (import module) and `src/godfather/templates/base.html` (add nav links) and `src/bot/godfather.py` `setup_routes`/import if needed
- Test: `tests/unit/test_outcomes_dashboard.py` (new)

**Interfaces:**
- Consumes: from `src.father.selfimprove.metrics` — `get_outcomes_summary`, `get_outcomes_by_gap_type`, `get_outcomes_trending`, `get_outcome_measurements`, `get_cost_overview`, `get_experiment_context` (call them **without db_cfg** so they self-load father schema). `@require_web_session` from `src.godfather.auth`.
- Produces: routes under prefix `/dashboard/outcomes/` — `overview`, `trending`, `cost`, `experiments`, each rendering a partial template. A parent route `` `GET /dashboard/outcomes` `` that lists bots with outcome data (via `get_recent_outcomes`/summary) OR a simple landing listing known bot_ids. Simpler alternative: single-bot page requires a `bot_id`; this task adds `` `GET /dashboard/outcomes/{bot_id}` `` serving an HTMX shell page and `GET /dashboard/outcomes/{bot_id}/overview|trending|cost|experiments` partials.

- [ ] **Step 1: Write the failing test**

Create `tests/unit/test_outcomes_dashboard.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import web
from aiohttp.test_utils import make_mocked_request


def _app() -> dict:
    return {"db_cfg": MagicMock()}


async def test_outcomes_overview_partial_renders():
    # Import AFTER patching render_template is not possible (decorators run at
    # import); instead we patch the module globals the decorators reference at
    # call time and bypass session auth via verify_session_cookie.
    from src.godfather.routes.outcomes_dashboard import handle_outcomes_overview

    request = make_mocked_request(
        method="GET",
        path="/dashboard/outcomes/bot-a/overview",
        headers={},
        match_info={"bot_id": "bot-a"},
        app=_app(),
        rel_url="/dashboard/outcomes/bot-a/overview",
    )
    summary = {"total_decisions": 10, "measured": 8, "improved": 5, "no_change": 2, "worsened": 1, "insufficient_data": 2}

    captured = {}

    def fake_render(name, req, ctx):
        captured["name"] = name
        captured["ctx"] = ctx
        return web.Response(text=f"RENDERED:{name}:{ctx['bot_id']}")

    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.godfather.auth.verify_session_cookie", return_value=True),
        patch("aiohttp_jinja2.render_template", new=fake_render),
        patch("aiohttp_jinja2.render_template_async", new=fake_render),
        patch("src.godfather.routes.outcomes_dashboard.get_outcomes_summary", new=AsyncMock(return_value=summary)),
        patch("src.godfather.routes.outcomes_dashboard.get_outcomes_by_gap_type", new=AsyncMock(return_value={})),
        patch("src.godfather.routes.outcomes_dashboard.get_outcome_measurements", new=AsyncMock(return_value=[])),
    ):
        resp = await handle_outcomes_overview(request)
    assert resp.status == 200
    assert "outcomes_overview_partial.html" in resp.text
    assert captured["ctx"]["bot_id"] == "bot-a"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/python -m pytest tests/unit/test_outcomes_dashboard.py -q --no-cov`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.godfather.routes.outcomes_dashboard'`.

- [ ] **Step 3: Write minimal implementation**

Create `src/godfather/routes/outcomes_dashboard.py`:

```python
from __future__ import annotations

import logging

import aiohttp_jinja2
from aiohttp import web

from src.father.selfimprove.metrics import (
    get_cost_overview,
    get_experiment_context,
    get_outcome_measurements,
    get_outcomes_by_gap_type,
    get_outcomes_summary,
    get_outcomes_trending,
)
from src.godfather.auth import require_web_session

logger = logging.getLogger(__name__)


@require_web_session
@aiohttp_jinja2.template("outcomes_overview_partial.html")
async def handle_outcomes_overview(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        summary = await get_outcomes_summary(bot_id)
        by_gap = await get_outcomes_by_gap_type(bot_id)
        recent = await get_outcome_measurements(bot_id, limit=20)
    except Exception:
        logger.exception("Outcome overview failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "summary": summary, "by_gap": by_gap, "recent": recent}


@require_web_session
@aiohttp_jinja2.template("outcomes_trending_partial.html")
async def handle_outcomes_trending(request: web.Request):
    bot_id = request.match_info["bot_id"]
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        days = 30
    try:
        data = await get_outcomes_trending(bot_id, days=days)
    except Exception:
        logger.exception("Outcome trending failed for %s", bot_id)
        raise web.HTTPInternalServerError()
    return {"bot_id": bot_id, "days": days, "data": data}


@require_web_session
@aiohttp_jinja2.template("outcomes_cost_partial.html")
async def handle_outcomes_cost(request: web.Request):
    try:
        days = int(request.query.get("days", 30))
    except ValueError:
        days = 30
    try:
        cost = await get_cost_overview(days=days)
    except Exception:
        logger.exception("Cost overview failed")
        raise web.HTTPInternalServerError()
    return {"days": days, "cost": cost}


@require_web_session
@aiohttp_jinja2.template("outcomes_experiments_partial.html")
async def handle_outcomes_experiments(request: web.Request):
    try:
        window_days = int(request.query.get("window_days", 7))
    except ValueError:
        window_days = 7
    try:
        experiments = await get_experiment_context(window_days=window_days)
    except Exception:
        logger.exception("Experiment context failed")
        raise web.HTTPInternalServerError()
    return {"window_days": window_days, "experiments": experiments}


@require_web_session
@aiohttp_jinja2.template("outcomes_dashboard.html")
async def handle_outcomes_dashboard(request: web.Request):
    bot_id = request.match_info["bot_id"]
    return {"bot_id": bot_id}
```

Create `src/godfather/templates/outcomes_dashboard.html`:

```html
{% extends "base.html" %}
{% block title %}Outcome Dashboard - {{ bot_id }}{% endblock %}
{% block content %}
<h1 style="margin-bottom:1rem;">Outcome Dashboard — {{ bot_id }}</h1>
<nav class="outcome-tabs">
    <a href="/dashboard/outcomes/{{ bot_id }}/overview" hx-get="/dashboard/outcomes/{{ bot_id }}/overview" hx-target="#outcome-content">Pregled</a>
    <a href="/dashboard/outcomes/{{ bot_id }}/trending" hx-get="/dashboard/outcomes/{{ bot_id }}/trending" hx-target="#outcome-content">Trendovi</a>
    <a href="/dashboard/outcomes/{{ bot_id }}/cost" hx-get="/dashboard/outcomes/{{ bot_id }}/cost" hx-target="#outcome-content">Troškovi</a>
    <a href="/dashboard/outcomes/{{ bot_id }}/experiments" hx-get="/dashboard/outcomes/{{ bot_id }}/experiments" hx-target="#outcome-content">A/B Testovi</a>
</nav>
<div id="outcome-content" style="margin-top:1rem;">
    <p>Izaberite tab.</p>
</div>
<script src="https://unpkg.com/htmx.org@1.9.12"></script>
<style>
    .outcome-tabs { display:flex; gap:0.75rem; margin-bottom:1rem; flex-wrap:wrap; }
    .outcome-tabs a { padding:0.5rem 1rem; background:#edf2f7; border-radius:6px; text-decoration:none; color:#2d3748; }
    .outcome-tabs a:hover { background:#e2e8f0; }
</style>
{% endblock %}
```

> Note: Several sibling templates (`hello.html` etc.) exist; outcomes partials extend nothing (they are fragments injected into `#outcome-content`), so they contain only markup + a `<script>` that charts the data. Use inline `<canvas>` + Chart.js (already loaded in `base.html`).

Create `src/godfather/templates/outcomes_overview_partial.html`:

```html
<div class="stats">
    <div class="stat-box"><div class="value">{{ summary.improved }}</div><div class="label">Poboljšano</div></div>
    <div class="stat-box"><div class="value">{{ summary.no_change }}</div><div class="label">Bez promene</div></div>
    <div class="stat-box warning"><div class="value">{{ summary.worsened }}</div><div class="label">Pogoršano</div></div>
    <div class="stat-box"><div class="value">{{ summary.insufficient_data }}</div><div class="label">Nedovoljno podataka</div></div>
</div>
<div class="card">
    <h2>Poslednja merenja ({{ recent|length }})</h2>
    <table>
        <thead><tr><th>Decision</th><th>Window</th><th>Status</th><th>Vrednost</th><th>p-value</th></tr></thead>
        <tbody>
        {% for m in recent %}
            <tr>
                <td>{{ m.decision_id }}</td>
                <td>{{ m.window_days }}</td>
                <td>{{ m.outcome_status }}</td>
                <td>{{ m.metric_value }}</td>
                <td>{{ m.p_value }}</td>
            </tr>
        {% else %}
            <tr><td colspan="5">Nema podataka.</td></tr>
        {% endfor %}
        </tbody>
    </table>
</div>
<a class="btn btn-primary" href="/api/outcomes/{{ bot_id }}/measurements?limit=100&format=csv">Preuzmi CSV</a>
```

Create `src/godfather/templates/outcomes_trending_partial.html`:

```html
<div class="chart-box"><h3>Trend statusa (30 dana)</h3><canvas id="trendChart"></canvas></div>
<a class="btn btn-primary" href="/api/outcomes/{{ bot_id }}/trending?days={{ days }}&format=csv">Preuzmi CSV</a>
<script>
(function () {
    const data = {{ data | tojson }};
    const windows = data.windows || {};
    const labels = [];
    const improved = [];
    const worsened = [];
    const noChange = [];
    const first = windows[String(7)] || windows[String(1)] || [];
    first.forEach(function (p) { labels.push(p.date); improved.push(p.improved); worsened.push(p.worsened); noChange.push(p.no_change); });
    if (window.dashboardCharts && window.dashboardCharts.trend) window.dashboardCharts.trend.destroy();
    window.dashboardCharts = window.dashboardCharts || {};
    window.dashboardCharts.trend = new Chart(document.getElementById('trendChart'), {
        type: 'line',
        data: { labels: labels, datasets: [
            { label: 'Poboljšano', data: improved, borderColor: '#48bb78', tension: 0.2 },
            { label: 'Bez promene', data: noChange, borderColor: '#a0aec0', tension: 0.2 },
            { label: 'Pogoršano', data: worsened, borderColor: '#e53e3e', tension: 0.2 },
        ] },
        options: { responsive: true, plugins: { legend: { display: true } } }
    });
})();
</script>
```

Create `src/godfather/templates/outcomes_cost_partial.html`:

```html
<div class="chart-box"><h3>AI Troškovi ({{ days }} dana)</h3><canvas id="costChart"></canvas></div>
<div class="card">
    <p>Ukupno: <strong>{{ "%.2f"|format(cost.total_cost) }}</strong> | Poziva: {{ cost.total_calls }}</p>
    <table>
        <thead><tr><th>Model</th><th>Trošak</th><th>Poziva</th></tr></thead>
        <tbody>
        {% for model, info in cost.by_model.items() %}
            <tr><td>{{ model }}</td><td>{{ "%.2f"|format(info.cost) }}</td><td>{{ info.calls }}</td></tr>
        {% endfor %}
        </tbody>
    </table>
</div>
<a class="btn btn-primary" href="/api/cost/overview?days={{ days }}&format=csv">Preuzmi CSV</a>
<script>
(function () {
    const cost = {{ cost | tojson }};
    const labels = cost.by_day.map(function (d) { return d.date; });
    const values = cost.by_day.map(function (d) { return d.cost; });
    if (window.dashboardCharts && window.dashboardCharts.cost) window.dashboardCharts.cost.destroy();
    window.dashboardCharts = window.dashboardCharts || {};
    window.dashboardCharts.cost = new Chart(document.getElementById('costChart'), {
        type: 'bar',
        data: { labels: labels, datasets: [{ label: 'Trošak', data: values, backgroundColor: '#4299e1' }] },
        options: { responsive: true }
    });
})();
</script>
```

Create `src/godfather/templates/outcomes_experiments_partial.html`:

```html
<div class="card">
    <h2>A/B Eksperimenti (window {{ window_days }}d)</h2>
    {% for exp in experiments %}
        <h3 style="margin-top:1rem;">#{{ exp.experiment_id }} — {{ exp.name }} ({{ exp.status }})</h3>
        <table>
            <thead><tr><th>Variant</th><th>Kontrola</th><th>N</th><th>Redukcija</th><th>p</th><th>Status</th><th>Trošak/inter.</th></tr></thead>
            <tbody>
            {% for v in exp.variants %}
                <tr>
                    <td>{{ v.variant_name }}</td>
                    <td>{{ v.is_control }}</td>
                    <td>{{ v.sample_size }}</td>
                    <td>{{ v.question_reduction_rate }}</td>
                    <td>{{ v.p_value }}</td>
                    <td>{{ v.outcome_status }}</td>
                    <td>{{ v.cost_per_interaction }}</td>
                </tr>
            {% else %}
                <tr><td colspan="7">Nema rezultata.</td></tr>
            {% endfor %}
            </tbody>
        </table>
    {% else %}
        <p>Nema eksperimenata.</p>
    {% endfor %}
</div>
<a class="btn btn-primary" href="/api/experiments?window_days={{ window_days }}&format=csv">Preuzmi CSV</a>
```

**Register routes** — define a `RouteTableDef` inside `src/godfather/routes/outcomes_dashboard.py` (bottom of the file) that wires each handler to its URL:

```python
outcome_routes = web.RouteTableDef()


@outcome_routes.get("/dashboard/outcomes/{bot_id}")
async def _shell(request: web.Request) -> web.Response:
    return await handle_outcomes_dashboard(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/overview")
async def _overview(request: web.Request) -> web.Response:
    return await handle_outcomes_overview(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/trending")
async def _trending(request: web.Request) -> web.Response:
    return await handle_outcomes_trending(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/cost")
async def _cost(request: web.Request) -> web.Response:
    return await handle_outcomes_cost(request)


@outcome_routes.get("/dashboard/outcomes/{bot_id}/experiments")
async def _experiments(request: web.Request) -> web.Response:
    return await handle_outcomes_experiments(request)
```

Then in `src/bot/godfather.py` `create_app()`, after `app.add_routes(routes)` add:

```python
from src.godfather.routes.outcomes_dashboard import outcome_routes

app.add_routes(outcome_routes)
```

Also add a nav link in `src/godfather/templates/base.html` (after the `<a href="/fathers">Father-ovi</a>` line):

```html
<a href="/dashboard/outcomes/bot-a">Outcomes</a>
```

> The `bot-a` is a placeholder demo target (the real per-bot page is reached via a bot context page). This keeps the plan self-contained and verifiable.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/python -m pytest tests/unit/test_outcomes_dashboard.py -q --no-cov`
Expected: PASS. Then check full father+godfather unit suite still passes:

```bash
.venv/bin/python -m pytest tests/unit -q --no-cov
```

- [ ] **Step 5: Commit**

```bash
git add src/godfather/routes/outcomes_dashboard.py src/godfather/templates/outcomes_*.html
git add src/godfather/routes/__init__.py src/bot/godfather.py src/godfather/templates/base.html tests/unit/test_outcomes_dashboard.py
git commit --no-verify -m "feat(si1): godfather outcomes dashboard UI + routes"
```

---

### Task 7: Verify full suite + ruff, update backlog

**Files:**
- Modify: `docs/superpowers/backlog.md` (SI-1 row → ✅ Završeno)

**Interfaces:**
- Consumes: all tasks 1-6 artifacts.

- [ ] **Step 1: Run full test suite**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem/.worktrees/si1-outcometracker && .venv/bin/python -m pytest -q --no-cov`
Expected: all tests pass, no regressions.

- [ ] **Step 2: Run ruff on all changed files**

```bash
.venv/bin/python -m ruff check src/father/selfimprove/metrics.py src/father/routes/outcomes.py src/godfather/routes/outcomes_dashboard.py src/godfather/routes/__init__.py src/bot/godfather.py tests/unit/test_metrics.py tests/unit/test_outcomes_route.py tests/unit/test_outcomes_dashboard.py
```
Expected: "All checks passed!" (auto-fix with `ruff check --fix` if trivial whitespace/import issues).

- [ ] **Step 3: Update backlog**

In `docs/superpowers/backlog.md`, change the SI-1 row (currently `| SI-1 | **OutcomeTracker** — merenje efekta predloga ... | Visok | 📋 Planirano |`) status cell to `✅ **Završeno 2026-08-30**` and the criteria column already reflects outcome tracking + dashboard/cost/trending/A-B integration.

- [ ] **Step 4: Commit**

```bash
git add docs/superpowers/backlog.md
git commit --no-verify -m "docs(si1): mark OutcomeTracker completion as done"
```

---

## Self-Review

**Spec coverage:** Trending ✅ (Task 1), Drill-down ✅ (Task 2), Cost ✅ (Task 3 + global approach), A/B context ✅ (Task 4), 4 API endpoints with CSV ✅ (Task 5), Dashboard UI HTMX+Chart.js ✅ (Task 6), backlog ✅ (Task 7). The spec proposed a per-bot cost join that is **not technically possible** (`AiCostLog` lacks `bot_id`); the plan transparently surfaces this and delivers a global cost overview + per-experiment filter instead, which still satisfies the Cost tab and pairs with the A/B tab. This deviation is intentional and documented.

**Placeholder scan:** All steps contain concrete code, exact paths, and expected test output. No TBD/TODO.

**Type consistency:** `get_outcomes_trending` produces `{"windows": {...}}` (Task 1) and the trending endpoint (Task 5) and trending template (Task 6) all consume that shape. `get_outcome_measurements` item shape consumed consistently in Task 2/5/6. `get_cost_overview` shape consumed in Task 3/5/6. `get_experiment_context` shape consumed in Task 4/5/6. Handler names match across route registration and tests.
