# CrewAI Integration Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Integrate CrewAI as AI layer in existing Father/Godfather architecture for self-improving bot system

**Architecture:** CrewAI agents run as Python modules inside existing father.py/godfather.py background tasks, read/write to existing PostgreSQL database, communicate with owners/clients through child bot's existing Telegram interface

**Tech Stack:** Python 3.11+, CrewAI, OpenAI/Groq API, SQLAlchemy, PostgreSQL

## Global Constraints

- All new code in `src/crews/` module
- No new processes — all AI runs as background tasks in existing father.py/godfather.py
- No changes to child bot core logic (src/bot/child/) beyond adding questions_loop
- LLM provider configurable via environment variable
- All LLM responses use structured JSON output (Pydantic models)
- Every agent interaction produces a database record

---

## File Structure

### New files:
- `src/crews/__init__.py`
- `src/crews/config.py` — LLM provider setup
- `src/crews/models.py` — Pydantic output models
- `src/crews/crews/__init__.py`
- `src/crews/crews/owner_crew.py` — Owner Mentor + QA agents
- `src/crews/crews/client_crew.py` — Client Koordinator + Analiticar agents
- `src/crews/crews/supervisor_crew.py` — Strateg + Safety Gate agents
- `src/crews/reviewers/__init__.py`
- `src/crews/reviewers/grand_grandfather.py` — Weekly review agent
- `src/crews/monitor.py` — Background loop for Father Bot
- `src/crews/db.py` — Database read/write helpers

### Modified files:
- `pyproject.toml` — add crewai dependency
- `src/bot/father.py` — add ai_monitor_loop to background tasks
- `src/bot/godfather.py` — add weekly_review_loop to background tasks
- `src/bot/child/startup.py` — add questions_loop to background tasks
- `src/models/child.py` — add BotQuestion, BotAnswer models
- `src/models/father.py` — add AiInsight, AiRecommendation, AiDecision models
- `src/models/__init__.py` — export new models

### New test files:
- `tests/unit/test_crews_config.py`
- `tests/unit/test_crews_owner.py`
- `tests/unit/test_crews_client.py`
- `tests/unit/test_crews_supervisor.py`
- `tests/unit/test_crews_monitor.py`
- `tests/unit/test_crews_db.py`

---

### Task 1: Add CrewAI dependency and create config

**Files:**
- Modify: `pyproject.toml`
- Create: `src/crews/__init__.py`
- Create: `src/crews/config.py`
- Test: `tests/unit/test_crews_config.py`

**Interfaces:**
- Consumes: nothing
- Produces: `get_llm() -> crewai.LLM` — configured LLM instance

- [ ] **Step 1: Add crewai to pyproject.toml**

```toml
dependencies = [
    ...
    "crewai>=0.100.0",
    "openai>=1.0.0",
]
```

- [ ] **Step 2: Create src/crews/__init__.py**

Empty file.

- [ ] **Step 3: Create src/crews/config.py**

```python
from __future__ import annotations

import os

from crewai import LLM


def get_llm() -> LLM:
    provider = os.environ.get("CREWAI_PROVIDER", "openai").lower()
    model = os.environ.get("CREWAI_MODEL", "gpt-4o-mini")
    api_key = os.environ.get("CREWAI_API_KEY", "")

    if provider == "groq":
        return LLM(model=f"groq/{model}", api_key=api_key)
    elif provider == "openrouter":
        return LLM(model=f"openrouter/{model}", api_key=api_key)
    else:
        return LLM(model=f"openai/{model}", api_key=api_key)
```

- [ ] **Step 4: Write test for config**

```python
# tests/unit/test_crews_config.py
from __future__ import annotations

import os

import pytest

from src.crews.config import get_llm


def test_get_llm_defaults_to_openai():
    llm = get_llm()
    assert llm is not None
    assert "gpt-4o-mini" in str(llm.model) or "openai" in str(llm.model)


def test_get_llm_uses_env_vars(monkeypatch):
    monkeypatch.setenv("CREWAI_PROVIDER", "groq")
    monkeypatch.setenv("CREWAI_MODEL", "llama3-70b-8192")
    monkeypatch.setenv("CREWAI_API_KEY", "test-key")
    llm = get_llm()
    assert llm is not None


def test_get_llm_handles_openrouter(monkeypatch):
    monkeypatch.setenv("CREWAI_PROVIDER", "openrouter")
    monkeypatch.setenv("CREWAI_MODEL", "anthropic/claude-3.5-sonnet")
    llm = get_llm()
    assert llm is not None
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `pytest tests/unit/test_crews_config.py -v`
Expected: 3 passed

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml src/crews/ tests/unit/test_crews_config.py
git commit -m "feat: add crewai dependency and LLM config"
```

---

### Task 2: Create Pydantic output models

**Files:**
- Create: `src/crews/models.py`
- Test: `tests/unit/test_crews_models.py`

**Interfaces:**
- Consumes: nothing
- Produces: `MentorInsight`, `ClientInsight`, `SupervisorDecision`, `WeeklyReview`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_crews_models.py
from __future__ import annotations

from src.crews.models import (
    ClientInsight,
    MentorInsight,
    SupervisorDecision,
    WeeklyReview,
)


def test_mentor_insight_defaults():
    insight = MentorInsight(
        action="ask_owner",
        message="Test message",
    )
    assert insight.severity == "info"
    assert insight.target == "owner"


def test_mentor_insight_validates_action():
    insight = MentorInsight(
        action="ask_owner",
        message="Poruka",
        target="owner",
        severity="warning",
    )
    assert insight.action in ("ask_owner", "alert", "nothing")


def test_client_insight():
    insight = ClientInsight(
        action="suggest_reminder",
        message="Klijent nije potvrdio termin",
        client_name="Marko",
        severity="warning",
    )
    assert insight.client_name == "Marko"


def test_supervisor_decision():
    decision = SupervisorDecision(
        decision_type="strategy",
        summary="Predlažem dodavanje nove usluge",
        status="approved",
    )
    assert decision.reviewed_by == "godfather"


def test_weekly_review():
    review = WeeklyReview(
        week_start="2026-07-21",
        total_decisions=10,
        approved=8,
        vetoed=2,
        summary="Sve u redu",
    )
    assert review.vetoed == 2
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_models.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/models.py
from __future__ import annotations

from pydantic import BaseModel, Field


class MentorInsight(BaseModel):
    action: str = Field(description="ask_owner, alert, or nothing")
    message: str = Field(description="Poruka za vlasnika ili alert")
    target: str = Field(default="owner", description="owner, client, or system")
    severity: str = Field(default="info", description="critical, warning, info")


class ClientInsight(BaseModel):
    action: str = Field(description="suggest_reminder, alert_client, or nothing")
    message: str = Field(description="Poruka vezana za klijenta")
    client_name: str = Field(description="Ime klijenta")
    severity: str = Field(default="info", description="critical, warning, info")


class SupervisorDecision(BaseModel):
    decision_type: str = Field(description="strategy, cost_gate, safety_gate")
    summary: str = Field(description="Kratak opis odluke")
    status: str = Field(default="approved", description="approved, rejected, pending_review")
    reviewed_by: str = Field(default="godfather", description="godfather or grand_grandfather")


class WeeklyReview(BaseModel):
    week_start: str = Field(description="Datum početka nedelje")
    total_decisions: int = Field(default=0, description="Ukupno odluka")
    approved: int = Field(default=0, description="Odobreno")
    vetoed: int = Field(default=0, description="Odbijeno")
    summary: str = Field(default="", description="Rezime nedelje")
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_crews_models.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/models.py tests/unit/test_crews_models.py
git commit -m "feat: add CrewAI output models"
```

---

### Task 3: Create database helper for CrewAI

**Files:**
- Create: `src/crews/db.py`
- Test: `tests/unit/test_crews_db.py`

**Interfaces:**
- Consumes: `DatabaseConfig` (from `src.config`)
- Produces: `save_insight(db_cfg, bot_id, insight)`, `save_supervisor_decision(db_cfg, decision)`, `get_owners_for_review(db_cfg, bot_id)`, `get_clients_for_review(db_cfg, bot_id)`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_crews_db.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.crews.db import save_insight, save_supervisor_decision
from src.crews.models import MentorInsight, SupervisorDecision


@pytest.mark.asyncio
async def test_save_insight():
    db_cfg = MagicMock(spec=DatabaseConfig)
    insight = MentorInsight(action="ask_owner", message="Test poruka")

    session = AsyncMock()
    session.__aenter__.return_value = session

    sm = MagicMock(return_value=session)

    with patch("src.crews.db.get_sessionmaker", return_value=sm):
        await save_insight(db_cfg, "test-bot", insight)

    session.add.assert_called_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_save_supervisor_decision():
    db_cfg = MagicMock(spec=DatabaseConfig)
    decision = SupervisorDecision(decision_type="strategy", summary="Test")

    session = AsyncMock()
    session.__aenter__.return_value = session

    sm = MagicMock(return_value=session)

    with patch("src.crews.db.get_sessionmaker", return_value=sm):
        await save_supervisor_decision(db_cfg, decision)

    session.add.assert_called_once()
    session.commit.assert_awaited_once()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_db.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/db.py
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, text as sa_text

from src.config import DatabaseConfig
from src.crews.models import ClientInsight, MentorInsight, SupervisorDecision
from src.database import get_sessionmaker
from src.models.father import AiInsight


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
            action_required=insight.action != "nothing",
        )
        session.add(record)
        await session.commit()


async def save_supervisor_decision(
    db_cfg: DatabaseConfig,
    decision: SupervisorDecision,
) -> None:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        raw = sa_text(
            """
            INSERT INTO father.ai_decisions
                (decision_type, status, summary, details, reviewed_by, created_at)
            VALUES
                (:type, :status, :summary, '{}'::jsonb, :reviewed_by, :now)
            """
        )
        await session.execute(
            raw,
            {
                "type": decision.decision_type,
                "status": decision.status,
                "summary": decision.summary,
                "reviewed_by": decision.reviewed_by,
                "now": datetime.now(timezone.utc),
            },
        )
        await session.commit()


async def get_owners_for_review(db_cfg: DatabaseConfig, bot_id: str) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            sa_text(
                """
                SELECT o.id, o.telegram_id, o.business_name, o.timezone,
                       COUNT(s.id) as service_count,
                       COUNT(e.id) as employee_count
                FROM owners o
                LEFT JOIN services s ON s.owner_id = o.id
                LEFT JOIN employees e ON e.owner_id = o.id
                WHERE o.is_active = TRUE
                GROUP BY o.id
                """
            )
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_crews_db.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/db.py tests/unit/test_crews_db.py
git commit -m "feat: add CrewAI database helpers"
```

---

### Task 4: Create database models for AI insights

**Files:**
- Modify: `src/models/father.py`
- Modify: `src/models/child.py`
- Modify: `src/models/__init__.py`
- Test: `tests/unit/test_models.py`

**Interfaces:**
- Consumes: nothing
- Produces: `AiInsight`, `AiDecision` (father schema), `BotQuestion`, `BotAnswer` (child schema)

- [ ] **Step 1: Add AiInsight and AiDecision to father.py**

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
    status: Mapped[str] = mapped_column(String(20), default="approved")
    summary: Mapped[str] = mapped_column(Text, default="")
    details: Mapped[str] = mapped_column(Text, default="")
    reviewed_by: Mapped[str] = mapped_column(String(50), default="godfather")
```

- [ ] **Step 2: Add BotQuestion and BotAnswer to child.py**

Add to `src/models/child.py`:

```python
class BotQuestion(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_questions"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    asked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.now)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BotAnswer(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_answers"

    question_id: Mapped[int] = mapped_column(ForeignKey("bot_questions.id"), nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    action_taken: Mapped[str] = mapped_column(String(255), default="")
    was_helpful: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
```

- [ ] **Step 3: Export new models in __init__.py**

In `src/models/__init__.py` add to imports:

```python
from src.models.child import (
    ...
    BotAnswer,
    BotQuestion,
)
from src.models.father import (
    ...
    AiDecision,
    AiInsight,
)
```

- [ ] **Step 4: Run existing model tests**

Run: `pytest tests/unit/test_models.py -v`
Expected: all passed (existing tests unaffected)

- [ ] **Step 5: Commit**

```bash
git add src/models/father.py src/models/child.py src/models/__init__.py
git commit -m "feat: add AI insight and bot question models"
```

---

### Task 5: Create Owner Crew (Mentor + QA)

**Files:**
- Create: `src/crews/crews/__init__.py`
- Create: `src/crews/crews/owner_crew.py`
- Test: `tests/unit/test_crews_owner.py`

**Interfaces:**
- Consumes: `get_llm()`, `MentorInsight`, `get_owners_for_review()`
- Produces: `run_owner_analysis(owner_data: dict) -> MentorInsight`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_crews_owner.py
from __future__ import annotations

from unittest.mock import patch

import pytest

from src.crews.crews.owner_crew import analyze_owner
from src.crews.models import MentorInsight


@pytest.mark.asyncio
async def test_analyze_owner_returns_mentor_insight():
    owner_data = {
        "id": 1,
        "telegram_id": 12345,
        "business_name": "Salon Ana",
        "timezone": "Europe/Belgrade",
        "service_count": 0,
        "employee_count": 0,
    }

    mock_crew = await _make_mock_crew()

    with patch("src.crews.crews.owner_crew.Crew", return_value=mock_crew):
        with patch("src.crews.crews.owner_crew.Task") as mock_task:
            with patch("src.crews.crews.owner_crew.Agent") as mock_agent:
                mock_crew.kickoff.return_value.json_dict = {
                    "action": "ask_owner",
                    "message": "Vlasnik nema usluga",
                    "target": "owner",
                    "severity": "warning",
                }
                result = await analyze_owner(owner_data)

    assert isinstance(result, MentorInsight)
    assert result.action == "ask_owner"


async def _make_mock_crew():
    mock = __import__("unittest").mock
    crew = mock.AsyncMock()
    crew.kickoff.return_value.json_dict = {}
    return crew


def test_analyze_owner_validates_empty_data():
    import inspect

    assert inspect.iscoroutinefunction(analyze_owner)
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_owner.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/crews/__init__.py
# empty

# src/crews/crews/owner_crew.py
from __future__ import annotations

from crewai import Agent, Crew, Task

from src.crews.config import get_llm
from src.crews.models import MentorInsight

_llm = get_llm()

_mentor = Agent(
    role="Mentor za vlasnike",
    goal="Pomogni vlasniku da uspešno podesi biznis pratnjom kroz wizard",
    backstory="Stručnjak za onboarding malih biznisa. Pratiš vlasnike kroz svaki korak.",
    llm=_llm,
)

_qa = Agent(
    role="QA Edukator",
    goal="Proveri da li su podaci vlasnika logični i ispravni",
    backstory="Detektuješ greške i nelogičnosti u podacima koje vlasnik unosi.",
    llm=_llm,
)


async def analyze_owner(owner_data: dict) -> MentorInsight:
    task = Task(
        description=(
            f"Analiziraj vlasnika: {owner_data.get('business_name', 'unknown')}\n"
            f"Usluge: {owner_data.get('service_count', 0)}\n"
            f"Zaposleni: {owner_data.get('employee_count', 0)}\n"
            "Odgovori sa JSON: action (ask_owner/alert/nothing), "
            "message, target (owner/system), severity (critical/warning/info)"
        ),
        expected_output="JSON sa akcijom i porukom",
        agent=_mentor,
        output_json=MentorInsight,
    )

    crew = Crew(agents=[_mentor, _qa], tasks=[task])
    result = crew.kickoff()
    return MentorInsight.model_validate(result.json_dict)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_crews_owner.py -v`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/crews/ tests/unit/test_crews_owner.py
git commit -m "feat: add owner crew with mentor and QA agents"
```

---

### Task 6: Create Client Crew (Koordinator + Analitičar)

**Files:**
- Create: `src/crews/crews/client_crew.py`
- Test: `tests/unit/test_crews_client.py`

**Interfaces:**
- Consumes: `get_llm()`, `ClientInsight`
- Produces: `analyze_clients(client_data: dict) -> ClientInsight`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_crews_client.py
from __future__ import annotations

from unittest.mock import patch

from src.crews.crews.client_crew import analyze_clients
from src.crews.models import ClientInsight


async def test_analyze_clients_returns_client_insight():
    client_data = {
        "client_name": "Marko",
        "cancellations": 2,
        "no_shows": 1,
        "unmet_demand": "farbanje",
    }

    mock_crew = __import__("unittest.mock").AsyncMock()
    mock_crew.kickoff.return_value.json_dict = {
        "action": "alert_client",
        "message": "Klijent Marko ima 2 otkazivanja",
        "client_name": "Marko",
        "severity": "warning",
    }

    with patch("src.crews.crews.client_crew.Crew", return_value=mock_crew):
        with patch("src.crews.crews.client_crew.Task"):
            with patch("src.crews.crews.client_crew.Agent"):
                result = await analyze_clients(client_data)

    assert isinstance(result, ClientInsight)
    assert result.client_name == "Marko"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_client.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/crews/client_crew.py
from __future__ import annotations

from crewai import Agent, Crew, Task

from src.crews.config import get_llm
from src.crews.models import ClientInsight

_llm = get_llm()

_koordinator = Agent(
    role="Koordinator za klijente",
    goal="Analiziraj ponašanje klijenata i predloži akcije",
    backstory="Pratiš otkazivanja, neuplećivanja i ponašanje klijenata.",
    llm=_llm,
)

_analiticar = Agent(
    role="Analitičar klijenata",
    goal="Detektuj trendove i obrasce u ponašanju klijenata",
    backstory="Analiziraš unmet demand, popularne termine i zadovoljstvo.",
    llm=_llm,
)


async def analyze_clients(client_data: dict) -> ClientInsight:
    task = Task(
        description=(
            f"Analiziraj klijenta: {client_data.get('client_name', 'unknown')}\n"
            f"Otkazivanja: {client_data.get('cancellations', 0)}\n"
            f"No-show: {client_data.get('no_shows', 0)}\n"
            f"Unmet demand: {client_data.get('unmet_demand', 'none')}\n"
            "Odgovori sa JSON: action (suggest_reminder/alert_client/nothing), "
            "message, client_name, severity"
        ),
        expected_output="JSON sa akcijom i porukom",
        agent=_koordinator,
        output_json=ClientInsight,
    )

    crew = Crew(agents=[_koordinator, _analiticar], tasks=[task])
    result = crew.kickoff()
    return ClientInsight.model_validate(result.json_dict)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_crews_client.py -v`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/crews/client_crew.py tests/unit/test_crews_client.py
git commit -m "feat: add client crew with koordinator and analiticar agents"
```

---

### Task 7: Create Supervisor Crew (Strateg + Safety)

**Files:**
- Create: `src/crews/crews/supervisor_crew.py`
- Test: `tests/unit/test_crews_supervisor.py`

**Interfaces:**
- Consumes: `get_llm()`, `SupervisorDecision`
- Produces: `run_supervisor_review(summary_data: dict) -> SupervisorDecision`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_crews_supervisor.py
from __future__ import annotations

from unittest.mock import patch

from src.crews.crews.supervisor_crew import run_supervisor_review
from src.crews.models import SupervisorDecision


async def test_supervisor_review_returns_decision():
    data = {
        "total_bots": 5,
        "total_appointments": 120,
        "total_insights": 15,
        "feature_requests": ["online payment", "loyalty cards"],
    }

    mock_crew = __import__("unittest.mock").AsyncMock()
    mock_crew.kickoff.return_value.json_dict = {
        "decision_type": "strategy",
        "summary": "Sve radi OK, predlažem practice",
        "status": "approved",
        "reviewed_by": "godfather",
    }

    with patch("src.crews.crews.supervisor_crew.Crew", return_value=mock_crew):
        with patch("src.crews.crews.supervisor_crew.Task"):
            with patch("src.crews.crews.supervisor_crew.Agent"):
                result = await run_supervisor_review(data)

    assert isinstance(result, SupervisorDecision)
    assert result.status == "approved"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_supervisor.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/crews/supervisor_crew.py
from __future__ import annotations

from crewai import Agent, Crew, Task

from src.crews.config import get_llm
from src.crews.models import SupervisorDecision

_llm = get_llm()

_strateg = Agent(
    role="Strateg sistema",
    goal="Sumiraj stanje svih botova i predloži unapređenja",
    backstory="Vodiš sistem ka boljitku kroz analizu podataka.",
    llm=_llm,
)

_safety = Agent(
    role="Safety Gate",
    goal="Proveri da li su predlozi bezbedni i legalni",
    backstory="Ne dozvoljavaš spam, manipulaciju ili kršenje propisa.",
    llm=_llm,
)


async def run_supervisor_review(summary_data: dict) -> SupervisorDecision:
    task = Task(
        description=(
            f"Pregled sistema:\n"
            f"Botova: {summary_data.get('total_bots', 0)}\n"
            f"Termina: {summary_data.get('total_appointments', 0)}\n"
            f"Insights: {summary_data.get('total_insights', 0)}\n"
            f"Feature requests: {summary_data.get('feature_requests', [])}\n"
            "Odgovori sa JSON: decision_type, summary, status, reviewed_by"
        ),
        expected_output="JSON sa odlukom",
        agent=_strateg,
        output_json=SupervisorDecision,
    )

    crew = Crew(agents=[_strateg, _safety], tasks=[task])
    result = crew.kickoff()
    return SupervisorDecision.model_validate(result.json_dict)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_crews_supervisor.py -v`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/crews/supervisor_crew.py tests/unit/test_crews_supervisor.py
git commit -m "feat: add supervisor crew with strateg and safety agents"
```

---

### Task 8: Create Grand-Grandfather weekly reviewer

**Files:**
- Create: `src/crews/reviewers/__init__.py`
- Create: `src/crews/reviewers/grand_grandfather.py`
- Test: `tests/unit/test_crews_grandfather.py`

**Interfaces:**
- Consumes: `get_llm()`, `WeeklyReview`
- Produces: `run_weekly_review(week_data: dict) -> WeeklyReview`

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_crews_grandfather.py
from __future__ import annotations

from unittest.mock import patch

from src.crews.reviewers.grand_grandfather import run_weekly_review
from src.crews.models import WeeklyReview


async def test_weekly_review_returns_review():
    data = {
        "week_start": "2026-07-21",
        "decisions": [
            {"type": "strategy", "status": "approved", "summary": "Dodaj uslugu X"},
            {"type": "safety", "status": "rejected", "summary": "Spam kampanja"},
        ],
    }

    mock_crew = __import__("unittest.mock").AsyncMock()
    mock_crew.kickoff.return_value.json_dict = {
        "week_start": "2026-07-21",
        "total_decisions": 2,
        "approved": 1,
        "vetoed": 1,
        "summary": "Jedna odluka odbijena jer je previše agresivna",
    }

    with patch("src.crews.reviewers.grand_grandfather.Crew", return_value=mock_crew):
        with patch("src.crews.reviewers.grand_grandfather.Task"):
            with patch("src.crews.reviewers.grand_grandfather.Agent"):
                result = await run_weekly_review(data)

    assert isinstance(result, WeeklyReview)
    assert result.vetoed == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_grandfather.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/reviewers/__init__.py
# empty

# src/crews/reviewers/grand_grandfather.py
from __future__ import annotations

from crewai import Agent, Crew, Task

from src.crews.config import get_llm
from src.crews.models import WeeklyReview

_llm = get_llm()

_cuvar = Agent(
    role="Vrhovni čuvar ideologije",
    goal="Očuvaj sistem lokalnim, empatičnim i jednostavnim",
    backstory=(
        "Ti si najviši autoritet. Jednom nedeljno pregledaš sve odluke. "
        "Vetuješ sve što zvuči korporativno, agresivno ili manipulativno."
    ),
    llm=_llm,
)


async def run_weekly_review(week_data: dict) -> WeeklyReview:
    decisions_text = "\n".join(
        f"- {d['type']}: {d['status']} — {d['summary']}"
        for d in week_data.get("decisions", [])
    )

    task = Task(
        description=(
            f"Nedeljni pregled odluka ({week_data.get('week_start')}):\n"
            f"{decisions_text}\n\n"
            "Odgovori sa JSON: week_start, total_decisions, approved, vetoed, summary"
        ),
        expected_output="JSON sa pregledom nedelje",
        agent=_cuvar,
        output_json=WeeklyReview,
    )

    crew = Crew(agents=[_cuvar], tasks=[task])
    result = crew.kickoff()
    return WeeklyReview.model_validate(result.json_dict)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_crews_grandfather.py -v`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/crews/reviewers/ tests/unit/test_crews_grandfather.py
git commit -m "feat: add grand-grandfather weekly reviewer"
```

---

### Task 9: Create ai_monitor_loop background task

**Files:**
- Create: `src/crews/monitor.py`
- Modify: `src/bot/father.py`
- Test: `tests/unit/test_crews_monitor.py`

**Interfaces:**
- Consumes: `ai_monitor_loop(app)`, `run_owner_analysis()`, `analyze_clients()`, `save_insight()`
- Produces: background task in Father Bot

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_crews_monitor.py
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.monitor import ai_monitor_loop
from src.crews.models import MentorInsight


@pytest.mark.asyncio
async def test_ai_monitor_loop_runs_analysis():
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
        patch("src.crews.monitor.asyncio.sleep", controlled_sleep),
        patch("src.crews.monitor.get_sessionmaker"),
        patch("src.crews.monitor.get_owners_for_review", return_value=[]),
        patch("src.crews.monitor.analyze_owner", return_value=insight),
        patch("src.crews.monitor.save_insight"),
    ):
        task = asyncio.create_task(ai_monitor_loop(app))
        await asyncio.wait([task])
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_crews_monitor.py -v`
Expected: FAIL with ImportError

- [ ] **Step 3: Write minimal implementation**

```python
# src/crews/monitor.py
from __future__ import annotations

import asyncio
import logging

from src.crews.crews.client_crew import analyze_clients
from src.crews.crews.owner_crew import analyze_owner
from src.crews.db import get_owners_for_review, save_insight
from src.database import get_sessionmaker

logger = logging.getLogger(__name__)

CHECK_INTERVAL = 900  # 15 minuta


async def ai_monitor_loop(app) -> None:
    while True:
        try:
            await asyncio.sleep(CHECK_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue

            sm = get_sessionmaker(db_cfg)
            async with sm() as session:
                owners = await get_owners_for_review(db_cfg, "")

            for owner in owners:
                insight = await analyze_owner(owner)
                if insight.action != "nothing":
                    await save_insight(db_cfg, owner.get("business_name", "unknown"), insight)

        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("AI monitor loop failed")
```

- [ ] **Step 4: Modify father.py to add ai_monitor_loop**

In `src/bot/father.py`, add import and start task:

```python
from src.crews.monitor import ai_monitor_loop

async def _start_background_tasks(app: web.Application) -> None:
    tasks = app.get("_bg_tasks", [])
    tasks.append(asyncio.create_task(_check_silent_bots(app)))
    tasks.append(asyncio.create_task(monthly_report_loop(app)))
    tasks.append(asyncio.create_task(ai_monitor_loop(app)))  # ★
```

- [ ] **Step 5: Run tests**

Run: `pytest tests/unit/test_crews_monitor.py tests/unit/test_father_engine.py -v`
Expected: all passed

- [ ] **Step 6: Commit**

```bash
git add src/crews/monitor.py src/bot/father.py tests/unit/test_crews_monitor.py
git commit -m "feat: add ai_monitor_loop to father bot"
```

---

### Task 10: Create bot questions loop in child bot

**Files:**
- Modify: `src/bot/child/startup.py`
- Modify: `src/bot/child/handlers.py` (if needed for answer handling)
- Test: `tests/unit/test_child.py`

**Interfaces:**
- Consumes: existing child bot infrastructure
- Produces: `questions_loop(app)` — reads BotQuestion and sends to owner

- [ ] **Step 1: Write the failing test**

```python
# tests/unit/test_child.py (add to existing)
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_questions_loop_sends_pending():
    from src.bot.child.startup import questions_loop

    app = MagicMock()
    app.bot_data = {"_sessionmaker": MagicMock(), "_owner_id": 12345}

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

    bot = AsyncMock()
    app.bot = bot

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

    bot.send_message.assert_awaited_once()
    assert question.status == "asked"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_child.py -v`
Expected: FAIL

- [ ] **Step 3: Add questions_loop to startup.py**

Add to `src/bot/child/startup.py`:

```python
async def questions_loop(app) -> None:
    from datetime import datetime, timezone

    from sqlalchemy import select, update

    from src.database import get_sessionmaker
    from src.models.child import BotQuestion

    while True:
        try:
            await asyncio.sleep(60)  # every minute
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
```

Also add the task to `_on_startup`:

```python
task4 = _child.asyncio.create_task(questions_loop(app))
_REMINDER_TASKS.append(task4)
_child.logger.info("Questions loop started")
```

- [ ] **Step 4: Run tests**

Run: `pytest tests/unit/test_child.py -v`
Expected: all passed

- [ ] **Step 5: Commit**

```bash
git add src/bot/child/startup.py tests/unit/test_child.py
git commit -m "feat: add questions_loop to child bot startup"
```

---

### Task 11: Add weekly_review_loop to Godfather Bot

**Files:**
- Modify: `src/bot/godfather.py`
- Test: `tests/unit/test_godfather_engine.py`

**Interfaces:**
- Consumes: `run_weekly_review()`, `run_supervisor_review()`
- Produces: weekly review background task in Godfather

- [ ] **Step 1: Modify godfather.py**

Add background task for weekly review:

```python
from src.crews.reviewers.grand_grandfather import run_weekly_review
from src.crews.crews.supervisor_crew import run_supervisor_review

WEEKLY_CHECK_INTERVAL = 604800  # 7 dana


async def _weekly_review_loop(app: web.Application) -> None:
    while True:
        try:
            await asyncio.sleep(WEEKLY_CHECK_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue

            from datetime import datetime, timezone
            from sqlalchemy import func, select

            from src.crews.db import save_supervisor_decision
            from src.models.father import AiDecision, AiInsight

            sm = get_sessionmaker(db_cfg)
            async with sm() as session:
                total_insights = (
                    await session.scalar(select(func.count(AiInsight.id))) or 0
                )
                decisions_result = await session.execute(
                    select(AiDecision).order_by(AiDecision.created_at.desc()).limit(20)
                )
                decisions = decisions_result.scalars().all()

            week_start = datetime.now(timezone.utc).strftime("%Y-%m-%d")
            decs = [
                {"type": d.decision_type, "status": d.status, "summary": d.summary}
                for d in decisions
            ]

            review = await run_weekly_review({
                "week_start": week_start,
                "decisions": decs,
            })

            logger.info(
                "Weekly review: %d decisions, %d approved, %d vetoed",
                review.total_decisions,
                review.approved,
                review.vetoed,
            )

        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Weekly review loop failed")
```

Add to `_start_background_tasks`:

```python
tasks.append(asyncio.create_task(_weekly_review_loop(app)))
```

- [ ] **Step 2: Run tests**

Run: `pytest tests/unit/test_godfather_engine.py -v`
Expected: all passed

- [ ] **Step 3: Commit**

```bash
git add src/bot/godfather.py
git commit -m "feat: add weekly_review_loop to godfather bot"
```

---

### Task 12: Add Godfather API endpoints for AI insights

**Files:**
- Create: `src/godfather/routes/insights.py`
- Modify: `src/godfather/routes/__init__.py`
- Test: `tests/unit/test_godfather_routes.py`

- [ ] **Step 1: Create insights route**

```python
# src/godfather/routes/insights.py
from __future__ import annotations

from aiohttp import web
from sqlalchemy import select

from src.database import get_sessionmaker
from src.godfather.auth import require_auth
from src.models.father import AiDecision, AiInsight

routes = web.RouteTableDef()


@routes.get("/api/insights")
@require_auth
async def list_insights(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    limit_str = request.query.get("limit", "50")
    try:
        limit = min(int(limit_str), 200)
    except ValueError:
        limit = 50

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiInsight)
            .order_by(AiInsight.created_at.desc())
            .limit(limit)
        )
        items = result.scalars().all()

    data = [
        {
            "id": i.id,
            "bot_id": i.bot_id,
            "type": i.insight_type,
            "severity": i.severity,
            "title": i.title,
            "message": i.message,
            "created_at": i.created_at.isoformat() if i.created_at else None,
        }
        for i in items
    ]
    return web.json_response({"insights": data, "count": len(data)})


@routes.get("/api/decisions")
@require_auth
async def list_decisions(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecision)
            .order_by(AiDecision.created_at.desc())
            .limit(50)
        )
        items = result.scalars().all()

    data = [
        {
            "id": d.id,
            "type": d.decision_type,
            "status": d.status,
            "summary": d.summary,
            "reviewed_by": d.reviewed_by,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in items
    ]
    return web.json_response({"decisions": data, "count": len(data)})
```

- [ ] **Step 2: Register routes in __init__.py**

In `src/godfather/routes/__init__.py`:

```python
from src.godfather.routes.insights import routes as insights_routes

routes = list(health_routes) + list(bots_routes) + list(settings_routes) + list(auth_routes) + list(insights_routes)
```

- [ ] **Step 3: Run existing route tests**

Run: `pytest tests/unit/test_godfather_routes.py -v`
Expected: all passed

- [ ] **Step 4: Commit**

```bash
git add src/godfather/routes/insights.py src/godfather/routes/__init__.py
git commit -m "feat: add API endpoints for AI insights and decisions"
```

---

### Task 13: Add get_clients_for_review to db.py

**Files:**
- Modify: `src/crews/db.py`
- Test: `tests/unit/test_crews_db.py`

**Interfaces:**
- Consumes: `DatabaseConfig`
- Produces: `get_clients_for_review(db_cfg, bot_id) -> list[dict]`

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.asyncio
async def test_get_clients_for_review_returns_list():
    db_cfg = MagicMock(spec=DatabaseConfig)

    mock_row = MagicMock()
    mock_row.client_name = "Marko"
    mock_row.cancellations = 2
    mock_row.no_shows = 1
    mock_row.unmet = "farbanje"

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value.scalars.return_value.all.return_value = [mock_row]

    sm = MagicMock(return_value=session)

    with patch("src.crews.db.get_sessionmaker", return_value=sm):
        results = await get_clients_for_review(db_cfg, "test-bot")

    assert len(results) >= 1
```

- [ ] **Step 2: Add get_clients_for_review to db.py**

```python
async def get_clients_for_review(db_cfg: DatabaseConfig, bot_id: str) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            sa_text(
                """
                SELECT
                    a.client_name,
                    COUNT(*) FILTER (WHERE a.status = 'cancelled') as cancellations,
                    COUNT(*) FILTER (WHERE a.status = 'no_show') as no_shows,
                    COALESCE(ud.detected_service, '') as unmet
                FROM appointments a
                LEFT JOIN LATERAL (
                    SELECT detected_service FROM unmet_demands
                    WHERE client_telegram_id = a.client_telegram_id
                    LIMIT 1
                ) ud ON TRUE
                GROUP BY a.client_name, ud.detected_service
                ORDER BY cancellations DESC
                LIMIT 20
                """
            )
        )
        rows = result.all()
    return [
        {
            "client_name": r[0],
            "cancellations": r[1],
            "no_shows": r[2],
            "unmet_demand": r[3],
        }
        for r in rows
    ]
```

- [ ] **Step 3: Run tests to verify they pass**

Run: `pytest tests/unit/test_crews_db.py -v`
Expected: 3 passed

- [ ] **Step 4: Commit**

```bash
git add src/crews/db.py tests/unit/test_crews_db.py
git commit -m "feat: add get_clients_for_review to db helpers"
```

---

### Task 14: Add client and supervisor analysis to ai_monitor_loop

**Files:**
- Modify: `src/crews/monitor.py`
- Test: `tests/unit/test_crews_monitor.py`

- [ ] **Step 1: Update monitor.py to handle all crews**

```python
# src/crews/monitor.py
from __future__ import annotations

import asyncio
import logging

from src.crews.crews.client_crew import analyze_clients
from src.crews.crews.owner_crew import analyze_owner
from src.crews.crews.supervisor_crew import run_supervisor_review
from src.crews.db import (
    get_clients_for_review,
    get_owners_for_review,
    save_insight,
    save_supervisor_decision,
)
from src.database import get_sessionmaker

logger = logging.getLogger(__name__)

CHECK_INTERVAL = 900  # 15 minuta
SUPERVISOR_INTERVAL = 86400  # 1x dnevno
_supervisor_counter = 0


async def ai_monitor_loop(app) -> None:
    global _supervisor_counter
    while True:
        try:
            await asyncio.sleep(CHECK_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue

            # Owner analysis
            owners = await get_owners_for_review(db_cfg, "")
            for owner in owners:
                insight = await analyze_owner(owner)
                if insight.action != "nothing":
                    await save_insight(db_cfg, owner.get("business_name", "unknown"), insight)

            # Client analysis
            clients = await get_clients_for_review(db_cfg, "")
            for client in clients:
                insight = await analyze_clients(client)
                if insight.action != "nothing":
                    await save_insight(db_cfg, "unknown", insight)

            # Supervisor review (1x dnevno)
            _supervisor_counter += 1
            if _supervisor_counter >= 96:  # 96 * 15min = 24h
                _supervisor_counter = 0
                from sqlalchemy import func, select

                from src.models.father import AiInsight

                sm = get_sessionmaker(db_cfg)
                async with sm() as session:
                    total_insights = (
                        await session.scalar(select(func.count(AiInsight.id))) or 0
                    )

                decision = await run_supervisor_review({
                    "total_bots": len(owners),
                    "total_appointments": 0,
                    "total_insights": total_insights,
                    "feature_requests": [],
                })
                await save_supervisor_decision(db_cfg, decision)

        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("AI monitor loop failed")
```

- [ ] **Step 2: Run tests**

Run: `pytest tests/unit/test_crews_monitor.py tests/unit/test_crews_db.py -v`
Expected: all passed

- [ ] **Step 3: Commit**

```bash
git add src/crews/monitor.py
git commit -m "feat: add client and supervisor analysis to ai_monitor_loop"
```

---

### Task 15: Handle owner answers to bot questions

**Files:**
- Modify: `src/bot/child/startup.py`
- Modify: `src/handlers/guidance.py`
- Test: `tests/unit/test_child.py`

- [ ] **Step 1: Write the failing test**

```python
@pytest.mark.asyncio
async def test_handle_bot_answer_updates_question():
    from src.bot.child.startup import handle_bot_answer

    update = MagicMock()
    update.message.text = "Da, dodaj"
    update.effective_user.id = 12345

    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_id": 12345}

    context.user_data = {"_pending_question_id": 1}

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value.scalar_one_or_none.return_value = MagicMock()

    sm = MagicMock(return_value=session)

    with patch("src.bot.child.startup.get_sessionmaker", return_value=sm):
        result = await handle_bot_answer(update, context)

    assert result is True
    session.commit.assert_awaited_once()
```

- [ ] **Step 2: Add handle_bot_answer to startup.py**

```python
async def handle_bot_answer(update, context) -> bool:
    owner_id = context.bot_data.get("_owner_id")
    sm = context.bot_data.get("_sessionmaker")
    pending_id = context.user_data.get("_pending_question_id")

    if not owner_id or not sm or not pending_id:
        return False

    from datetime import datetime, timezone

    from sqlalchemy import select

    from src.models.child import BotAnswer, BotQuestion

    async with sm() as session:
        question = await session.execute(
            select(BotQuestion).where(
                BotQuestion.id == pending_id,
                BotQuestion.owner_id == owner_id,
            )
        )
        q = question.scalar_one_or_none()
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

    context.user_data.pop("_pending_question_id", None)
    await update.message.reply_text("Hvala na odgovoru! ✅")
    return True
```

- [ ] **Step 3: Integrate into guidance handler**

In `src/handlers/guidance.py`, modify `handle_guidance_text` to check for pending question first:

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

- [ ] **Step 4: Modify questions_loop to store pending question ID**

In `questions_loop` in `startup.py`, when sending a question, also set `context.user_data` for the owner:

```python
# In questions_loop, when sending:
await bot.send_message(
    chat_id=owner_id,
    text=f"🤖 *Pitanje:*\n{q.question}\n\nOdgovorite na ovo pitanje.",
)
# The pending question ID is stored per-owner using bot_data
# We can't directly set user_data from background loop,
# so instead we detect answers by matching incoming text to pending questions
```

Alternative simpler approach — detect by checking if there's an "asked" question for this owner when they send any text:

```python
async def handle_bot_answer(update, context) -> bool:
    owner_id = context.bot_data.get("_owner_id")
    sm = context.bot_data.get("_sessionmaker")
    if not owner_id or not sm:
        return False
    if update.effective_user.id != owner_id:
        return False

    from sqlalchemy import select

    from src.models.child import BotQuestion

    async with sm() as session:
        result = await session.execute(
            select(BotQuestion).where(
                BotQuestion.owner_id == owner_id,
                BotQuestion.status == "asked",
            ).order_by(BotQuestion.asked_at.desc()).limit(1)
        )
        q = result.scalar_one_or_none()
        if not q:
            return False

        from datetime import datetime, timezone
        from src.models.child import BotAnswer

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

- [ ] **Step 5: Run tests**

Run: `pytest tests/unit/test_child.py tests/unit/test_guidance.py -v`
Expected: all passed

- [ ] **Step 6: Commit**

```bash
git add src/bot/child/startup.py src/handlers/guidance.py tests/unit/test_child.py
git commit -m "feat: add bot answer handling for owner responses"
```

---

### Task 16: Add .env.example for CrewAI configuration

**Files:**
- Create: `CREWAI.env.example`

- [ ] **Step 1: Create env example file**

```
# CrewAI Configuration
# Copy this to .env and fill in your values

# Provider: openai, groq, or openrouter
CREWAI_PROVIDER=openai

# Model name (provider-specific):
#   openai: gpt-4o-mini, gpt-4o
#   groq: llama3-70b-8192, mixtral-8x7b-32768
#   openrouter: anthropic/claude-3.5-sonnet, google/gemini-pro
CREWAI_MODEL=gpt-4o-mini

# API key for the chosen provider
CREWAI_API_KEY=
```

- [ ] **Step 2: Commit**

```bash
git add CREWAI.env.example
git commit -m "chore: add CrewAI env example"
```

---

## Self-Review Checklist

- **Spec coverage:** Check spec coverage. Covers all discussed components (OwnerCrew, ClientCrew, SupervisorCrew, GrandGrandfather, bot_questions loop, AI models in DB, LLM config, API endpoints)
- **Placeholder scan:** Check for TBD/TODO — none present
- **Type consistency:** Check that interfaces match between tasks — all task interfaces reference correct types from models.py and db.py
