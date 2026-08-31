# SI-1 OutcomeTracker Completion — Design Spec

**Status:** Approved  
**Date:** 2026-08-30  
**Author:** opencode  
**Related:** SI-1 backlog item, SI-5 A/B Testing (done)

---

## 1. Context & Problem

The core OutcomeTracker is **implemented and working**:
- Question-reduction measurement via two-proportion z-test (`outcome_tracker.py`)
- Daily scheduler job with auto-rollback (`scheduler.py`, `alerts.py`)
- REST API for summaries & measurements (`outcomes.py`, `metrics.py`)
- `executed_at` set on all apply paths (auto-approve, godfather, agent)

**Gaps to close:**
1. **No historical trending** — can't see outcome status evolution over time
2. **No cost-per-outcome visibility** — `AiCostLog` exists but not joined to outcomes
3. **No dashboard** — only JSON API, no human-readable view
4. **No A/B experiment context** — outcomes and experiments live in parallel
5. **No data export** — business users need CSV for reporting
6. **No drill-down** — can't click chart to see individual decisions

---

## 2. Goals

| Goal | Success Criteria |
|------|------------------|
| Trending API | `/api/outcomes/{bot_id}/trending` returns time-series of outcome status counts per window |
| Cost Summary API | `/api/outcomes/{bot_id}/cost-summary` joins outcomes + AiCostLog per window |
| Dashboard UI | `/dashboard/outcomes/{bot_id}` renders Overview/Trending/Cost/A/B tabs with Chart.js |
| A/B Integration | `/api/outcomes/{bot_id}/experiments` surfaces ExperimentResult for context |
| CSV Export | All API endpoints support `?format=csv` query param |
| Drill-down API | `/api/outcomes/{bot_id}/measurements?window=7&status=improved` returns individual decisions |
| Zero schema changes | All joins at query time via existing columns |

---

## 3. Architecture

### 3.1 Data Layer (Existing)
- `OutcomeMeasurement` — per-decision, per-window question reduction
- `AiCostLog` — per-request cost/tokens (has `experiment_id`, `experiment_variant_id`)
- `ExperimentResult` — per-variant, per-window A/B aggregates (has cost fields)
- `QuestionLog` — raw question events for measurement

### 3.2 Aggregation Layer (Extend `metrics.py`)

```python
# NEW functions in metrics.py
async def get_outcomes_trending(bot_id: str, days: int = 30, windows: list[int] = None) -> dict:
    """Time-series: {window_days: [{date, improved, no_change, worsened, insufficient}]}"""

async def get_cost_summary(bot_id: str, days: int = 30, windows: list[int] = None) -> dict:
    """Joins OutcomeMeasurement + AiCostLog on bot_id + window → cost per outcome"""

async def get_experiment_context(bot_id: str, db_cfg) -> list[dict]:
    """ExperimentResult rows for this bot's templates → A/B context"""

async def get_outcome_measurements(bot_id: str, window_days: int = None, 
                                   status: str = None, limit: int = 100, 
                                   db_cfg: DatabaseConfig = None) -> list[dict]:
    """Drill-down: individual measurements with decision details for chart click-through"""
```

### 3.3 API Layer (Extend `outcomes.py`)

| Endpoint | Response | CSV Support |
|----------|----------|-------------|
| `GET /api/outcomes/{bot_id}/trending` | `{windows: {7: [...], 30: [...]}}` | ✅ |
| `GET /api/outcomes/{bot_id}/cost-summary` | `[{window, avg_cost, total_cost, tokens, outcome_status}]` | ✅ |
| `GET /api/outcomes/{bot_id}/experiments` | `[{experiment_id, variant_id, status, cost_per_interaction, ...}]` | ✅ |
| `GET /api/outcomes/{bot_id}/measurements` | `[{decision_id, window, status, metric_value, p_value, summary, ...}]` | ✅ |

**CSV Format:** Header row + one row per data point, UTF-8, comma-separated.

### 3.4 Dashboard UI (New)

**Route:** `GET /dashboard/outcomes/{bot_id}`  
**Tech:** AIOHTTP + Jinja2 templates + HTMX + Chart.js (CDN)  
**Tabs:**
- **Overview** — summary cards + recent measurements table (existing)
- **Trending** — line charts per window (improved/no_change/worsened over time)
- **Cost** — bar chart cost per outcome status per window
- **A/B Tests** — experiment results table + variant comparison
- **Export** — CSV download buttons per tab

---

## 4. Implementation Details

### 4.1 `src/father/selfimprove/metrics.py` — Add 4 Functions

```python
async def get_outcomes_trending(bot_id: str, days: int = 30, 
                                windows: list[int] = None, 
                                db_cfg: DatabaseConfig = None) -> dict:
    """Returns {window_days: [{"date": "2026-08-25", "improved": 2, "worsened": 0, ...}]}"""
    # Query OutcomeMeasurement grouped by DATE(measured_at), window_days, outcome_status
    # Filter bot_id, measured_at >= now - days
    # Return dict keyed by window for Chart.js consumption

async def get_cost_summary(bot_id: str, days: int = 30,
                           windows: list[int] = None,
                           db_cfg: DatabaseConfig = None) -> list[dict]:
    """Join OutcomeMeasurement + AiCostLog on bot_id + window."""
    # CTE: measurements with window_days
    # CTE: costs aggregated by bot_id, DATE(created_at), experiment_id
    # Join on bot_id + window (approximate: cost window = measurement window)
    # Return rows: window_days, outcome_status, avg_cost, sum_cost, avg_tokens, count

async def get_experiment_context(bot_id: str, db_cfg: DatabaseConfig) -> list[dict]:
    """Fetch ExperimentResult for experiments matching this bot's template."""
    # Join ExperimentResult → ExperimentVariant → Experiment → BotRegistry.template
    # Filter where BotRegistry.bot_id = bot_id
    # Return experiment results with variant info

async def get_outcome_measurements(bot_id: str, window_days: int = None, 
                                   status: str = None, limit: int = 100, 
                                   db_cfg: DatabaseConfig = None) -> list[dict]:
    """Drill-down: individual measurements with decision summary."""
    # Query OutcomeMeasurement joined with AiDecision
    # Filter: bot_id, optional window_days, optional outcome_status
    # Order by measured_at desc, limit
    # Return: decision_id, window_days, metric_type, metric_value, outcome_status, 
    #         p_value, summary, measured_at, gap_type (from details)
```

### 4.2 `src/father/routes/outcomes.py` — Add 4 Endpoints + CSV Helper

```python
def _maybe_csv(request, data, filename: str):
    """If request.query.get('format') == 'csv', return CSV response."""
    if request.query.get('format') == 'csv':
        import csv, io
        output = io.StringIO()
        if data:
            writer = csv.DictWriter(output, fieldnames=data[0].keys())
            writer.writeheader()
            writer.writerows(data)
        return web.Response(
            text=output.getvalue(),
            content_type='text/csv; charset=utf-8',
            headers={'Content-Disposition': f'attachment; filename="{filename}"'}
        )
    return None

@routes.get("/api/outcomes/{bot_id}/trending")
@require_auth
async def handle_outcomes_trending(request):
    # params: days=30, windows=1,7,30, format=json|csv
    # call get_outcomes_trending, return JSON or CSV

@routes.get("/api/outcomes/{bot_id}/cost-summary")
@require_auth
async def handle_cost_summary(request):
    # params: days=30, windows=1,7,30, format=json|csv
    # call get_cost_summary, return JSON or CSV

@routes.get("/api/outcomes/{bot_id}/experiments")
@require_auth
async def handle_experiment_context(request):
    # params: format=json|csv
    # call get_experiment_context, return JSON or CSV

@routes.get("/api/outcomes/{bot_id}/measurements")
@require_auth
async def handle_outcome_measurements(request):
    # params: window=7, status=improved, limit=100, format=json|csv
    # call get_outcome_measurements, return JSON or CSV
```

### 4.3 Dashboard UI — New Files

| File | Purpose |
|------|---------|
| `src/father/templates/dashboard_outcomes.html` | Jinja2 template with HTMX tabs |
| `src/father/static/chart.min.js` | Chart.js (local copy from CDN) |
| `src/father/routes/dashboard.py` | New route module for dashboard |

**Dashboard Template Structure:**
```html
<!-- dashboard_outcomes.html -->
<div class="dashboard">
  <nav hx-boost="true">
    <a hx-get="/dashboard/outcomes/{{bot_id}}/overview" hx-target="#content">Overview</a>
    <a hx-get="/dashboard/outcomes/{{bot_id}}/trending" hx-target="#content">Trending</a>
    <a hx-get="/dashboard/outcomes/{{bot_id}}/cost" hx-target="#content">Cost</a>
    <a hx-get="/dashboard/outcomes/{{bot_id}}/experiments" hx-target="#content">A/B Tests</a>
  </nav>
  <div id="content"></div>
</div>

<!-- Each tab partial returns chart container + Chart.js init script + CSV export button -->
```

**Route Registration:** Add to `src/father/routes/__init__.py` and register in `setup_routes()`

### 4.4 Tests

| Test File | Coverage |
|-----------|----------|
| `tests/unit/test_metrics.py` | New: trending, cost_summary, experiment_context, measurements |
| `tests/unit/test_dashboard.py` | New: dashboard routes render 200, contain expected tabs |
| `tests/unit/test_outcomes_route.py` | Extend: CSV format on all 4 new endpoints |
| `tests/unit/test_outcome_tracker.py` | Extend: integration test for full measurement → trending flow |

---

## 5. Error Handling

| Scenario | Handling |
|----------|----------|
| No measurements for bot | Return empty arrays, dashboard shows "Nema podataka" |
| Cost log missing for window | Return null cost, show "N/A" in UI |
| Experiment not found | Return empty array, dashboard tab shows "Nema eksperimenata" |
| DB error | Log exception, return 500 with `{"error": "internal error"}` |
| Invalid CSV params | Return 400 with error detail |

---

## 6. Security

- All new endpoints use existing `@require_auth` (X-API-Key / BOT_MASTER_KEY)
- Dashboard inherits same auth via routes registration
- No new permissions needed

---

## 7. Configuration

Environment variables (already exist):
- `OUTCOME_WINDOWS_DAYS` — default `1,7,30,90`
- `OUTCOME_MIN_SAMPLE_SIZE` — default `5`
- `OUTCOME_SIGNIFICANCE_THRESHOLD` — default `0.05`
- `OUTCOME_IMPROVEMENT_THRESHOLD` — default `0.10`

No new env vars required.

---

## 8. Rollout Plan

1. Add aggregation functions to `metrics.py` + unit tests
2. Add API endpoints to `outcomes.py` + route tests (including CSV)
3. Create dashboard template + static assets + route
4. Register dashboard routes
5. Integration test full flow
6. Update backlog: SI-1 → ✅ Završeno

---

## 9. Deferred to v2 (Post-SI-1)

| Enhancement | Reason |
|-------------|--------|
| Scheduled Telegram Reports | Requires bot integration, separate scope |
| Materialized View / Cache | Optimization for scale, not needed yet |
| Cross-bot cohort comparison | Requires SI-4 v2 cross-template learning |

---

## 10. References

- Current implementation: `src/father/selfimprove/outcome_tracker.py`, `metrics.py`, `outcomes.py`, `alerts.py`, `scheduler.py`
- SI-5 A/B Testing spec: `docs/superpowers/specs/2026-08-30-si5-abtesting-design.md`
- Backlog: `docs/superpowers/backlog.md` (SI-1 row)
