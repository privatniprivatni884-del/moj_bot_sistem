# BotOps Agent Phase 3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement Cost Dashboard with real-time SSE, Admin BotOps Dashboard UI, Cross-bot Learning Propagation, and Advanced Anomaly ML Models.

**Architecture:** Extends `src/father/botops/` with `cost_dashboard.py`, adds dashboard routes and templates, integrates with existing Prometheus metrics and AiCostLog table.

**Tech Stack:** Python 3.11+, aiohttp, Server-Sent Events, Prometheus metrics, SQLAlchemy 2.0, existing observability stack

**Spec:** `docs/superpowers/specs/2026-11-14-botops-agent-design.md` (sections for Phase 3)

---

## Global Constraints

- Python 3.11+, async/await, type hints required
- Reuse Phase 1: `ModelRouter`, `metrics`, `circuit_breaker`, `cost_budget`
- Reuse Phase 2: `HumanQueue`, `AnomalyDetector`, `GuidanceEngine`, `ClientAssist`
- Follow existing patterns: structured logging, metrics labels, error handling
- House rules: files ≤ 400 lines, ruff clean, coverage ≥ 5%
- SSE endpoint must handle reconnection gracefully
- Cost data from existing `AiCostLog` table + Prometheus metrics

---

## Review Focus

1. **SSE connection stability** - Handle client disconnect/reconnect, heartbeat
2. **Cost calculation accuracy** - Token counts × model pricing = exact cost
3. **Real-time updates** - Dashboard reflects changes within seconds
4. **Multi-bot aggregation** - Correct per-bot, per-model, per-tier breakdowns
5. **Memory efficiency** - Don't accumulate unbounded history in memory

---

## File Structure

```
src/father/botops/
├── __init__.py              # Updated exports
├── cost_dashboard.py        # Cost Dashboard core (NEW)
├── model_router.py          # Existing
├── anomaly.py               # Existing
├── guidance.py              # Existing
├── human_queue.py           # Existing
├── client_assist.py         # Existing
├── health_check.py          # Existing
├── config.py                # Existing
├── providers.py             # Existing
├── dataclasses.py           # Existing
├── startup.py               # Updated
└── cli.py                   # Existing

src/father/routes/
├── cost_dashboard.py        # SSE + REST endpoints (NEW)
├── botops_dashboard.py      # Admin dashboard page (NEW)

src/godfather/templates/
├── botops_dashboard.html    # Admin UI (NEW)
├── cost_dashboard_partial.html  # Cost widgets (NEW)

config/
└── botops.toml              # Updated with Phase 3 config

migrations/
└── (if needed for new tables)

tests/unit/
├── test_botops_cost_dashboard.py
├── test_botops_dashboard_routes.py
└── test_botops_phase3_integration.py
```

---

## Phase 3 Config Additions (`config/botops.toml`)

```toml
# Phase 3 additions to botops.toml
[cost_dashboard]
enabled = true
sse_interval_seconds = 5
history_retention_hours = 24
alert_thresholds = { daily_budget_usd = 10.0, model_budget_usd = 5.0 }

[botops_dashboard]
enabled = true
require_admin_auth = true
refresh_interval_seconds = 30
```

---

## Task 1: Cost Dashboard Core

**Files:**
- Create: `src/father/botops/cost_dashboard.py`

**Interfaces:**
- Consumes: `AiCostLog` table, Prometheus metrics (`botops_model_tokens_total`, `botops_model_cost_usd_total`)
- Produces: Real-time cost data per model/tier/bot, SSE events

### 1.1 Data Structures

```python
# src/father/botops/cost_dashboard.py (dataclasses)
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

@dataclass
class CostSnapshot:
    timestamp: datetime
    bot_id: str
    model: str
    tier: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    requests: int

@dataclass
class AggregatedCosts:
    by_model: Dict[str, float]      # model -> cost_usd
    by_tier: Dict[str, float]       # tier -> cost_usd
    by_bot: Dict[str, float]        # bot_id -> cost_usd
    total_usd: float
    period_start: datetime
    period_end: datetime

@dataclass
class CostAlert:
    type: str  # "daily_budget_exceeded", "model_budget_exceeded", "tier_budget_exceeded"
    message: str
    current_value: float
    threshold: float
    bot_id: Optional[str] = None
    model: Optional[str] = None
```

### 1.2 CostDashboard Class

```python
class CostDashboard:
    def __init__(self, db_cfg: Any, model_router: ModelRouter, config: dict):
        self.db_cfg = db_cfg
        self.router = model_router
        self.config = config
        self.sse_interval = config.get("sse_interval_seconds", 5)
        self.history_hours = config.get("history_retention_hours", 24)
        self.alert_thresholds = config.get("alert_thresholds", {})

    async def get_current_snapshot(self) -> List[CostSnapshot]:
        """Get latest cost data for all active models/bots."""
        ...

    async def get_aggregated(self, hours: int = 24) -> AggregatedCosts:
        """Get aggregated costs for time period."""
        ...

    async def check_alerts(self) -> List[CostAlert]:
        """Check if any budget thresholds exceeded."""
        ...

    async def sse_generator(self):
        """Async generator for SSE stream."""
        while True:
            snapshot = await self.get_current_snapshot()
            aggregated = await self.get_aggregated(1)  # Last hour
            alerts = await self.check_alerts()
            yield {
                "type": "cost_update",
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "snapshots": [asdict(s) for s in snapshot],
                "aggregated": asdict(aggregated),
                "alerts": [asdict(a) for a in alerts],
            }
            await asyncio.sleep(self.sse_interval)
```

### 1.3 Tests

- [ ] **Step 1: Write failing test** `tests/unit/test_botops_cost_dashboard.py`

```python
@pytest.mark.asyncio
async def test_cost_dashboard_current_snapshot(cost_dashboard):
    snapshots = await cost_dashboard.get_current_snapshot()
    assert isinstance(snapshots, list)
    for s in snapshots:
        assert s.cost_usd >= 0
        assert s.tokens_in >= 0

@pytest.mark.asyncio
async def test_cost_dashboard_aggregated(cost_dashboard):
    agg = await cost_dashboard.get_aggregated(24)
    assert isinstance(agg, AggregatedCosts)
    assert agg.total_usd >= 0

@pytest.mark.asyncio
async def test_cost_dashboard_alerts(cost_dashboard):
    alerts = await cost_dashboard.check_alerts()
    assert isinstance(alerts, list)
```

- [ ] **Step 2: Implement CostDashboard class**
- [ ] **Step 3: Run tests**

---

## Task 2: Cost Dashboard SSE + REST API

**Files:**
- Create: `src/father/routes/cost_dashboard.py`

**Interfaces:**
- `GET /api/cost-dashboard/stream` - SSE stream with real-time cost updates
- `GET /api/cost-dashboard/snapshot` - Current snapshot (REST)
- `GET /api/cost-dashboard/aggregated` - Aggregated costs (REST)
- `GET /api/cost-dashboard/alerts` - Active alerts (REST)
- Auth: BOT_MASTER_KEY (same as other admin endpoints)

### 2.1 API Endpoints

```python
@routes.get("/api/cost-dashboard/stream")
async def cost_dashboard_sse(request: web.Request) -> web.StreamResponse:
    """Server-Sent Events stream for real-time cost updates."""
    ...

@routes.get("/api/cost-dashboard/snapshot")
async def cost_dashboard_snapshot(request: web.Request) -> web.Response:
    """Current cost snapshot for all models/bots."""
    ...

@routes.get("/api/cost-dashboard/aggregated")
async def cost_dashboard_aggregated(request: web.Request) -> web.Response:
    """Aggregated costs for configurable time period."""
    ...

@routes.get("/api/cost-dashboard/alerts")
async def cost_dashboard_alerts(request: web.Request) -> web.Response:
    """Active budget alerts."""
    ...
```

### 2.2 Tests

- [ ] **Step 1: Write failing test** `tests/unit/test_botops_dashboard_routes.py`

```python
@pytest.mark.asyncio
async def test_cost_dashboard_sse_endpoint_exists(app):
    # Test SSE endpoint returns stream
    ...

@pytest.mark.asyncio
async def test_cost_dashboard_snapshot_returns_data(app):
    resp = await client.get("/api/cost-dashboard/snapshot", headers={"Authorization": "Bearer test"})
    assert resp.status == 200
    data = await resp.json()
    assert "snapshots" in data
```

- [ ] **Step 2: Implement routes**
- [ ] **Step 3: Add to routes/__init__.py**
- [ ] **Step 4: Run tests**

---

## Task 3: Admin BotOps Dashboard UI

**Files:**
- Create: `src/father/routes/botops_dashboard.py`
- Create: `src/godfather/templates/botops_dashboard.html`
- Create: `src/godfather/templates/cost_dashboard_partial.html`

**Interfaces:**
- `GET /dashboard/botops` - Admin dashboard page
- Consumes: SSE from `/api/cost-dashboard/stream`
- Displays: Real-time cost widgets, model health, anomaly status, human task queue

### 3.1 Dashboard Layout

```html
<!-- botops_dashboard.html -->
<div class="botops-dashboard">
  <header>
    <h1>BotOps Dashboard</h1>
    <div class="status-indicators">
      <span id="sse-status" class="connected">🟢 Live</span>
      <span id="total-cost">$0.00/24h</span>
    </div>
  </header>

  <section class="cost-widgets">
    <div id="cost-by-model" class="widget"></div>
    <div id="cost-by-tier" class="widget"></div>
    <div id="cost-by-bot" class="widget"></div>
    <div id="cost-trend" class="widget"></div>
  </section>

  <section class="health-widgets">
    <div id="model-health" class="widget"></div>
    <div id="circuit-breakers" class="widget"></div>
  </section>

  <section class="operations-widgets">
    <div id="anomaly-status" class="widget"></div>
    <div id="human-tasks" class="widget"></div>
    <div id="guidance-stats" class="widget"></div>
  </section>
</div>
```

### 3.2 SSE Client (JavaScript)

```javascript
// In botops_dashboard.html or separate JS module
const evtSource = new EventSource("/api/cost-dashboard/stream");
evtSource.onmessage = (event) => {
  const data = JSON.parse(event.data);
  updateCostWidgets(data);
  updateAlerts(data.alerts);
};
evtSource.onerror = () => {
  // Reconnection handled automatically by browser
  document.getElementById("sse-status").className = "disconnected";
  document.getElementById("sse-status").textContent = "🔴 Reconnecting...";
};
```

### 3.3 Tests

- [ ] **Step 1: Write failing test** `tests/unit/test_botops_dashboard_routes.py`

```python
@pytest.mark.asyncio
async def test_botops_dashboard_page_loads(app):
    resp = await client.get("/dashboard/botops", headers={"Authorization": "Bearer test"})
    assert resp.status == 200
    text = await resp.text()
    assert "BotOps Dashboard" in text
```

- [ ] **Step 2: Implement dashboard route and templates**
- [ ] **Step 3: Run tests**

---

## Task 4: Cross-Bot Learning Propagation

**Files:**
- Create: `src/father/botops/cross_bot_learning.py`
- Modify: `src/father/botops/startup.py` (add to initialization)

**Interfaces:**
- Consumes: Successful `GuidanceResponse` with `kb_update`, `AnomalyDetector` resolved tasks
- Produces: Propagated KB entries to similar bots, shared anomaly patterns

### 4.1 CrossBotLearning Class

```python
class CrossBotLearning:
    def __init__(self, db_cfg: Any, model_router: ModelRouter, config: dict):
        self.db_cfg = db_cfg
        self.router = model_router
        self.config = config
        self.similarity_threshold = config.get("similarity_threshold", 0.8)
        self.min_confidence = config.get("min_confidence", 0.9)

    async def propagate_kb_update(self, source_bot_id: str, kb_update: dict):
        """Propagate successful KB update to similar bots."""
        similar_bots = await self._find_similar_bots(source_bot_id)
        for bot_id in similar_bots:
            await self._apply_kb_update(bot_id, kb_update)

    async def share_anomaly_pattern(self, anomaly_type: str, pattern: dict):
        """Share detected anomaly patterns across bots."""
        ...

    async def _find_similar_bots(self, bot_id: str) -> List[str]:
        """Find bots with similar template/industry."""
        ...
```

### 4.2 Tests

- [ ] **Step 1: Write failing test** `tests/unit/test_botops_cross_bot_learning.py`
- [ ] **Step 2: Implement CrossBotLearning class**
- [ ] **Step 3: Run tests**

---

## Task 5: Advanced Anomaly ML Models

**Files:**
- Modify: `src/father/botops/anomaly.py` (extend with ML)
- Create: `src/father/botops/anomaly_ml.py`

**Interfaces:**
- Consumes: Historical `AiCostLog`, `BotEvent`, `HumanTask` data
- Produces: ML-based anomaly scores, predictive alerts

### 5.1 ML Anomaly Detection

```python
class MLAnomalyDetector:
    def __init__(self, db_cfg: Any, config: dict):
        self.db_cfg = db_cfg
        self.config = config
        self.model = None  # Lightweight model (IsolationForest, etc.)

    async def train(self):
        """Train on historical data."""
        ...

    async def predict(self, current_metrics: dict) -> float:
        """Return anomaly score 0-1."""
        ...

    async def detect_predictive(self) -> List[CostAlert]:
        """Detect anomalies before they happen."""
        ...
```

### 5.2 Tests

- [ ] **Step 1: Write failing test** `tests/unit/test_botops_anomaly_ml.py`
- [ ] **Step 2: Implement MLAnomalyDetector**
- [ ] **Step 3: Run tests**

---

## Task 6: Integration Tests (Phase 3)

**Files:**
- Create: `tests/unit/test_botops_phase3_integration.py`

**Tests:**
- Cost Dashboard SSE stream works end-to-end
- Dashboard page loads with real data
- Alerts trigger correctly at thresholds
- Cross-bot propagation works
- ML anomaly detector integrates with existing anomaly detector

---

## Task 7: Config & Startup Update (Phase 3)

**Files:**
- Modify: `config/botops.toml` (add Phase 3 sections)
- Modify: `src/father/botops/startup.py` (init CostDashboard, CrossBotLearning)
- Modify: `src/father/botops/__init__.py` (new exports)
- Modify: `src/father/routes/__init__.py` (new route imports)

---

## Summary of Phase 3 Deliverables

1. **Cost Dashboard Core**: `cost_dashboard.py` + SSE generator
2. **Cost Dashboard API**: SSE + REST endpoints
3. **Admin Dashboard UI**: HTML templates + JavaScript SSE client
4. **Cross-Bot Learning**: KB/pattern propagation
5. **Advanced ML Anomaly**: Predictive anomaly detection
6. **Tests**: 4 new test files
7. **Config/Startup**: Updated for Phase 3 components

---

## Ready for Phase 4?

After Phase 3:
- Full BotOps observability stack
- Self-healing bot ecosystem
- Predictive cost management
- Automated cross-bot improvement