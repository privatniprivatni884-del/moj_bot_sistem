# BotOps Agent Phase 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement 4 core BotOps components:
1. **Guidance Engine** - Structured fallback responses with actions + KB updates (modifies existing `/api/fallback`)
2. **Anomaly Detector** - Scheduled analysis (10min) of events → alarms + Human Tasks
3. **Client Assist API** - Portal endpoint: question → steps + action buttons
4. **Human Task Queue** - CRUD + Telegram notifications + Dashboard SSE

**Architecture:** New `src/father/botops/` modules + routes + DB migration. Reuses Phase 1 ModelRouter, metrics, circuit breakers.

**Tech Stack:** Python 3.11+, aiohttp, SQLAlchemy 2.0, APScheduler, Telegram Bot API, Server-Sent Events

**Spec:** `docs/superpowers/specs/2026-11-14-botops-agent-design.md` (sections 6-9)

---

## Global Constraints

- Python 3.11+, async/await, type hints required
- Reuse Phase 1: `ModelRouter`, `metrics`, `circuit_breaker`, `cost_budget`
- NO CrewAI - use existing `FakeLLM` wrapper from `src/crews/father/config.py`
- Follow existing patterns: structured logging, metrics labels, error handling
- House rules: files ≤ 400 lines, ruff clean, coverage ≥ 5%

---

## File Structure

```
src/father/botops/
├── __init__.py              # Updated exports
├── guidance.py              # Guidance Engine
├── anomaly.py               # Anomaly Detector
├── human_queue.py           # Human Task Queue
├── cost_dashboard.py        # Cost reporting (from Phase 1)
├── dataclasses.py           # Existing
├── model_router.py          # Existing
├── providers.py             # Existing
├── health_check.py          # Existing
├── config.py                # Existing
├── startup.py               # Existing
└── cli.py                   # Existing

src/father/routes/
├── client_assist.py         # Client Assist API endpoints
├── human_tasks.py           # Human Task Queue API
└── fallback.py              # Modified - uses Guidance Engine

migrations/
├── 013_human_tasks.py       # HumanTask table

config/
└── botops.toml              # Updated with Phase 2 config

tests/unit/
├── test_botops_guidance.py
├── test_botops_anomaly.py
├── test_botops_human_queue.py
├── test_botops_client_assist.py
├── test_botops_fallback_integration.py
└── test_botops_migrations.py
```

---

## Phase 2 Config Additions (`config/botops.toml`)

```toml
# Phase 2 additions to botops.toml
[guidance_engine]
enabled = true
max_steps = 3
require_kb_match_score = 0.7
include_actions = true
include_kb_update = true

[anomaly_detector]
enabled = true
interval_seconds = 600
error_rate_threshold = 0.15
cost_spike_threshold_pct = 50
stale_kb_days = 30
booking_conflict_window_hours = 24

[client_assist]
enabled = true
max_steps_per_question = 5
auto_fix_actions = ["update_schedule", "add_service", "modify_employee", "update_location"]
require_client_auth = true

[human_queue]
enabled = true
telegram_alert_chat_ids = []
dashboard_sse_enabled = true
task_ttl_days = 30
max_tasks_per_bot = 100
```

---

## Task 1: Database Migration for HumanTask Table

**Files:**
- Create: `alembic/versions/013_human_tasks.py`

**Interfaces:**
- Produces: `HumanTask` table in `godfather` schema

- [ ] **Step 1: Write migration**

```python
# alembic/versions/013_human_tasks.py
"""Add human_tasks table for BotOps Human Task Queue.

Revision ID: 013_human_tasks
Revises: f41d791b88fb
Create Date: 2026-11-18
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "013_human_tasks"
down_revision = "f41d791b88fb"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "human_tasks",
        sa.Column("id", sa.Integer, primary_key=True, autoincrement=True),
        sa.Column("bot_id", sa.String(64), nullable=False, index=True),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("priority", sa.String(20), nullable=False, default="medium"),  # low, medium, high, critical
        sa.Column("status", sa.String(20), nullable=False, default="open"),  # open, assigned, in_progress, resolved, closed
        sa.Column("source", sa.String(50), nullable=False),  # anomaly, guidance, client_assist, manual
        sa.Column("source_ref", sa.String(100), nullable=True),  # anomaly_id, task_id, etc.
        sa.Column("assignee_id", sa.Integer, nullable=True),  # owner/user ID
        sa.Column("assignee_type", sa.String(20), nullable=True),  # owner, admin, support
        sa.Column("payload", JSONB, nullable=True),  # structured data for auto-fix
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), onupdate=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        schema="godfather",
    )
    op.create_index("ix_human_tasks_bot_status", "human_tasks", ["bot_id", "status"], schema="godfather")
    op.create_index("ix_human_tasks_assignee", "human_tasks", ["assignee_id", "assignee_type"], schema="godfather")

def downgrade() -> None:
    op.drop_table("human_tasks", schema="godfather")
```

- [ ] **Step 2: Add model to `src/models/father/human_queue_models.py`**

```python
# src/models/father/human_queue_models.py
from __future__ import annotations
from datetime import datetime, timezone
from sqlalchemy import String, Text, Integer, DateTime, Index, ForeignKey, Enum as SQLEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import JSONB
from src.models.base import Base, IdentifiedMixin, TimestampMixin
import enum

class TaskPriority(str, enum.Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"

class TaskStatus(str, enum.Enum):
    OPEN = "open"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    CLOSED = "closed"

class HumanTask(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "human_tasks"
    __table_args__ = {"schema": "godfather"}

    bot_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    priority: Mapped[TaskPriority] = mapped_column(SQLEnum(TaskPriority), nullable=False, default=TaskPriority.MEDIUM)
    status: Mapped[TaskStatus] = mapped_column(SQLEnum(TaskStatus), nullable=False, default=TaskStatus.OPEN)
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    source_ref: Mapped[str | None] = mapped_column(String(100), nullable=True)
    assignee_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    assignee_type: Mapped[str | None] = mapped_column(String(20), nullable=True)
    payload: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_human_tasks_bot_status", "bot_id", "status"),
        Index("ix_human_tasks_assignee", "assignee_id", "assignee_type"),
    )
```

- [ ] **Step 3: Add to `src/models/father/__init__.py` exports**

- [ ] **Step 4: Run migration test**

---

## Task 2: Guidance Engine

**Files:**
- Create: `src/father/botops/guidance.py`
- Modify: `src/father/routes/fallback.py`

**Interfaces:**
- Consumes: `ModelRouter`, `KnowledgeBase`, child bot context
- Produces: Structured `GuidanceResponse` with `answer`, `actions[]`, `kb_update`

### 2.1 Data Structures

```python
# src/father/botops/guidance.py (dataclasses)
from dataclasses import dataclass, field
from typing import Optional, List, Literal
from enum import Enum

class ActionType(str, Enum):
    AUTO_FIX = "auto_fix"
    BUTTON = "button"
    COMMAND = "command"
    KB_UPDATE = "kb_update"
    ESCALATE = "escalate"

class GuidanceAction:
    type: ActionType
    label: str
    payload: dict
    auto_execute: bool = False

@dataclass
class GuidanceResponse:
    answer: str
    answer_type: Literal["answer", "unknown", "out_of_domain", "partial"]
    actions: List[GuidanceAction] = field(default_factory=list)
    kb_update: Optional[dict] = None
    escalate: bool = False
    confidence: float = 1.0
    context_used: str = ""
```

### 2.2 Guidance Engine Class

```python
class GuidanceEngine:
    def __init__(self, model_router: ModelRouter, config: dict):
        self.router = model_router
        self.config = config
        self.max_steps = config.get("max_steps", 3)
        self.require_kb_match_score = config.get("require_kb_match_score", 0.7)
        self.include_actions = config.get("include_actions", True)

    async def generate_guidance(
        self,
        bot_id: str,
        question: str,
        context: str,
        role: str,
        kb_match: Optional[KnowledgeBase] = None,
    ) -> GuidanceResponse:
        """Generate structured guidance for fallback."""
        ...
```

### 2.3 Integration with fallback.py

Modify `fallback_handler` to:
1. Call `GuidanceEngine.generate_guidance()` instead of raw `_ask_llm()`
2. Return structured response with `actions[]` and `kb_update`
3. Execute auto-fix actions if `auto_execute=True`

### 2.4 Tests

- [ ] **Step 1: Write failing test** `tests/unit/test_botops_guidance.py`

```python
@pytest.mark.asyncio
async def test_guidance_engine_returns_structured_response():
    engine = GuidanceEngine(model_router, config)
    response = await engine.generate_guidance(
        bot_id="test-bot",
        question="Kako da dodam uslugu?",
        context="...",
        role="owner",
        kb_match=None,
    )
    assert isinstance(response, GuidanceResponse)
    assert response.answer_type in ("answer", "unknown", "partial")
    assert isinstance(response.actions, list)

@pytest.mark.asyncio
async def test_guidance_engine_includes_auto_fix_action():
    engine = GuidanceEngine(model_router, config)
    response = await engine.generate_guidance(
        bot_id="test-bot",
        question="Promeni cenu usluge 'Šišanje' na 1500",
        context="...",
        role="owner",
    )
    assert any(a.type == ActionType.AUTO_FIX for a in response.actions)
    assert response.actions[0].auto_execute is True

@pytest.mark.asyncio
async def test_fallback_integration_returns_actions():
    # Test /api/fallback endpoint returns actions[]
    ...
```

- [ ] **Step 2: Implement GuidanceEngine**

- [ ] **Step 3: Modify fallback.py to use GuidanceEngine**

- [ ] **Step 4: Run tests**

---

## Task 3: Anomaly Detector

**Files:**
- Create: `src/father/botops/anomaly.py`

**Interfaces:**
- Scheduled job (APScheduler) every 10 minutes
- Consumes: `event_log`, `AiCostLog`, `KnowledgeBase`, `BotQuestion`
- Produces: HumanTask entries + Telegram alerts

### 3.1 Anomaly Types

```python
class AnomalyType(str, Enum):
    HIGH_ERROR_RATE = "high_error_rate"
    COST_SPIKE = "cost_spike"
    STALE_KB = "stale_kb"
    BOOKING_CONFLICT = "booking_conflict"
    LOW_KB_COVERAGE = "low_kb_coverage"
    CIRCUIT_BREAKER_OPEN = "circuit_breaker_open"
```

### 3.2 Anomaly Detector Class

```python
class AnomalyDetector:
    def __init__(self, db_cfg, human_queue: HumanQueue, config: dict):
        self.db_cfg = db_cfg
        self.human_queue = human_queue
        self.config = config
        self.error_rate_threshold = config.get("error_rate_threshold", 0.15)
        self.cost_spike_threshold_pct = config.get("cost_spike_threshold_pct", 50)
        self.stale_kb_days = config.get("stale_kb_days", 30)

    async def run_analysis(self) -> List[HumanTask]:
        """Run all anomaly checks, return created tasks."""
        tasks = []
        tasks.extend(await self._check_error_rates())
        tasks.extend(await self._check_cost_spikes())
        tasks.extend(await self._check_stale_kb())
        tasks.extend(await self._check_booking_conflicts())
        tasks.extend(await self._check_circuit_breakers())
        return tasks

    async def _check_error_rates(self) -> List[HumanTask]:
        """Check error rates per bot in last 10 minutes."""
        ...

    async def _check_cost_spikes(self) -> List[HumanTask]:
        """Check LLM cost spikes vs 7-day average."""
        ...

    async def _check_stale_kb(self) -> List[HumanTask]:
        """Check KB entries not updated in N days."""
        ...

    async def _check_booking_conflicts(self) -> List[HumanTask]:
        """Check for overlapping appointments."""
        ...

    async def _check_circuit_breakers(self) -> List[HumanTask]:
        """Check for open circuit breakers."""
        ...
```

### 3.3 Scheduler Integration

```python
# In src/father/scheduler.py or new src/father/botops/scheduler.py
async def setup_anomaly_detector_job(app: web.Application):
    detector = AnomalyDetector(app["db_cfg"], app["human_queue"], config)
    scheduler.add_job(
        detector.run_analysis,
        "interval",
        seconds=600,
        id="anomaly_detector",
    )
```

### 3.4 Tests

- [ ] **Step 1: Write failing test** `tests/unit/test_botops_anomaly.py`

```python
@pytest.mark.asyncio
async def test_anomaly_detector_creates_high_error_rate_task():
    detector = AnomalyDetector(db_cfg, human_queue, config)
    # Mock high error rate in event_log
    tasks = await detector._check_error_rates()
    assert any(t.source == "anomaly" and "error_rate" in t.title.lower() for t in tasks)

@pytest.mark.asyncio
async def test_anomaly_detector_cost_spike():
    detector = AnomalyDetector(db_cfg, human_queue, config)
    # Mock cost spike in AiCostLog
    tasks = await detector._check_cost_spikes()
    assert any(t.source == "anomaly" and "cost" in t.title.lower() for t in tasks)
```

---

## Task 4: Human Task Queue

**Files:**
- Create: `src/father/botops/human_queue.py`
- Create: `src/father/routes/human_tasks.py`

**Interfaces:**
- CRUD operations on `HumanTask` table
- Telegram notifications
- Dashboard SSE endpoint

### 4.1 HumanQueue Class

```python
class HumanQueue:
    def __init__(self, db_cfg, telegram_bot=None, config: dict = None):
        self.db_cfg = db_cfg
        self.telegram = telegram_bot
        self.config = config or {}
        self.max_tasks_per_bot = config.get("max_tasks_per_bot", 100)

    async def create_task(
        self,
        bot_id: str,
        title: str,
        description: str = None,
        priority: TaskPriority = TaskPriority.MEDIUM,
        source: str = "manual",
        source_ref: str = None,
        payload: dict = None,
    ) -> HumanTask:
        """Create new human task."""
        ...

    async def assign_task(self, task_id: int, assignee_id: int, assignee_type: str) -> HumanTask:
        """Assign task to human."""
        ...

    async def update_status(self, task_id: int, status: TaskStatus) -> HumanTask:
        """Update task status."""
        ...

    async def get_tasks(
        self,
        bot_id: str = None,
        status: TaskStatus = None,
        assignee_id: int = None,
        limit: int = 50,
    ) -> List[HumanTask]:
        """Query tasks with filters."""
        ...

    async def send_telegram_alert(self, task: HumanTask):
        """Send Telegram notification for new task."""
        ...
```

### 4.2 API Endpoints (`src/father/routes/human_tasks.py`)

```python
@routes.get("/api/human-tasks")
async def list_human_tasks(request): ...

@routes.post("/api/human-tasks")
async def create_human_task(request): ...

@routes.patch("/api/human-tasks/{task_id}")
async def update_human_task(request): ...

@routes.get("/api/human-tasks/stream")
async def human_tasks_sse(request):  # SSE for dashboard
    ...
```

### 4.3 Tests

- [ ] **Step 1: Write failing test** `tests/unit/test_botops_human_queue.py`

```python
@pytest.mark.asyncio
async def test_human_queue_crud(human_queue):
    task = await human_queue.create_task(bot_id="test", title="Test task")
    assert task.id is not None
    assert task.status == TaskStatus.OPEN

    updated = await human_queue.update_status(task.id, TaskStatus.ASSIGNED)
    assert updated.status == TaskStatus.ASSIGNED

    tasks = await human_queue.get_tasks(bot_id="test")
    assert len(tasks) == 1
```

---

## Task 5: Client Assist API

**Files:**
- Create: `src/father/routes/client_assist.py`

**Interfaces:**
- `POST /api/client-assist/ask` - Question → steps + action buttons
- Auth: Client portal token (separate from BOT_MASTER_KEY)

### 5.1 ClientAssist Class

```python
class ClientAssist:
    def __init__(self, model_router: ModelRouter, config: dict):
        self.router = model_router
        self.config = config
        self.max_steps = config.get("max_steps_per_question", 5)
        self.auto_fix_actions = config.get("auto_fix_actions", [])

    async def process_question(
        self,
        client_id: str,
        bot_id: str,
        question: str,
        context: dict = None,
    ) -> ClientAssistResponse:
        """Process client question, return guided steps."""
        ...

@dataclass
class ClientAssistResponse:
    steps: List[ClientStep]
    escalation_path: str
    session_id: str

@dataclass
class ClientStep:
    order: int
    text: str
    action_button: Optional[dict] = None  # {label, action, payload}
    auto_fix: bool = False
```

### 5.2 API Endpoint

```python
@routes.post("/api/client-assist/ask")
@require_client_auth  # New auth decorator
async def client_assist_ask(request):
    data = await request.json()
    client_id = data["client_id"]
    bot_id = data["bot_id"]
    question = data["question"]
    context = data.get("context", {})

    response = await client_assist.process_question(client_id, bot_id, question, context)
    return web.json_response(asdict(response))
```

### 5.3 Tests

- [ ] **Step 1: Write failing test** `tests/unit/test_botops_client_assist.py`

```python
@pytest.mark.asyncio
async def test_client_assist_returns_steps():
    assist = ClientAssist(model_router, config)
    response = await assist.process_question(
        client_id="client1",
        bot_id="bot1",
        question="Kako da promenim radno vreme?",
    )
    assert isinstance(response, ClientAssistResponse)
    assert len(response.steps) > 0
    assert response.steps[0].action_button is not None
```

---

## Task 6: Integration Tests

**Files:**
- Create: `tests/unit/test_botops_fallback_integration.py`

**Tests:**
- Full fallback flow with Guidance Engine
- Anomaly detector creates HumanTask → Telegram alert
- Client Assist returns actionable steps
- Human Task Queue CRUD + SSE

---

## Task 7: Update Config & Startup

**Files:**
- Modify: `config/botops.toml` (add Phase 2 sections)
- Modify: `src/father/botops/startup.py` (init new components)
- Modify: `src/father/botops/__init__.py` (new exports)
- Modify: `src/father/scheduler.py` (add anomaly detector job)

---

## Summary of Phase 2 Deliverables

1. **Migration**: `013_human_tasks.py` + `HumanTask` model
2. **Guidance Engine**: `guidance.py` + modified `fallback.py`
3. **Anomaly Detector**: `anomaly.py` + scheduled job
4. **Human Task Queue**: `human_queue.py` + `human_tasks.py` routes + SSE
5. **Client Assist API**: `client_assist.py` routes
6. **Config**: Updated `botops.toml` with Phase 2 sections
7. **Tests**: 5 new test files
8. **Startup**: Integrated into Father bot

---

## Ready for Phase 3?

After Phase 2:
- Cost Dashboard with real-time SSE
- Admin BotOps Dashboard tab
- Cross-bot learning propagation
- Advanced anomaly ML models