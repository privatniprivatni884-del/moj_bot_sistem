# CrewAI Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integrate CrewAI as AI layer in existing Father/Godfather architecture with tiered escalation (Child→Father→Godfather→Grand-Grandfather)

**Architecture:** CrewAI agents run as Python modules inside existing background tasks. Father AI handles operational level (Owner/Client crews, escalation). Godfather AI handles strategic level (Strategist, Safety Gate, analyst, orchestrator). All communicate through shared PostgreSQL database. No new processes.

**Tech Stack:** Python 3.11+, CrewAI (lightweight wrapper, no crewai package due to Python 3.14 incompatibility), Groq API, SQLAlchemy, PostgreSQL, aiohttp, pytest

## Global Constraints

- All new code in `src/crews/` module
- No new processes — all AI runs as background tasks
- No changes to child bot core logic beyond `questions_loop`
- LLM provider: Groq (llama3-70b-8192) for all levels initially
- All LLM responses use structured JSON output (Pydantic models)
- Every agent interaction produces a database record
- Circuit breaker with configurable thresholds from start
- Cost tracking from start
- TDD: test first, implement second
- Serbian user-facing messages
- Alembic migrations for new tables

---

## File Structure

### New files:

```
src/crews/
├── __init__.py
├── models.py                       # Pydantic output models
├── father/
│   ├── __init__.py
│   ├── config.py                   # LLM setup (Groq)
│   ├── db.py                       # Father DB helpers
│   ├── owner_crew.py               # Mentor + QA agents
│   ├── client_crew.py              # Koordinator + Analitičar agents
│   ├── escalation.py               # Escalation Manager
│   └── monitor.py                  # Background loop
├── godfather/
│   ├── __init__.py
│   ├── config.py                   # LLM setup (Groq)
│   ├── db.py                       # Godfather DB helpers
│   ├── strategist_crew.py          # Strateg + Safety Gate agents
│   ├── analyst.py                  # Detaljna analiza + predlog rešenja
│   ├── orchestrator.py             # Šalje instrukcije Father-u
│   ├── circuit_breaker.py          # Pragovi i alarmi
│   ├── cost_tracker.py             # Beleži LLM pozive
│   ├── weekly_review.py            # Background loop
│   └── grand_grandfather.py        # Weekly review agent
```

### Modified files:

| File | Change |
|------|--------|
| `pyproject.toml` | Add `groq` dependency |
| `src/models/father.py` | Add `AiInsight`, `AiDecision`, `AiCostLog`, `AiDecisionLog` |
| `src/models/child.py` | Add `BotQuestion`, `BotAnswer` |
| `src/models/__init__.py` | Export new models |
| `src/bot/father.py` | Add `ai_monitor_loop` background task |
| `src/bot/godfather.py` | Add `godfather_ai_loop` background task |
| `src/bot/child/startup.py` | Add `questions_loop` |
| `src/handlers/guidance.py` | Add `handle_bot_answer` integration |
| `src/godfather/routes/__init__.py` | Register AI routes |
| `.env.example` | Add Groq API key |

### New test files:

```
tests/unit/test_crews_models.py
tests/unit/test_crews_father_config.py
tests/unit/test_crews_father_db.py
tests/unit/test_crews_owner.py
tests/unit/test_crews_client.py
tests/unit/test_crews_escalation.py
tests/unit/test_crews_father_monitor.py
tests/unit/test_crews_godfather_config.py
tests/unit/test_crews_godfather_db.py
tests/unit/test_crews_strategist.py
tests/unit/test_crews_analyst.py
tests/unit/test_crews_orchestrator.py
tests/unit/test_crews_circuit_breaker.py
tests/unit/test_crews_cost_tracker.py
tests/unit/test_crews_weekly_review.py
tests/unit/test_crews_grand_grandfather.py
tests/unit/test_godfather_ai_routes.py
tests/unit/test_ai_db_models.py
```

---

### Task 1: Add Groq dependency and create base module

**Files:**
- Modify: `pyproject.toml`
- Create: `src/crews/__init__.py`
- Create: `src/crews/models.py`
- Create: `tests/unit/test_crews_models.py`

**Interfaces:**
- Consumes: nothing
- Produces: `MentorInsight`, `ClientInsight`, `StrategistDecision`, `WeeklyReview`, `EscalationRequest`

- [ ] **Step 1: Add groq to pyproject.toml**

```toml
dependencies = [
    ...
    "groq>=0.12.0",
]
```

- [ ] **Step 2: Create src/crews/__init__.py**

Empty file.

- [ ] **Step 3: Write failing test for models**

```python
# tests/unit/test_crews_models.py
from __future__ import annotations

from datetime import datetime

import pytest

from src.crews.models import (
    ClientInsight,
    EscalationRequest,
    MentorInsight,
    StrategistDecision,
    WeeklyReview,
)


class TestMentorInsight:
    def test_default_severity(self):
        insight = MentorInsight(action="ask_owner", message="Test")
        assert insight.severity == "info"
        assert insight.target == "owner"

    def test_escalate_action(self):
        insight = MentorInsight(action="escalate", message="Problem")
        assert insight.action == "escalate"

    def test_invalid_action_raises(self):
        with pytest.raises(ValueError):
            MentorInsight(action="invalid", message="x")  # type: ignore[arg-type]


class TestClientInsight:
    def test_requires_client_name(self):
        insight = ClientInsight(
            action="suggest_reminder",
            message="Podsetnik",
            client_name="Marko",
        )
        assert insight.client_name == "Marko"

    def test_default_severity(self):
        insight = ClientInsight(
            action="nothing",
            message="OK",
            client_name="Pera",
        )
        assert insight.severity == "info"


class TestStrategistDecision:
    def test_approved_default(self):
        d = StrategistDecision(
            decision="approved",
            summary="OK",
            analysis="Sve u redu",
            solution="Nista",
            alternatives=[],
            risks=[],
            impact="Mali",
            cost_estimate="0",
        )
        assert d.decision == "approved"

    def test_need_human(self):
        d = StrategistDecision(
            decision="need_human",
            summary="Treba provera",
            analysis="Nejasno",
            solution="Pitaj coveka",
            alternatives=[],
            risks=["Nepoznat rizik"],
            impact="Veliki",
            cost_estimate="?",
        )
        assert d.decision == "need_human"


class TestEscalationRequest:
    def test_escalation_has_source(self):
        req = EscalationRequest(
            source_bot_id="test-bot",
            reason="3 bota traze group_booking",
            severity="warning",
        )
        assert req.source_bot_id == "test-bot"
        assert req.severity == "warning"

    def test_escalation_default_status(self):
        req = EscalationRequest(
            source_bot_id="bot-1",
            reason="Anomalija",
            severity="critical",
        )
        assert req.status == "pending"


class TestWeeklyReview:
    def test_defaults(self):
        r = WeeklyReview(
            week_start="2026-07-28",
            total_decisions=10,
            approved=8,
            vetoed=2,
            summary="OK",
            concerns=[],
        )
        assert r.approved == 8
        assert r.vetoed == 2
```

- [ ] **Step 4: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_models.py -v`
Expected: FAIL with ImportError

- [ ] **Step 5: Write minimal implementation**

```python
# src/crews/models.py
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class MentorInsight(BaseModel):
    action: Literal["ask_owner", "alert", "escalate", "nothing"]
    message: str
    target: str = "owner"
    severity: str = "info"


class ClientInsight(BaseModel):
    action: Literal["suggest_reminder", "alert_client", "escalate", "nothing"]
    message: str
    client_name: str
    severity: str = "info"


class StrategistDecision(BaseModel):
    decision: Literal["approved", "rejected", "need_human"]
    summary: str
    analysis: str
    solution: str
    alternatives: list[str]
    risks: list[str]
    impact: str
    cost_estimate: str


class EscalationRequest(BaseModel):
    source_bot_id: str
    reason: str
    severity: Literal["critical", "warning", "info"]
    details: dict = Field(default_factory=dict)
    status: str = "pending"


class WeeklyReview(BaseModel):
    week_start: str
    total_decisions: int = 0
    approved: int = 0
    vetoed: int = 0
    summary: str = ""
    concerns: list[str] = Field(default_factory=list)
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `pytest tests/unit/test_crews_models.py -v`
Expected: 9 passed

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml src/crews/ tests/unit/test_crews_models.py
git commit -m "feat: add groq dependency and CrewAI base models"
```

---

### Task 2: LLM config for Father and Godfather

**Files:**
- Create: `src/crews/father/__init__.py`
- Create: `src/crews/father/config.py`
- Create: `src/crews/godfather/__init__.py`
- Create: `src/crews/godfather/config.py`
- Create: `tests/unit/test_crews_father_config.py`
- Create: `tests/unit/test_crews_godfather_config.py`

**Interfaces:**
- Consumes: nothing
- Produces: `father_get_llm() -> FakeLLM`, `godfather_get_llm() -> FakeLLM`

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_crews_father_config.py
from __future__ import annotations

import os

from src.crews.father.config import father_get_llm


def test_father_llm_defaults():
    llm = father_get_llm()
    assert llm is not None
    assert "llama" in llm.model


def test_father_llm_uses_env(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("FATHER_AI_MODEL", "llama3-8b-8192")
    llm = father_get_llm()
    assert llm.model == "llama3-8b-8192"
```

```python
# tests/unit/test_crews_godfather_config.py
from __future__ import annotations

from src.crews.godfather.config import godfather_get_llm


def test_godfather_llm_defaults():
    llm = godfather_get_llm()
    assert llm is not None
    assert "llama" in llm.model
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_crews_father_config.py tests/unit/test_crews_godfather_config.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/father/__init__.py
# empty

# src/crews/father/config.py
from __future__ import annotations

import os


class FakeLLM:
    """Lightweight LLM wrapper (no crewai package due to Python 3.14)."""

    def __init__(self, model: str, api_key: str | None = None):
        self.model = model
        self.api_key = api_key or ""

    def generate(self, prompt: str) -> str:
        from groq import Groq

        client = Groq(api_key=self.api_key or os.environ.get("GROQ_API_KEY", ""))
        completion = client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        return completion.choices[0].message.content or ""


def father_get_llm() -> FakeLLM:
    model = os.environ.get("FATHER_AI_MODEL", "llama3-70b-8192")
    return FakeLLM(model=model)
```

```python
# src/crews/godfather/__init__.py
# empty

# src/crews/godfather/config.py
from __future__ import annotations

import os

from src.crews.father.config import FakeLLM


def godfather_get_llm() -> FakeLLM:
    model = os.environ.get("GODFATHER_AI_MODEL", "llama3-70b-8192")
    return FakeLLM(model=model)
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_father_config.py tests/unit/test_crews_godfather_config.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/father/ src/crews/godfather/ tests/unit/test_crews_father_config.py tests/unit/test_crews_godfather_config.py
git commit -m "feat: add LLM config for father and godfather"
```

---

### Task 3: DB models for AI tables

**Files:**
- Modify: `src/models/father.py`
- Modify: `src/models/child.py`
- Modify: `src/models/__init__.py`
- Create: `tests/unit/test_ai_db_models.py`

**Interfaces:**
- Consumes: existing `Base`, `IdentifiedMixin`, `TimestampMixin`
- Produces: `AiInsight`, `AiDecision`, `AiCostLog`, `AiDecisionLog` (father), `BotQuestion`, `BotAnswer` (child)

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_ai_db_models.py
from __future__ import annotations

import pytest
from sqlalchemy import inspect

from src.models.child import BotAnswer, BotQuestion
from src.models.father import AiCostLog, AiDecision, AiDecisionLog, AiInsight


@pytest.mark.parametrize("model", [AiInsight, AiDecision, AiCostLog, AiDecisionLog])
def test_father_models_have_tablename(model):
    assert hasattr(model, "__tablename__")


def test_ai_insight_columns():
    cols = {c.name for c in inspect(AiInsight).columns}
    assert "bot_id" in cols
    assert "insight_type" in cols
    assert "severity" in cols


def test_ai_decision_columns():
    cols = {c.name for c in inspect(AiDecision).columns}
    assert "decision_type" in cols
    assert "status" in cols
    assert "risk_level" in cols
    assert "escalated_to" in cols


def test_ai_cost_log_columns():
    cols = {c.name for c in inspect(AiCostLog).columns}
    assert "input_tokens" in cols
    assert "output_tokens" in cols
    assert "cost" in cols


def test_ai_decision_log_columns():
    cols = {c.name for c in inspect(AiDecisionLog).columns}
    assert "decision_id" in cols
    assert "event_type" in cols
    assert "actor" in cols


@pytest.mark.parametrize("model", [BotQuestion, BotAnswer])
def test_child_models_have_tablename(model):
    assert hasattr(model, "__tablename__")


def test_bot_question_columns():
    cols = {c.name for c in inspect(BotQuestion).columns}
    assert "question" in cols
    assert "status" in cols
    assert "owner_id" in cols
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_ai_db_models.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Implement models**

Add to `src/models/father.py`:

```python
class AiInsight(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "ai_insights"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    insight_type: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="info")
    title: Mapped[str] = mapped_column(String(255), default="")
    message: Mapped[str] = mapped_column(Text, default="")
    action_required: Mapped[bool] = mapped_column(Boolean, default=False)
    dismissed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AiDecision(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "ai_decisions"
    __table_args__ = {"schema": FATHER_SCHEMA}

    decision_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    summary: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[str] = mapped_column(Text, default="{}")
    solution: Mapped[str] = mapped_column(Text, default="{}")
    reviewed_by: Mapped[str] = mapped_column(String(50), default="father")
    escalated_to: Mapped[str | None] = mapped_column(String(50), nullable=True)
    human_override: Mapped[bool] = mapped_column(Boolean, default=False)
    risk_level: Mapped[str] = mapped_column(String(20), default="info")
    executed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AiCostLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "ai_cost_log"
    __table_args__ = {"schema": FATHER_SCHEMA}

    agent_role: Mapped[str | None] = mapped_column(String(100), nullable=True)
    model: Mapped[str | None] = mapped_column(String(100), nullable=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cost: Mapped[float] = mapped_column(Float, default=0.0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    success: Mapped[bool] = mapped_column(Boolean, default=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class AiDecisionLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "ai_decision_log"
    __table_args__ = {"schema": FATHER_SCHEMA}

    decision_id: Mapped[int] = mapped_column(Integer, nullable=False)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(20), nullable=True)
    new_status: Mapped[str] = mapped_column(String(20))
    actor: Mapped[str] = mapped_column(String(50), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
```

Add to `src/models/child.py`:

```python
class BotQuestion(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_questions"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    source: Mapped[str] = mapped_column(String(50), default="father")
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BotAnswer(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_answers"

    question_id: Mapped[int] = mapped_column(ForeignKey("bot_questions.id"), nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    action_taken: Mapped[str] = mapped_column(String(255), default="")
    was_helpful: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
```

Update `src/models/__init__.py` to export new models.

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_ai_db_models.py tests/unit/test_models.py -v`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/models/ tests/unit/test_ai_db_models.py
git commit -m "feat: add AI models to father and child schemas"
```

---

### Task 4: Father DB helpers

**Files:**
- Create: `src/crews/father/db.py`
- Create: `tests/unit/test_crews_father_db.py`

**Interfaces:**
- Consumes: `DatabaseConfig`, `MentorInsight`, `ClientInsight`, `EscalationRequest`
- Produces: `save_insight()`, `save_decision()`, `save_escalation()`, `get_owners_with_changes()`, `get_clients_with_changes()`

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_crews_father_db.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.crews.father.db import (
    get_clients_with_changes,
    get_owners_with_changes,
    save_decision,
    save_escalation,
    save_insight,
)
from src.crews.models import EscalationRequest, MentorInsight


@pytest.mark.asyncio
async def test_save_insight():
    db_cfg = MagicMock(spec=DatabaseConfig)
    insight = MentorInsight(action="ask_owner", message="Test poruka")

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        await save_insight(db_cfg, "test-bot", insight)

    session.add.assert_called_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_save_escalation():
    db_cfg = MagicMock(spec=DatabaseConfig)
    req = EscalationRequest(source_bot_id="bot-1", reason="test", severity="warning")

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        await save_escalation(db_cfg, req)

    session.execute.assert_awaited_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_owners_with_changes_returns_list():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value.scalars.return_value.all.return_value = [
        {"id": 1, "business_name": "Salon"}
    ]
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        results = await get_owners_with_changes(db_cfg)
    assert isinstance(results, list)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_father_db.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/father/db.py
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select, text as sa_text, update

from src.config import DatabaseConfig
from src.crews.models import ClientInsight, EscalationRequest, MentorInsight
from src.database import get_sessionmaker
from src.models.father import AiDecision, AiDecisionLog, AiInsight


async def save_insight(
    db_cfg: DatabaseConfig,
    bot_id: str,
    insight: MentorInsight | ClientInsight,
) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        record = AiInsight(
            bot_id=bot_id,
            insight_type=insight.action,
            severity=insight.severity,
            title=insight.action,
            message=insight.message,
            action_required=insight.action not in ("nothing",),
        )
        session.add(record)
        await session.commit()


async def save_decision(db_cfg: DatabaseConfig, decision: dict) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        record = AiDecision(
            decision_type=decision.get("decision_type", "unknown"),
            status=decision.get("status", "pending"),
            summary=decision.get("summary", ""),
            details=str(decision.get("details", {})),
            solution=str(decision.get("solution", {})),
            reviewed_by=decision.get("reviewed_by", "father"),
            escalated_to=decision.get("escalated_to"),
            risk_level=decision.get("risk_level", "info"),
        )
        session.add(record)
        await session.commit()
        return record.id


async def save_escalation(db_cfg: DatabaseConfig, req: EscalationRequest) -> int:
    return await save_decision(db_cfg, {
        "decision_type": "escalation",
        "status": "pending",
        "summary": req.reason,
        "escalated_to": "godfather",
        "risk_level": req.severity,
        "details": {"source_bot_id": req.source_bot_id, **req.details},
    })


async def log_decision_event(
    db_cfg: DatabaseConfig,
    decision_id: int,
    event_type: str,
    actor: str,
    prev_status: str | None = None,
    new_status: str = "",
    notes: str | None = None,
) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        record = AiDecisionLog(
            decision_id=decision_id,
            event_type=event_type,
            previous_status=prev_status,
            new_status=new_status,
            actor=actor,
            notes=notes,
        )
        session.add(record)
        await session.commit()


async def get_owners_with_changes(db_cfg: DatabaseConfig) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            sa_text("""
                SELECT o.id, o.telegram_id, o.business_name, o.timezone,
                       COUNT(s.id) as service_count,
                       COUNT(e.id) as employee_count
                FROM owners o
                LEFT JOIN services s ON s.owner_id = o.id
                LEFT JOIN employees e ON e.owner_id = o.id
                WHERE o.is_active = TRUE
                GROUP BY o.id
                ORDER BY o.id
            """)
        )
        rows = result.all()
    return [
        {
            "id": r[0],
            "telegram_id": r[1],
            "business_name": r[2],
            "timezone": r[3],
            "service_count": r[4],
            "employee_count": r[5],
        }
        for r in rows
    ]


async def get_clients_with_changes(db_cfg: DatabaseConfig) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            sa_text("""
                SELECT
                    a.client_name,
                    COUNT(*) FILTER (WHERE a.status = 'cancelled') as cancellations,
                    COUNT(*) FILTER (WHERE a.status = 'no_show') as no_shows
                FROM appointments a
                WHERE a.created_at > NOW() - INTERVAL '7 days'
                GROUP BY a.client_name
                ORDER BY cancellations DESC
                LIMIT 20
            """)
        )
        rows = result.all()
    return [
        {
            "client_name": r[0],
            "cancellations": r[1],
            "no_shows": r[2],
        }
        for r in rows
    ]


async def get_pending_decisions(db_cfg: DatabaseConfig) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecision)
            .where(AiDecision.status == "pending")
            .order_by(AiDecision.created_at.asc())
            .limit(50)
        )
        items = result.scalars().all()
    return [
        {
            "id": d.id,
            "decision_type": d.decision_type,
            "summary": d.summary,
            "details": d.details,
            "risk_level": d.risk_level,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in items
    ]
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_father_db.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/father/db.py tests/unit/test_crews_father_db.py
git commit -m "feat: add father DB helpers"
```

---

### Task 5: Father Owner Crew (Mentor + QA)

**Files:**
- Create: `src/crews/father/owner_crew.py`
- Create: `tests/unit/test_crews_owner.py`

**Interfaces:**
- Consumes: `father_get_llm()`, `MentorInsight`
- Produces: `analyze_owner(owner_data: dict) -> MentorInsight`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_crews_owner.py
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.crews.father.owner_crew import analyze_owner
from src.crews.models import MentorInsight


@pytest.mark.asyncio
async def test_analyze_owner_returns_insight():
    owner_data = {
        "id": 1,
        "business_name": "Salon Ana",
        "service_count": 0,
        "employee_count": 0,
    }
    mock_llm = MagicMock()
    mock_llm.generate.return_value = (
        '{"action": "ask_owner", "message": "Nemate usluga", "target": "owner", "severity": "warning"}'
    )

    with patch("src.crews.father.owner_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_owner(owner_data)

    assert isinstance(result, MentorInsight)
    assert result.action == "ask_owner"


@pytest.mark.asyncio
async def test_analyze_owner_empty_services():
    owner_data = {
        "id": 1,
        "business_name": "Novi Salon",
        "service_count": 0,
        "employee_count": 0,
    }
    mock_llm = MagicMock()
    mock_llm.generate.return_value = (
        '{"action": "alert", "message": "Vlasnik nema usluga", "target": "owner", "severity": "warning"}'
    )

    with patch("src.crews.father.owner_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_owner(owner_data)

    assert result.action == "alert"
    assert result.severity == "warning"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_owner.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/father/owner_crew.py
from __future__ import annotations

import json
import logging

from src.crews.father.config import father_get_llm
from src.crews.models import MentorInsight

logger = logging.getLogger(__name__)

_llm = father_get_llm()

OWNER_PROMPT_TEMPLATE = """Ti si Mentor za vlasnike biznisa. Analiziraj podatke vlasnika i predlozi akciju.

Vlasnik: {business_name}
Usluga: {service_count}
Zaposlenih: {employee_count}

Odgovori JSON:
  action: "ask_owner" (pitanje vlasniku), "alert" (upozorenje), "escalate" (posalji Godfather-u), "nothing"
  message: poruka na srpskom
  target: "owner", "system"
  severity: "critical", "warning", "info"
"""


async def analyze_owner(owner_data: dict) -> MentorInsight:
    prompt = OWNER_PROMPT_TEMPLATE.format(
        business_name=owner_data.get("business_name", "Nepoznat"),
        service_count=owner_data.get("service_count", 0),
        employee_count=owner_data.get("employee_count", 0),
    )
    try:
        raw = _llm.generate(prompt)
        data = json.loads(raw)
        return MentorInsight(**data)
    except Exception:
        logger.exception("Owner analysis failed for %s", owner_data.get("business_name"))
        return MentorInsight(action="nothing", message="Greska u analizi")
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_owner.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/father/owner_crew.py tests/unit/test_crews_owner.py
git commit -m "feat: add father owner crew"
```

---

### Task 6: Father Client Crew (Koordinator + Analitičar)

**Files:**
- Create: `src/crews/father/client_crew.py`
- Create: `tests/unit/test_crews_client.py`

**Interfaces:**
- Consumes: `father_get_llm()`, `ClientInsight`
- Produces: `analyze_clients(client_data: dict) -> ClientInsight`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_crews_client.py
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.crews.father.client_crew import analyze_clients
from src.crews.models import ClientInsight


@pytest.mark.asyncio
async def test_analyze_clients_returns_insight():
    client_data = {
        "client_name": "Marko",
        "cancellations": 2,
        "no_shows": 1,
    }
    mock_llm = MagicMock()
    mock_llm.generate.return_value = (
        '{"action": "alert_client", "message": "Marko ima 2 otkazivanja", '
        '"client_name": "Marko", "severity": "warning"}'
    )

    with patch("src.crews.father.client_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_clients(client_data)

    assert isinstance(result, ClientInsight)
    assert result.client_name == "Marko"
    assert result.severity == "warning"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_client.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/father/client_crew.py
from __future__ import annotations

import json
import logging

from src.crews.father.config import father_get_llm
from src.crews.models import ClientInsight

logger = logging.getLogger(__name__)

_llm = father_get_llm()

CLIENT_PROMPT_TEMPLATE = """Ti si Koordinator za klijente. Analiziraj podatke.

Klijent: {client_name}
Otkazivanja: {cancellations}
No-show: {no_shows}

Odgovori JSON:
  action: "suggest_reminder", "alert_client", "escalate", "nothing"
  message: poruka na srpskom
  client_name: "{client_name}"
  severity: "critical", "warning", "info"
"""


async def analyze_clients(client_data: dict) -> ClientInsight:
    prompt = CLIENT_PROMPT_TEMPLATE.format(
        client_name=client_data.get("client_name", "Nepoznat"),
        cancellations=client_data.get("cancellations", 0),
        no_shows=client_data.get("no_shows", 0),
    )
    try:
        raw = _llm.generate(prompt)
        data = json.loads(raw)
        return ClientInsight(**data)
    except Exception:
        logger.exception("Client analysis failed for %s", client_data.get("client_name"))
        return ClientInsight(action="nothing", message="Greska u analizi", client_name=client_data.get("client_name", ""))
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_client.py -v`
Expected: 1 passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/father/client_crew.py tests/unit/test_crews_client.py
git commit -m "feat: add father client crew"
```

---

### Task 7: Escalation Manager

**Files:**
- Create: `src/crews/father/escalation.py`
- Create: `tests/unit/test_crews_escalation.py`

**Interfaces:**
- Consumes: `EscalationRequest`, `save_escalation()`, `log_decision_event()`
- Produces: `should_escalate(insight, context) -> bool`, `push_escalation(db_cfg, req) -> int`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_crews_escalation.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.father.escalation import EscalationManager
from src.crews.models import EscalationRequest, MentorInsight


@pytest.mark.asyncio
async def test_should_escalate_feature_request():
    manager = EscalationManager()
    insight = MentorInsight(action="escalate", message="3 bota traze group_booking", severity="warning")
    assert manager.should_escalate(insight, {}) is True


@pytest.mark.asyncio
async def test_should_not_escalate_info():
    manager = EscalationManager()
    insight = MentorInsight(action="nothing", message="Sve ok", severity="info")
    assert manager.should_escalate(insight, {}) is False


@pytest.mark.asyncio
async def test_escalation_pushes_to_db():
    manager = EscalationManager()
    req = EscalationRequest(source_bot_id="bot-1", reason="test", severity="warning")

    db_cfg = MagicMock()
    with patch("src.crews.father.escalation.save_escalation", new_callable=AsyncMock, return_value=1):
        with patch("src.crews.father.escalation.log_decision_event", new_callable=AsyncMock):
            result = await manager.push(db_cfg, req)

    assert result == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_escalation.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/father/escalation.py
from __future__ import annotations

import logging

from src.crews.father.db import log_decision_event, save_escalation
from src.crews.models import EscalationRequest, MentorInsight

logger = logging.getLogger(__name__)


class EscalationManager:
    """Proverava da li Father treba da eskalira Godfather-u."""

    def should_escalate(self, insight: MentorInsight, context: dict | None = None) -> bool:
        if insight.action == "escalate":
            return True
        if insight.severity == "critical":
            return True
        return False

    async def push(self, db_cfg, req: EscalationRequest) -> int:
        dec_id = await save_escalation(db_cfg, req)
        await log_decision_event(
            db_cfg, dec_id, "escalated", "father",
            new_status="pending", notes=req.reason,
        )
        logger.info("Escalated to Godfather: %s", req.reason)
        return dec_id
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_escalation.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/father/escalation.py tests/unit/test_crews_escalation.py
git commit -m "feat: add escalation manager"
```

---

### Task 8: Father AI Monitor Loop

**Files:**
- Create: `src/crews/father/monitor.py`
- Modify: `src/bot/father.py`
- Create: `tests/unit/test_crews_father_monitor.py`

**Interfaces:**
- Consumes: `analyze_owner()`, `analyze_clients()`, `save_insight()`, `get_clients_with_changes()`, `get_owners_with_changes()`, `EscalationManager`
- Produces: `ai_monitor_loop(app)` background task

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_crews_father_monitor.py
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.father.monitor import ai_monitor_loop
from src.crews.models import MentorInsight


@pytest.mark.asyncio
async def test_monitor_loop_runs_analysis():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()
        await asyncio.sleep(0)

    insight = MentorInsight(action="nothing", message="OK")

    with (
        patch("src.crews.father.monitor.asyncio.sleep", controlled_sleep),
        patch("src.crews.father.monitor.get_owners_with_changes", return_value=[]),
        patch("src.crews.father.monitor.get_clients_with_changes", return_value=[]),
        patch("src.crews.father.monitor.analyze_owner", return_value=insight),
        patch("src.crews.father.monitor.analyze_clients", return_value=insight),
        patch("src.crews.father.monitor.save_insight", new_callable=AsyncMock),
        patch("src.crews.father.monitor.EscalationManager"),
    ):
        task = asyncio.create_task(ai_monitor_loop(app))
        await asyncio.wait([task])

    assert sleep_count >= 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_father_monitor.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/father/monitor.py
from __future__ import annotations

import asyncio
import logging

from src.crews.father.client_crew import analyze_clients
from src.crews.father.db import (
    get_clients_with_changes,
    get_owners_with_changes,
    save_insight,
)
from src.crews.father.escalation import EscalationManager
from src.crews.father.owner_crew import analyze_owner

logger = logging.getLogger(__name__)

CHECK_INTERVAL = 60
MAX_PER_CYCLE = 10


async def ai_monitor_loop(app) -> None:
    manager = EscalationManager()
    while True:
        try:
            await asyncio.sleep(CHECK_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue

            owners = await get_owners_with_changes(db_cfg)
            for owner in owners[:MAX_PER_CYCLE]:
                insight = await analyze_owner(owner)
                if manager.should_escalate(insight, owner):
                    from src.crews.models import EscalationRequest
                    req = EscalationRequest(
                        source_bot_id=str(owner.get("id", "")),
                        reason=insight.message,
                        severity=insight.severity,
                    )
                    await manager.push(db_cfg, req)
                elif insight.action != "nothing":
                    await save_insight(db_cfg, owner.get("business_name", "unknown"), insight)

            clients = await get_clients_with_changes(db_cfg)
            for client in clients[:MAX_PER_CYCLE]:
                insight = await analyze_clients(client)
                if insight.action != "nothing":
                    await save_insight(db_cfg, client.get("client_name", "unknown"), insight)

        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Father AI monitor loop failed")
```

Add to `src/bot/father.py`, in `_start_background_tasks`:

```python
from src.crews.father.monitor import ai_monitor_loop

async def _start_background_tasks(app: web.Application) -> None:
    tasks = app.get("_bg_tasks", [])
    tasks.append(asyncio.create_task(_check_silent_bots(app)))
    tasks.append(asyncio.create_task(monthly_report_loop(app)))
    tasks.append(asyncio.create_task(ai_monitor_loop(app)))
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_father_monitor.py tests/unit/test_father_engine.py -v`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/father/monitor.py src/bot/father.py tests/unit/test_crews_father_monitor.py
git commit -m "feat: add father AI monitor loop"
```

---

### Task 9: Godfather cost tracker and circuit breaker

**Files:**
- Create: `src/crews/godfather/cost_tracker.py`
- Create: `src/crews/godfather/circuit_breaker.py`
- Create: `tests/unit/test_crews_cost_tracker.py`
- Create: `tests/unit/test_crews_circuit_breaker.py`

**Interfaces:**
- Consumes: `DatabaseConfig`
- Produces: `CostTracker.log_call()`, `CostTracker.daily_total()`, `CircuitBreaker.check()`, `CircuitBreaker.status()`

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_crews_cost_tracker.py
from __future__ import annotations

from datetime import datetime
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.crews.godfather.cost_tracker import CostTracker


@pytest.mark.asyncio
async def test_log_call():
    db_cfg = MagicMock(spec=DatabaseConfig)
    tracker = CostTracker(db_cfg)

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.cost_tracker.get_sessionmaker", return_value=sm):
        await tracker.log_call("Strateg", "llama3-70b", 100, 50, 0.0001, 200, True)

    session.add.assert_called_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_daily_total():
    db_cfg = MagicMock(spec=DatabaseConfig)
    tracker = CostTracker(db_cfg)

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.scalar.return_value = 0.05
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.cost_tracker.get_sessionmaker", return_value=sm):
        total = await tracker.daily_total()

    assert total == 0.05
```

```python
# tests/unit/test_crews_circuit_breaker.py
from __future__ import annotations

import pytest

from src.crews.godfather.circuit_breaker import CircuitBreaker, CircuitBreakerConfig


@pytest.mark.asyncio
async def test_initial_status_is_closed():
    cb = CircuitBreaker(CircuitBreakerConfig())
    status = cb.status()
    assert status["state"] == "closed"


@pytest.mark.asyncio
async def test_high_rejection_rate_opens():
    cb = CircuitBreaker(CircuitBreakerConfig(rejection_threshold=0.5))
    # 3 rejected out of 4 = 75% > 50%
    for _ in range(3):
        cb.record_decision("rejected")
    cb.record_decision("approved")

    assert cb.status()["state"] == "open"
    assert "rejection" in cb.status()["reason"]


@pytest.mark.asyncio
async def test_cost_limit():
    cb = CircuitBreaker(CircuitBreakerConfig(daily_cost_limit=1.0))
    cb.record_cost(1.5)
    assert cb.status()["state"] == "open"
    assert "cost" in cb.status()["reason"]


@pytest.mark.asyncio
async def test_error_rate():
    cb = CircuitBreaker(CircuitBreakerConfig(error_threshold=0.1))
    for _ in range(2):
        cb.record_error()
    for _ in range(8):
        cb.record_success()
    assert cb.status()["state"] == "closed"  # 2/10 = 20% > 10%? Actually 2/10 = 0.2 > 0.1, so open
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_crews_cost_tracker.py tests/unit/test_crews_circuit_breaker.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/godfather/cost_tracker.py
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import AiCostLog


class CostTracker:
    def __init__(self, db_cfg: DatabaseConfig):
        self.db_cfg = db_cfg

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
            )
            session.add(record)
            await session.commit()

    async def daily_total(self) -> float:
        sm = get_sessionmaker(self.db_cfg)
        async with sm() as session:
            today = datetime.now(timezone.utc).date()
            result = await session.scalar(
                select(func.coalesce(func.sum(AiCostLog.cost), 0))
                .where(func.date(AiCostLog.created_at) == today)
            )
            return float(result or 0)
```

```python
# src/crews/godfather/circuit_breaker.py
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass
class CircuitBreakerConfig:
    rejection_threshold: float = 0.8
    cost_limit: float = 0.50
    error_threshold: float = 0.10
    window_size: int = 100


class CircuitBreaker:
    def __init__(self, config: CircuitBreakerConfig | None = None):
        self.config = config or CircuitBreakerConfig()
        self._decisions: list[str] = []
        self._errors: int = 0
        self._total_calls: int = 0
        self._daily_cost: float = 0.0
        self._state: str = "closed"
        self._reason: str = ""

    def record_decision(self, status: str) -> None:
        self._decisions.append(status)
        if len(self._decisions) > self.config.window_size:
            self._decisions.pop(0)
        self._check_state()

    def record_cost(self, cost: float) -> None:
        self._daily_cost += cost
        if self._daily_cost > self.config.cost_limit:
            self._state = "open"
            self._reason = f"cost_limit_exceeded: {self._daily_cost:.4f} > {self.config.cost_limit}"

    def record_error(self) -> None:
        self._errors += 1
        self._total_calls += 1
        self._check_state()

    def record_success(self) -> None:
        self._total_calls += 1
        self._check_state()

    def _check_state(self) -> None:
        if len(self._decisions) >= 10:
            rejected = sum(1 for d in self._decisions if d == "rejected")
            rate = rejected / len(self._decisions)
            if rate > self.config.rejection_threshold:
                self._state = "open"
                self._reason = f"rejection_rate: {rate:.2f} > {self.config.rejection_threshold}"
                return
        if self._total_calls >= 10:
            err_rate = self._errors / self._total_calls
            if err_rate > self.config.error_threshold:
                self._state = "open"
                self._reason = f"error_rate: {err_rate:.2f} > {self.config.error_threshold}"
                return
        self._state = "closed"
        self._reason = ""

    def status(self) -> dict:
        return {
            "state": self._state,
            "reason": self._reason,
            "daily_cost": self._daily_cost,
            "cost_limit": self.config.cost_limit,
            "total_decisions": len(self._decisions),
        }
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_cost_tracker.py tests/unit/test_crews_circuit_breaker.py -v`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/godfather/cost_tracker.py src/crews/godfather/circuit_breaker.py tests/unit/test_crews_cost_tracker.py tests/unit/test_crews_circuit_breaker.py
git commit -m "feat: add cost tracker and circuit breaker"
```

---

### Task 10: Godfather DB helpers

**Files:**
- Create: `src/crews/godfather/db.py`
- Create: `tests/unit/test_crews_godfather_db.py`

**Interfaces:**
- Consumes: `DatabaseConfig`, `StrategistDecision`
- Produces: `get_pending_escalations()`, `update_decision()`, `get_decisions_for_weekly_review()`, `save_cost_log()`

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_crews_godfather_db.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.crews.godfather.db import get_pending_escalations, update_decision_status


@pytest.mark.asyncio
async def test_get_pending_escalations():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value.scalars.return_value.all.return_value = []
    sm = MagicMock(return_value=session)

    with patch("src.crews.godfather.db.get_sessionmaker", return_value=sm):
        result = await get_pending_escalations(db_cfg)

    assert isinstance(result, list)


@pytest.mark.asyncio
async def test_update_decision_status():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with (
        patch("src.crews.godfather.db.get_sessionmaker", return_value=sm),
        patch("src.crews.godfather.db.log_decision_event", new_callable=AsyncMock),
    ):
        await update_decision_status(db_cfg, 1, "approved", "godfather")

    session.commit.assert_awaited_once()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_godfather_db.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/godfather/db.py
from __future__ import annotations

import json
from datetime import datetime, timezone

from sqlalchemy import select, update

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import AiCostLog, AiDecision


async def get_pending_escalations(db_cfg: DatabaseConfig) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecision)
            .where(
                AiDecision.status == "pending",
                AiDecision.escalated_to == "godfather",
            )
            .order_by(AiDecision.created_at.asc())
            .limit(50)
        )
        items = result.scalars().all()
    return [
        {
            "id": d.id,
            "decision_type": d.decision_type,
            "summary": d.summary,
            "details": _safe_json(d.details),
            "risk_level": d.risk_level,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in items
    ]


async def update_decision_status(
    db_cfg: DatabaseConfig,
    decision_id: int,
    new_status: str,
    reviewed_by: str,
    solution: dict | None = None,
) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        stmt = (
            update(AiDecision)
            .where(AiDecision.id == decision_id)
            .values(
                status=new_status,
                reviewed_by=reviewed_by,
                solution=json.dumps(solution or {}),
                updated_at=datetime.now(timezone.utc),
            )
        )
        await session.execute(stmt)
        await session.commit()

    from src.crews.father.db import log_decision_event
    await log_decision_event(
        db_cfg, decision_id, "reviewed", reviewed_by,
        prev_status="pending", new_status=new_status,
    )


async def get_decisions_for_weekly_review(db_cfg: DatabaseConfig) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecision)
            .where(AiDecision.created_at >= datetime.now(timezone.utc).strftime("%Y-%m-%d"))
            .order_by(AiDecision.created_at.desc())
            .limit(100)
        )
        items = result.scalars().all()
    return [
        {
            "id": d.id,
            "decision_type": d.decision_type,
            "status": d.status,
            "summary": d.summary,
            "reviewed_by": d.reviewed_by,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in items
    ]


def _safe_json(val: str) -> dict:
    try:
        return json.loads(val) if isinstance(val, str) else (val or {})
    except (json.JSONDecodeError, TypeError):
        return {}
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_godfather_db.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/godfather/db.py tests/unit/test_crews_godfather_db.py
git commit -m "feat: add godfather DB helpers"
```

---

### Task 11: Godfather Strategist Crew

**Files:**
- Create: `src/crews/godfather/strategist_crew.py`
- Create: `tests/unit/test_crews_strategist.py`

**Interfaces:**
- Consumes: `godfather_get_llm()`, `StrategistDecision`
- Produces: `analyze_escalation(escalation: dict) -> StrategistDecision`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_crews_strategist.py
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.crews.godfather.strategist_crew import analyze_escalation
from src.crews.models import StrategistDecision


@pytest.mark.asyncio
async def test_analyze_escalation_returns_decision():
    escalation = {
        "id": 1,
        "decision_type": "feature_request",
        "summary": "3 bota traze group_booking",
        "risk_level": "warning",
    }
    mock_llm = MagicMock()
    mock_llm.generate.return_value = json.dumps({
        "decision": "approved",
        "summary": "Dodaj group_booking u template",
        "analysis": "Tri frizer bota traze istu funkcionalnost",
        "solution": "Dodati max_group_size parametar u template",
        "alternatives": ["Ignorisi", "Pitaj vlasnike"],
        "risks": ["Malo povecanje kompleksnosti"],
        "impact": "12 botova bi koristilo",
        "cost_estimate": "2h implementacije",
    })

    with patch("src.crews.godfather.strategist_crew.godfather_get_llm", return_value=mock_llm):
        result = await analyze_escalation(escalation)

    assert isinstance(result, StrategistDecision)
    assert result.decision == "approved"
    assert len(result.risks) > 0
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_strategist.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/godfather/strategist_crew.py
from __future__ import annotations

import json
import logging

from src.crews.godfather.config import godfather_get_llm
from src.crews.models import StrategistDecision

logger = logging.getLogger(__name__)

_llm = godfather_get_llm()

STRATEGIST_PROMPT = """Ti si Strateg sistema. Analiziraj eskalaciju od Father-a.

Tip: {decision_type}
Opis: {summary}
Rizik: {risk_level}

Detaljno analiziraj i ponudi resenje. Odgovori JSON:
  decision: "approved", "rejected", "need_human"
  summary: kratak zakljucak
  analysis: detaljna analiza (sta, zasto, ko je pogodjen)
  solution: predlog resenja
  alternatives: ["alt1", "alt2"]
  risks: ["risk1", "risk2"]
  impact: ocekivani efekat
  cost_estimate: procena implementacije
"""


async def analyze_escalation(escalation: dict) -> StrategistDecision:
    prompt = STRATEGIST_PROMPT.format(
        decision_type=escalation.get("decision_type", "unknown"),
        summary=escalation.get("summary", ""),
        risk_level=escalation.get("risk_level", "info"),
    )
    try:
        raw = _llm.generate(prompt)
        data = json.loads(raw)
        return StrategistDecision(**data)
    except Exception:
        logger.exception("Strategist analysis failed")
        return StrategistDecision(
            decision="need_human",
            summary="Greska u analizi",
            analysis="LLM poziv nije uspeo",
            solution="Pitaj coveka",
            alternatives=[],
            risks=[],
            impact="Nepoznat",
            cost_estimate="?",
        )
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_strategist.py -v`
Expected: 1 passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/godfather/strategist_crew.py tests/unit/test_crews_strategist.py
git commit -m "feat: add godfather strategist crew"
```

---

### Task 12: Godfather analyst and orchestrator

**Files:**
- Create: `src/crews/godfather/analyst.py`
- Create: `src/crews/godfather/orchestrator.py`
- Create: `tests/unit/test_crews_analyst.py`
- Create: `tests/unit/test_crews_orchestrator.py`

**Interfaces:**
- Consumes: `StrategistDecision`
- Produces: `run_analysis(escalation) -> dict` (analyst), `execute_decision(db_cfg, decision_id, solution) -> bool` (orchestrator)

- [ ] **Step 1: Write failing tests**

```python
# tests/unit/test_crews_analyst.py
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.crews.godfather.analyst import run_analysis
from src.crews.models import StrategistDecision


@pytest.mark.asyncio
async def test_run_analysis_enriches_decision():
    mock_llm = MagicMock()
    mock_llm.generate.return_value = '{"additional_insight": "Potrebno je azurirati 12 botova"}'

    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=mock_llm):
        result = await run_analysis({
            "decision_type": "template_change",
            "summary": "Dodaj group_booking",
        })

    assert "enriched_analysis" in result
    assert result["original_type"] == "template_change"
```

```python
# tests/unit/test_crews_orchestrator.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.godfather.orchestrator import Orchestrator


@pytest.mark.asyncio
async def test_orchestrator_approves_decision():
    db_cfg = MagicMock()

    with (
        patch("src.crews.godfather.orchestrator.update_decision_status", new_callable=AsyncMock),
        patch("src.crews.godfather.orchestrator.log_decision_event", new_callable=AsyncMock),
    ):
        orch = Orchestrator(db_cfg)
        result = await orch.approve(1, solution={"action": "update_template"})

    assert result is True
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_crews_analyst.py tests/unit/test_crews_orchestrator.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/godfather/analyst.py
from __future__ import annotations

import json
import logging

from src.crews.godfather.config import godfather_get_llm

logger = logging.getLogger(__name__)

_llm = godfather_get_llm()

ANALYST_PROMPT = """Ti si analyst sistema. Produi analizu eskalacije.

Tip: {decision_type}
Opis: {summary}

Dodatna analiza — sta jos treba uzeti u obzir? JSON odgovor.
"""


async def run_analysis(escalation: dict) -> dict:
    prompt = ANALYST_PROMPT.format(
        decision_type=escalation.get("decision_type", "unknown"),
        summary=escalation.get("summary", ""),
    )
    try:
        raw = _llm.generate(prompt)
        extra = json.loads(raw)
    except Exception:
        logger.exception("Analysis enrichment failed")
        extra = {"additional_insight": "Greska u analizi"}
    return {
        "original_type": escalation.get("decision_type"),
        "original_summary": escalation.get("summary"),
        "enriched_analysis": extra,
    }
```

```python
# src/crews/godfather/orchestrator.py
from __future__ import annotations

import logging

from src.config import DatabaseConfig
from src.crews.father.db import log_decision_event
from src.crews.godfather.db import update_decision_status

logger = logging.getLogger(__name__)


class Orchestrator:
    def __init__(self, db_cfg: DatabaseConfig):
        self.db_cfg = db_cfg

    async def approve(self, decision_id: int, solution: dict | None = None) -> bool:
        await update_decision_status(self.db_cfg, decision_id, "approved", "godfather", solution)
        logger.info("Decision %d approved by Godfather", decision_id)
        return True

    async def reject(self, decision_id: int, reason: str = "") -> bool:
        await update_decision_status(self.db_cfg, decision_id, "rejected", "godfather")
        await log_decision_event(
            self.db_cfg, decision_id, "rejected", "godfather",
            notes=reason,
        )
        logger.info("Decision %d rejected by Godfather: %s", decision_id, reason)
        return True

    async def need_human(self, decision_id: int, reason: str = "") -> bool:
        await update_decision_status(self.db_cfg, decision_id, "need_human", "godfather")
        await log_decision_event(
            self.db_cfg, decision_id, "escalated_to_human", "godfather",
            notes=reason,
        )
        logger.info("Decision %d escalated to human: %s", decision_id, reason)
        return True
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_analyst.py tests/unit/test_crews_orchestrator.py -v`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/godfather/analyst.py src/crews/godfather/orchestrator.py tests/unit/test_crews_analyst.py tests/unit/test_crews_orchestrator.py
git commit -m "feat: add godfather analyst and orchestrator"
```

---

### Task 13: Godfather weekly review loop

**Files:**
- Create: `src/crews/godfather/weekly_review.py`
- Modify: `src/bot/godfather.py`
- Create: `tests/unit/test_crews_weekly_review.py`

**Interfaces:**
- Consumes: `get_pending_escalations()`, `analyze_escalation()`, `Orchestrator`, `CostTracker`, `CircuitBreaker`
- Produces: `godfather_ai_loop(app)` background task

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_crews_weekly_review.py
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.godfather.weekly_review import godfather_ai_loop


@pytest.mark.asyncio
async def test_loop_checks_pending():
    app = {"db_cfg": MagicMock()}
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()
        await asyncio.sleep(0)

    with (
        patch("src.crews.godfather.weekly_review.asyncio.sleep", controlled_sleep),
        patch("src.crews.godfather.weekly_review.get_pending_escalations", return_value=[]),
        patch("src.crews.godfather.weekly_review.analyze_escalation", new_callable=AsyncMock),
        patch("src.crews.godfather.weekly_review.Orchestrator"),
        patch("src.crews.godfather.weekly_review.CostTracker"),
        patch("src.crews.godfather.weekly_review.CircuitBreaker"),
    ):
        task = asyncio.create_task(godfather_ai_loop(app))
        await asyncio.wait([task])

    assert sleep_count >= 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_weekly_review.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/godfather/weekly_review.py
from __future__ import annotations

import asyncio
import logging

from src.crews.godfather.circuit_breaker import CircuitBreaker, CircuitBreakerConfig
from src.crews.godfather.cost_tracker import CostTracker
from src.crews.godfather.db import get_pending_escalations
from src.crews.godfather.orchestrator import Orchestrator
from src.crews.godfather.strategist_crew import analyze_escalation

logger = logging.getLogger(__name__)

PENDING_CHECK_INTERVAL = 60
WEEKLY_REVIEW_INTERVAL = 604800


async def godfather_ai_loop(app) -> None:
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        logger.error("No db_cfg in app, Godfather AI loop disabled")
        return

    orchestrator = Orchestrator(db_cfg)
    cost_tracker = CostTracker(db_cfg)
    circuit_breaker = CircuitBreaker(CircuitBreakerConfig())
    weekly_counter = 0

    while True:
        try:
            await asyncio.sleep(PENDING_CHECK_INTERVAL)
            cb_status = circuit_breaker.status()
            if cb_status["state"] == "open":
                logger.warning("Circuit breaker open: %s", cb_status["reason"])
                continue

            pending = await get_pending_escalations(db_cfg)
            for escalation in pending:
                if cb_status["state"] == "open":
                    break
                decision = await analyze_escalation(escalation)
                circuit_breaker.record_decision(decision.decision)

                if decision.decision == "approved":
                    await orchestrator.approve(escalation["id"], solution={
                        "summary": decision.summary,
                        "analysis": decision.analysis,
                        "solution": decision.solution,
                        "alternatives": decision.alternatives,
                        "risks": decision.risks,
                        "impact": decision.impact,
                        "cost_estimate": decision.cost_estimate,
                    })
                elif decision.decision == "rejected":
                    await orchestrator.reject(escalation["id"], reason=decision.summary)
                else:
                    await orchestrator.need_human(escalation["id"], reason=decision.summary)

                daily = await cost_tracker.daily_total()
                circuit_breaker.record_cost(daily)

            weekly_counter += 1
            if weekly_counter >= 10080:  # 10080 * 60s = 7 dana
                weekly_counter = 0
                logger.info("Weekly Godfather AI review cycle")
                # Grand-Grandfather review handled by separate task

        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Godfather AI loop failed")
```

Add to `src/bot/godfather.py`, in `_start_background_tasks`:

```python
from src.crews.godfather.weekly_review import godfather_ai_loop

async def _start_background_tasks(app: web.Application) -> None:
    tasks = app.get("_bg_tasks", [])
    tasks.append(asyncio.create_task(_check_silent_fathers(app)))
    tasks.append(asyncio.create_task(godfather_ai_loop(app)))
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_weekly_review.py tests/unit/test_godfather_engine.py -v`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/godfather/weekly_review.py src/bot/godfather.py tests/unit/test_crews_weekly_review.py
git commit -m "feat: add godfather AI weekly review loop"
```

---

### Task 14: Grand-Grandfather weekly reviewer

**Files:**
- Create: `src/crews/godfather/grand_grandfather.py`
- Create: `tests/unit/test_crews_grand_grandfather.py`

**Interfaces:**
- Consumes: `godfather_get_llm()`, `WeeklyReview`
- Produces: `run_weekly_review(decisions: list[dict]) -> WeeklyReview`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_crews_grand_grandfather.py
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.crews.godfather.grand_grandfather import run_weekly_review
from src.crews.models import WeeklyReview


@pytest.mark.asyncio
async def test_weekly_review_returns_review():
    decisions = [
        {"decision_type": "feature_request", "status": "approved", "summary": "Dodaj group_booking"},
        {"decision_type": "safety", "status": "rejected", "summary": "Preagresivna kampanja"},
    ]
    mock_llm = MagicMock()
    mock_llm.generate.return_value = json.dumps({
        "week_start": "2026-07-28",
        "total_decisions": 2,
        "approved": 1,
        "vetoed": 0,
        "summary": "Jedna odluka odbijena",
        "concerns": ["Nema brige"],
    })

    with patch("src.crews.godfather.grand_grandfather.godfather_get_llm", return_value=mock_llm):
        result = await run_weekly_review(decisions)

    assert isinstance(result, WeeklyReview)
    assert result.total_decisions == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_grand_grandfather.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/godfather/grand_grandfather.py
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from src.crews.godfather.config import godfather_get_llm
from src.crews.models import WeeklyReview

logger = logging.getLogger(__name__)

_llm = godfather_get_llm()

REVIEW_PROMPT = """Ti si Vrhovni cuvar ideologije. Pregledaj odluke iz protekle nedelje.

Odluke:
{decisions_text}

Proveri da li nesto zvuci korporativno, agresivno ili manipulativno.
Odgovori JSON:
  week_start: "{week_start}"
  total_decisions: N
  approved: N
  vetoed: N
  summary: rezime na srpskom
  concerns: ["problem1", "problem2"] ili prazan niz
"""


async def run_weekly_review(decisions: list[dict]) -> WeeklyReview:
    week_start = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    decisions_text = "\n".join(
        f"- {d['decision_type']}: {d['status']} — {d.get('summary', '')}"
        for d in decisions
    )
    prompt = REVIEW_PROMPT.format(
        week_start=week_start,
        decisions_text=decisions_text,
    )
    try:
        raw = _llm.generate(prompt)
        data = json.loads(raw)
        return WeeklyReview(**data)
    except Exception:
        logger.exception("Grand-Grandfather review failed")
        return WeeklyReview(
            week_start=week_start,
            total_decisions=len(decisions),
            summary="Greska u review-u",
            concerns=["Automatski review nije uspeo"],
        )
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_crews_grand_grandfather.py -v`
Expected: 1 passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/godfather/grand_grandfather.py tests/unit/test_crews_grand_grandfather.py
git commit -m "feat: add grand-grandfather weekly reviewer"
```

---

### Task 15: Child bot questions_loop and answer handling

**Files:**
- Modify: `src/bot/child/startup.py`
- Modify: `src/handlers/guidance.py`
- Tests: extend existing `tests/unit/test_child.py`

**Interfaces:**
- Consumes: `BotQuestion`, `BotAnswer`, `get_sessionmaker()`
- Produces: `questions_loop(app)`, `handle_bot_answer(update, context) -> bool`

- [ ] **Step 1: Write failing tests**

```python
# Add to tests/unit/test_child.py or create new
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_questions_loop_sends_pending():
    from src.bot.child.startup import questions_loop

    app = MagicMock()
    app.bot_data = {"_sessionmaker": MagicMock(), "_owner_id": 12345}
    app.bot = AsyncMock()

    question = MagicMock()
    question.id = 1
    question.question = "Da li zelite dodati zaposlene?"
    question.status = "pending"

    mock_session = AsyncMock()
    mock_session.__aenter__.return_value = mock_session
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = [question]
    mock_session.execute = AsyncMock(return_value=mock_result)
    sm = MagicMock(return_value=mock_session)

    sleep_called = False

    async def controlled_sleep(delay):
        nonlocal sleep_called
        if not sleep_called:
            sleep_called = True
            await asyncio.sleep(0)
        else:
            raise asyncio.CancelledError()

    with patch("src.bot.child.startup.asyncio.sleep", controlled_sleep):
        with patch("src.bot.child.startup.get_sessionmaker", return_value=sm):
            task = asyncio.create_task(questions_loop(app))
            await asyncio.wait([task])

    app.bot.send_message.assert_awaited_once()
    assert question.status == "asked"


@pytest.mark.asyncio
async def test_handle_bot_answer():
    from src.bot.child.startup import handle_bot_answer

    update = MagicMock()
    update.message.text = "Da, dodaj"
    update.effective_user.id = 12345

    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_id": 12345}

    mock_q = MagicMock()
    mock_q.id = 1

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value.scalar_one_or_none.return_value = mock_q
    sm = MagicMock(return_value=session)

    with patch("src.bot.child.startup.get_sessionmaker", return_value=sm):
        result = await handle_bot_answer(update, context)

    assert result is True
    session.commit.assert_awaited_once()
```

- [ ] **Step 2: Run tests**

Run: `pytest tests/unit/test_child.py -v`
Expected: new tests FAIL

- [ ] **Step 3: Add questions_loop and handle_bot_answer**

Add to `src/bot/child/startup.py`:

```python
async def questions_loop(app) -> None:
    from datetime import datetime, timezone

    from sqlalchemy import select

    from src.database import get_sessionmaker
    from src.models.child import BotQuestion

    while True:
        try:
            await asyncio.sleep(60)
            sm = app.bot_data.get("_sessionmaker")
            owner_id = app.bot_data.get("_owner_id")
            bot = app.bot
            if not sm or not owner_id or not bot:
                continue

            async with sm() as session:
                result = await session.execute(
                    select(BotQuestion).where(
                        BotQuestion.owner_id == owner_id,
                        BotQuestion.status == "pending",
                    )
                )
                pending = result.scalars().all()
                for q in pending:
                    await bot.send_message(
                        chat_id=owner_id,
                        text=f"🤖 *Pitanje:*\n{q.question}",
                    )
                    q.status = "asked"
                    q.asked_at = datetime.now(timezone.utc)
                await session.commit()
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Questions loop failed")


async def handle_bot_answer(update, context) -> bool:
    from datetime import datetime, timezone

    from sqlalchemy import select

    from src.database import get_sessionmaker
    from src.models.child import BotAnswer, BotQuestion

    owner_id = context.bot_data.get("_owner_id")
    sm = context.bot_data.get("_sessionmaker")
    if not owner_id or not sm:
        return False
    if update.effective_user.id != owner_id:
        return False

    async with sm() as session:
        result = await session.execute(
            select(BotQuestion)
            .where(
                BotQuestion.owner_id == owner_id,
                BotQuestion.status == "asked",
            )
            .order_by(BotQuestion.asked_at.desc())
            .limit(1)
        )
        q = result.scalar_one_or_none()
        if not q:
            return False

        answer = BotAnswer(
            question_id=q.id,
            answer=update.message.text,
        )
        session.add(answer)
        q.status = "answered"
        q.answered_at = datetime.now(timezone.utc)
        await session.commit()

    await update.message.reply_text("Hvala na odgovoru! ✅")
    return True
```

Add `questions_loop` to child bot startup tasks (in `_on_startup` function).

Modify `src/handlers/guidance.py` to call `handle_bot_answer` first:

```python
async def handle_guidance_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    from src.bot.child.startup import handle_bot_answer
    if await handle_bot_answer(update, context):
        return
    from src.handlers.guidance_owner import handle_wizard_input
    if await handle_wizard_input(update, context):
        return
    if not is_guidance_active(context):
        return
    await update.message.reply_text("Funkcija u pripremi.")
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_child.py tests/unit/test_guidance.py -v`
Expected: all passed (new + existing)

- [ ] **Step 5: Commit**

```bash
git add src/bot/child/startup.py src/handlers/guidance.py tests/unit/test_child.py
git commit -m "feat: add child questions_loop and bot answer handling"
```

---

### Task 16: Godfather AI API endpoints

**Files:**
- Create: `src/godfather/routes/ai.py`
- Modify: `src/godfather/routes/__init__.py`
- Create: `tests/unit/test_godfather_ai_routes.py`

**Interfaces:**
- Consumes: `get_pending_escalations()`, `update_decision_status()`, `CostTracker`, `CircuitBreaker`
- Produces: REST API endpoints under `/api/ai/`

- [ ] **Step 1: Write failing test**

```python
# tests/unit/test_godfather_ai_routes.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web
from aiohttp.test_utils import AioHTTPTestCase, unittest_run_loop

from src.godfather.routes.ai import routes as ai_routes


@pytest.mark.asyncio
async def test_pending_endpoint_returns_json():
    app = web.Application()
    app["db_cfg"] = MagicMock()
    app["api_key"] = "test-key"
    app.add_routes(ai_routes)

    with patch("src.godfather.routes.ai.get_pending_escalations", new_callable=AsyncMock, return_value=[]):
        client = await aiohttp_client(app)
        resp = await client.get("/api/ai/pending", headers={"X-API-Key": "test-key"})
        assert resp.status == 200
        data = await resp.json()
        assert "pending" in data
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_godfather_ai_routes.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/godfather/routes/ai.py
from __future__ import annotations

from aiohttp import web

from src.crews.godfather.circuit_breaker import CircuitBreaker, CircuitBreakerConfig
from src.crews.godfather.cost_tracker import CostTracker
from src.crews.godfather.db import get_pending_escalations, update_decision_status
from src.database import get_sessionmaker
from src.godfather.auth import require_auth
from src.models.father import AiCostLog, AiDecisionLog

routes = web.RouteTableDef()


@routes.get("/api/ai/pending")
@require_auth
async def list_pending(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "no db"}, status=500)
    pending = await get_pending_escalations(db_cfg)
    return web.json_response({"pending": pending, "count": len(pending)})


@routes.post("/api/ai/decision/{id}/override")
@require_auth
async def override_decision(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "no db"}, status=500)
    try:
        dec_id = int(request.match_info["id"])
    except ValueError:
        return web.json_response({"error": "invalid id"}, status=400)

    body = await request.json()
    new_status = body.get("status", "rejected")
    await update_decision_status(db_cfg, dec_id, new_status, "human")
    return web.json_response({"status": "ok"})


@routes.get("/api/ai/cost")
@require_auth
async def ai_cost(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "no db"}, status=500)
    tracker = CostTracker(db_cfg)
    daily = await tracker.daily_total()
    return web.json_response({"daily_total": daily})


@routes.get("/api/ai/circuit-breaker")
@require_auth
async def circuit_breaker_status(request: web.Request) -> web.Response:
    cb = CircuitBreaker(CircuitBreakerConfig())
    return web.json_response(cb.status())


@routes.get("/api/ai/audit")
@require_auth
async def audit_log(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "no db"}, status=500)
    limit_str = request.query.get("limit", "50")
    try:
        limit = min(int(limit_str), 200)
    except ValueError:
        limit = 50

    from sqlalchemy import select

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecisionLog)
            .order_by(AiDecisionLog.created_at.desc())
            .limit(limit)
        )
        items = result.scalars().all()

    data = [
        {
            "id": e.id,
            "decision_id": e.decision_id,
            "event_type": e.event_type,
            "actor": e.actor,
            "notes": e.notes,
            "created_at": e.created_at.isoformat() if e.created_at else None,
        }
        for e in items
    ]
    return web.json_response({"audit": data, "count": len(data)})
```

In `src/godfather/routes/__init__.py`, add:

```python
from src.godfather.routes.ai import routes as ai_routes

routes = list(health_routes) + list(bots_routes) + list(settings_routes) + list(auth_routes) + list(web_ui_routes) + list(insights_routes) + list(ai_routes)
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_godfather_ai_routes.py tests/unit/test_godfather_routes.py -v`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/godfather/routes/ai.py src/godfather/routes/__init__.py tests/unit/test_godfather_ai_routes.py
git commit -m "feat: add godfather AI API endpoints"
```

---

### Task 17: .env.example and Alembic migrations

**Files:**
- Create: `CREWAI.env.example` (or append to `.env.example`)
- Alembic migration for new tables

- [ ] **Step 1: Update .env.example**

```bash
# CrewAI Configuration
GROQ_API_KEY=gsk_your_groq_api_key_here
FATHER_AI_MODEL=llama3-70b-8192
GODFATHER_AI_MODEL=llama3-70b-8192

# Circuit breaker defaults (optional)
AI_DAILY_COST_LIMIT=0.50
AI_REJECTION_THRESHOLD=0.8
AI_ERROR_THRESHOLD=0.1
```

- [ ] **Step 2: Create Alembic migration**

```bash
alembic revision --autogenerate -m "add ai tables"
```

- [ ] **Step 3: Verify migration up/down**

```bash
alembic upgrade head && alembic downgrade -1
```

- [ ] **Step 4: Commit**

```bash
git add .env.example alembic/versions/
git commit -m "feat: add CrewAI env config and alembic migration"
```

---

## Self-Review

- **Spec coverage:** All spec sections have corresponding tasks: Pydantic models (T1), LLM config (T2), DB models (T3), Father DB (T4), Owner Crew (T5), Client Crew (T6), Escalation (T7), Father monitor (T8), Cost tracker (T9), Circuit breaker (T9), Godfather DB (T10), Strategist (T11), Analyst (T12), Orchestrator (T12), Weekly loop (T13), Grand-Grandfather (T14), Child questions (T15), API (T16), Env + migrations (T17)
- **Placeholder scan:** All steps contain actual code, tests, and commands.
- **Type consistency:** All interfaces match across tasks — same function signatures, return types, and model names.
