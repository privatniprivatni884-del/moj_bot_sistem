# Father Fallback System Implementation Plan

> **For agentic workers:** Use subagent-driven-development or executing-plans to implement task-by-task.

**Goal:** Integrate Father bot as AI-powered fallback for child bot — unrecognized messages get LLM responses via Groq + cached in knowledge base.

**Architecture:** Child bot catches unhandled `filters.TEXT` messages, POSTs to Father `/api/fallback` endpoint. Father uses existing `groq_client.chat_completion` with business context (services, prices, locations, schedule) from DB to answer. Successful answers are cached in `KnowledgeBase` table — repeated identical questions skip LLM cost. Circuit breaker prevents cascading failures if Groq is down. Cost logs go to `AiCostLog` in father schema. Every fallback question is logged in `child_bot_questions` for analytics. Owner is never notified; everything runs silently in the background.

**Tech Stack:** Python 3.11+, PTB 22.x, aiohttp, Groq (existing `src/father/groq_client.py`), PostgreSQL + asyncpg

## Global Constraints
- Serbian language for all user-facing messages
- Follow existing patterns: `src/father/routes/` for Father endpoints, `src/handlers/` for child handlers
- Reuse existing `src/father/groq_client.py` — do NOT create new Groq wrapper; import `chat_completion` from it
- KnowledgeBase model goes in `src/models/child.py` (child-specific schema), `AiCostLog` already exists in `src/models/father.py` (father schema)
- Father routes use `@routes.post(...)` decorator pattern from `src/father/routes/__init__.py`
- Child `build_app()` registers fallback handler as LAST handler
- Tests go in `tests/unit/` following existing patterns

---

### Task 1: KnowledgeBase DB model + tests

**Files:**
- Modify: `src/models/child.py` (add KnowledgeBase after BotAnswer)
- Create: `tests/unit/test_knowledge_base_model.py`

**Interfaces:**
- Produces: `KnowledgeBase` model with fields `id`, `owner_id`, `question`, `answer`, `keywords`, `usage_count`, `answered`, `created_at`, `updated_at`

- [ ] **Add KnowledgeBase model to `src/models/child.py`**

After `BotAnswer` class (line 262):

```python
class KnowledgeBase(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "knowledge_base"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False, default="")
    keywords: Mapped[str] = mapped_column(Text, default="")
    usage_count: Mapped[int] = mapped_column(Integer, default=0)
    answered: Mapped[bool] = mapped_column(Boolean, default=False)
```

- [ ] **Create test file `tests/unit/test_knowledge_base_model.py`**

```python
from __future__ import annotations

from sqlalchemy import inspect

from src.models.child import KnowledgeBase


def test_knowledge_base_has_tablename():
    assert hasattr(KnowledgeBase, "__tablename__")
    assert KnowledgeBase.__tablename__ == "knowledge_base"


def test_knowledge_base_columns():
    cols = {c.name for c in inspect(KnowledgeBase).columns}
    assert "owner_id" in cols
    assert "question" in cols
    assert "answer" in cols
    assert "keywords" in cols
    assert "usage_count" in cols
    assert "answered" in cols
    assert "id" in cols


def test_knowledge_base_defaults():
    cols = {c.name for c in inspect(KnowledgeBase).columns}
    assert cols["answer"].default.arg == ""
    assert cols["usage_count"].default.arg == 0
    assert cols["answered"].default.arg is False
```

- [ ] **Run model tests**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && python3 -m pytest tests/unit/test_knowledge_base_model.py -v
```

Expected: 3 PASS

---

### Task 2: Father `/api/fallback` endpoint + Groq + KB caching + circuit breaker + cost log + tests

**Files:**
- Create: `src/father/routes/fallback.py`
- Modify: `src/father/routes/__init__.py` (import fallback module)
- Create: `tests/unit/test_father_fallback_routes.py`

**Interfaces:**
- Consumes: `KnowledgeBase` model (Task 1), existing `src/father/groq_client.chat_completion`, existing `AiCostLog` model, `BotQuestion` model
- Produces: `POST /api/fallback` — `{"bot_id": str, "text": str}` → `{"type": str, "text": str}`

- [ ] **Create `src/father/routes/fallback.py`**

```python
from __future__ import annotations

import json
import logging
import time
from datetime import date, datetime, timezone

from aiohttp import web
from groq import APIError
from sqlalchemy import select

from src.database import get_sessionmaker
from src.father.groq_client import chat_completion
from src.father.routes import routes
from src.models.child import (
    BotQuestion,
    Employee,
    KnowledgeBase,
    Location,
    Owner,
    Schedule,
    Service,
)
from src.models.father import AiCostLog

logger = logging.getLogger(__name__)

# Simple time-based circuit breaker state
_circuit_breaker = {"open_since": 0.0, "failure_count": 0}
_CB_THRESHOLD = 3
_CB_COOLDOWN = 300  # 5 minutes


def _is_circuit_open() -> bool:
    if _circuit_breaker["open_since"] == 0:
        return False
    if time.time() - _circuit_breaker["open_since"] > _CB_COOLDOWN:
        _circuit_breaker["open_since"] = 0
        _circuit_breaker["failure_count"] = 0
        return False
    return True


def _record_failure():
    _circuit_breaker["failure_count"] += 1
    if _circuit_breaker["failure_count"] >= _CB_THRESHOLD:
        _circuit_breaker["open_since"] = time.time()
        logger.warning("Groq circuit breaker OPEN after %d failures", _circuit_breaker["failure_count"])


def _record_success():
    _circuit_breaker["failure_count"] = 0


def _build_business_context(services, employees, locations, schedule) -> str:
    day_names = ["ponedeljak", "utorak", "sreda", "cetvrtak", "petak", "subota", "nedelja"]
    schedule_str = "; ".join(
        f"{day_names[s.day_of_week]}: {s.start_time.isoformat()}-{s.end_time.isoformat()}"
        for s in schedule
    ) if schedule else "nije definisano"

    return (
        f"Danasnji datum: {date.today().isoformat()}\n"
        f"Usluge: {', '.join(f'{s.name} ({s.duration_minutes}min, {s.price}EUR)' for s in services) if services else 'nema definisanih'}\n"
        f"Zaposleni: {', '.join(e.name for e in employees) if employees else 'nema'}\n"
        f"Lokacije: {', '.join(f'{l.name} ({l.address})' for l in locations) if locations else 'nije definisano'}\n"
        f"Radno vreme: {schedule_str}\n"
    )


async def _query_knowledge_base(session, text: str) -> KnowledgeBase | None:
    # 1. Exact match first
    result = await session.execute(
        select(KnowledgeBase).where(
            KnowledgeBase.question == text,
            KnowledgeBase.answered.is_(True),
        )
    )
    kb = result.scalar_one_or_none()
    if kb:
        return kb
    # 2. Fallback to ILIKE partial match
    result = await session.execute(
        select(KnowledgeBase).where(
            KnowledgeBase.question.ilike(f"%{text[:50]}%"),
            KnowledgeBase.answered.is_(True),
        ).order_by(KnowledgeBase.usage_count.desc())
    )
    return result.scalar_one_or_none()


async def _save_to_knowledge_base(session, owner_id: int, question: str, answer: str) -> None:
    kb = KnowledgeBase(
        owner_id=owner_id,
        question=question[:500],
        answer=answer,
        keywords=",".join(question.lower().split()[:10]),
        answered=True,
    )
    session.add(kb)


async def _log_question(session, owner_id: int, text: str) -> int | None:
    from datetime import datetime, timezone
    bq = BotQuestion(
        owner_id=owner_id,
        question=text[:500],
        status="answered",
        source="fallback",
        asked_at=datetime.now(timezone.utc),
        answered_at=datetime.now(timezone.utc),
    )
    session.add(bq)
    await session.flush()
    return bq.id


async def _log_cost(session, model: str, duration_ms: int, success: bool, error_message: str | None = None) -> None:
    cl = AiCostLog(
        agent_role="fallback",
        model=model,
        input_tokens=0,
        output_tokens=0,
        cost=0.0,
        duration_ms=duration_ms,
        success=success,
        error_message=error_message,
    )
    session.add(cl)


async def _ask_llm(bot_id: str, text: str, context: str) -> dict:
    system_prompt = (
        "Ti si asistent za biznis chat bot. Odgovaras na SRPSKOM.\n"
        "Instrukcije:\n"
        "1. Ako je pitanje vezano za poslovanje (cene, usluge, radno vreme, lokacija) i podaci postoje -> odgovori tacnim podacima\n"
        "2. Ako je pitanje opste (datum, vreme, pozdrav) -> odgovori prirodno\n"
        "3. Ako ne znas odgovor -> vrati: 'Nemam te informacije, potrudicu se da ih za vas dobavim!'\n"
        "4. Ako je pitanje van domena -> 'To pitanje je van mog domena. Mozda vam mogu pomoci oko zakazivanja termina?'\n"
        f"\nKontekst bota (bot_id: {bot_id}):\n{context}"
    )
    user_msg = f"Korisnik pita: \"{text}\"\n\nOdgovori u JSON formatu: {{\"type\": \"answer\"|\"unknown\"|\"out_of_domain\", \"text\": \"odgovor\"}}"

    raw = await chat_completion(system_prompt, user_msg, temperature=0.3)
    try:
        result = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        result = {"type": "unknown", "text": "Nemam te informacije, potrudicu se da ih za vas dobavim!"}

    return result


def _get_child_sm(request: web.Request, bot_id: str):
    from src.config import DatabaseConfig
    schema = bot_id.replace("-", "_")
    db_cfg = DatabaseConfig(
        host=request.app["db_cfg"].host,
        port=request.app["db_cfg"].port,
        user=request.app["db_cfg"].user,
        password=request.app["db_cfg"].password,
        database=request.app["db_cfg"].database,
        db_schema=schema,
    )
    return get_sessionmaker(db_cfg)


@routes.post("/api/fallback")
async def fallback_handler(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid JSON"}, status=400)

    bot_id = data.get("bot_id")
    text = data.get("text", "")

    if not bot_id or not text:
        return web.json_response({"error": "bot_id and text required"}, status=400)

    if _is_circuit_open():
        logger.info("Circuit breaker open — skipping LLM for %s", bot_id)
        return web.json_response({
            "type": "unknown",
            "text": "Trenutno ne mogu da odgovorim na pitanje. Molim vas pokusajte kasnije.",
        })

    child_sm = _get_child_sm(request, bot_id)
    father_sm = get_sessionmaker(request.app["db_cfg"])

    async with child_sm() as session:
        await session.execute(select(1))  # warm connection

        services = (await session.execute(select(Service))).scalars().all()
        employees = (await session.execute(select(Employee).where(Employee.is_active))).scalars().all()
        locations = (await session.execute(select(Location))).scalars().all()
        schedule = (await session.execute(select(Schedule))).scalars().all()
        context = _build_business_context(services, employees, locations, schedule)

        owner = (await session.execute(select(Owner).limit(1))).scalar_one_or_none()

        # KB exact/ILIKE lookup
        kb_match = await _query_knowledge_base(session, text)
        if kb_match:
            kb_match.usage_count += 1
            await session.commit()
            return web.json_response({
                "type": "answer",
                "text": kb_match.answer,
            })

        t0 = time.time()
        try:
            llm_result = await _ask_llm(bot_id, text, context)
            duration_ms = int((time.time() - t0) * 1000)
            _record_success()
        except APIError as exc:
            duration_ms = int((time.time() - t0) * 1000)
            _record_failure()
            logger.warning("Groq API error for %s: %s", bot_id, exc)
            async with father_sm() as fs:
                await _log_cost(fs, "mixtral-8x7b-32768", duration_ms, False, str(exc))
                await fs.commit()
            return web.json_response({
                "type": "unknown",
                "text": "Trenutno ne mogu da odgovorim na pitanje. Molim vas pokusajte kasnije.",
            })

        answer_type = llm_result.get("type", "unknown")
        answer_text = llm_result.get("text", "Nemam te informacije...")

        # Log to child_bot_questions
        if owner:
            await _log_question(session, owner.id, text)

        # Cache successful answers in KB
        if answer_type == "answer" and owner:
            await _save_to_knowledge_base(session, owner.id, text, answer_text)

        await session.commit()

    # Log cost in father schema
    async with father_sm() as fs:
        await _log_cost(fs, "mixtral-8x7b-32768", duration_ms, True)
        await fs.commit()

    return web.json_response({
        "type": answer_type,
        "text": answer_text,
    })
```

- [ ] **Register module in `src/father/routes/__init__.py`**

Change import block to:

```python
from . import (
    analytics,
    bots,
    fallback,
    feature_requests,
    forwarder,
    health,
)
```

- [ ] **Create test file `tests/unit/test_father_fallback_routes.py`**

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from src.father.routes.fallback import (
    _build_business_context,
    _is_circuit_open,
    _record_failure,
    _record_success,
    _circuit_breaker,
)


class TestBuildBusinessContext:
    def test_with_data(self):
        class MockService:
            name = "Sisanje"
            duration_minutes = 30
            price = 15

        class MockEmployee:
            name = "Marko"

        class MockLocation:
            name = "Glavna"
            address = "Glavna 5"

        class MockSchedule:
            day_of_week = 0
            start_time = "09:00"
            end_time = "17:00"

        ctx = _build_business_context(
            [MockService()],
            [MockEmployee()],
            [MockLocation()],
            [MockSchedule()],
        )
        assert "Sisanje" in ctx
        assert "Marko" in ctx
        assert "Glavna" in ctx
        assert "ponedeljak" in ctx

    def test_with_empty_data(self):
        ctx = _build_business_context([], [], [], [])
        assert "nema definisanih" in ctx
        assert "nije definisano" in ctx


class TestCircuitBreaker:
    def test_closed_initially(self):
        _circuit_breaker["open_since"] = 0
        _circuit_breaker["failure_count"] = 0
        assert not _is_circuit_open()

    def test_opens_after_3_failures(self):
        _circuit_breaker["open_since"] = 0
        _circuit_breaker["failure_count"] = 0
        _record_failure()
        _record_failure()
        _record_failure()
        assert _circuit_breaker["open_since"] > 0

    def test_resets_on_success(self):
        _circuit_breaker["open_since"] = 0
        _circuit_breaker["failure_count"] = 2
        _record_success()
        assert _circuit_breaker["failure_count"] == 0


class TestFallbackEndpoint:
    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback.chat_completion", return_value='{"type": "answer", "text": "Danas je 30. jul 2026."}')
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_returns_answer(self, mock_sm, mock_chat, mock_cb):
        mock_session = AsyncMock()
        mock_execute = AsyncMock()
        mock_execute.scalar_one_or_none.return_value = None
        mock_execute.scalars.return_value.all.return_value = []
        mock_session.execute.return_value = mock_execute
        mock_session.commit = AsyncMock()
        mock_sm.return_value.__aenter__.return_value = mock_session

        from src.father.routes.fallback import fallback_handler

        app = web.Application()
        app["db_cfg"] = MagicMock()

        request = web.Request(
            method="POST",
            path="/api/fallback",
            headers={"Content-Type": "application/json"},
        )
        request._app = app
        request._body = b'{"bot_id": "test-123", "text": "Koji je dan?"}'

        resp = await fallback_handler(request)
        assert resp.status == 200
        body = await resp.json()
        assert body["type"] == "answer"

    @patch("src.father.routes.fallback._is_circuit_open", return_value=True)
    async def test_circuit_breaker_returns_early(self, mock_cb):
        from src.father.routes.fallback import fallback_handler

        app = web.Application()
        app["db_cfg"] = MagicMock()

        request = web.Request(
            method="POST",
            path="/api/fallback",
            headers={"Content-Type": "application/json"},
        )
        request._app = app
        request._body = b'{"bot_id": "test-123", "text": "Pitanje"}'

        resp = await fallback_handler(request)
        assert resp.status == 200
        body = await resp.json()
        assert body["type"] == "unknown"

    async def test_missing_fields(self):
        from src.father.routes.fallback import fallback_handler

        app = web.Application()
        app["db_cfg"] = MagicMock()

        request = web.Request(
            method="POST",
            path="/api/fallback",
            headers={"Content-Type": "application/json"},
        )
        request._app = app
        request._body = b'{"bot_id": "test-123"}'

        resp = await fallback_handler(request)
        assert resp.status == 400
```

- [ ] **Run tests**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && python3 -m pytest tests/unit/test_knowledge_base_model.py tests/unit/test_father_fallback_routes.py -v
```

Expected: 8+ PASS

---

### Task 3: Child bot fallback handler + tests + main.py registration

**Files:**
- Create: `src/handlers/fallback.py`
- Modify: `src/bot/child/main.py` (register handler as last)
- Create: `tests/unit/test_fallback_handler.py`

**Interfaces:**
- Consumes: Father `POST /api/fallback` (Task 2)
- Produces: `fallback_handler` as last `MessageHandler` in `build_app()`

- [ ] **Create `src/handlers/fallback.py`**

```python
from __future__ import annotations

import logging

import httpx
from telegram import Update
from telegram.ext import ContextTypes, MessageHandler, filters

logger = logging.getLogger(__name__)

FATHER_FALLBACK_URL = "http://127.0.0.1:8001/api/fallback"


async def handle_fallback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    text = update.message.text
    if not text:
        return

    bot_id = context.bot_data.get("_bot_id", "config")

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                FATHER_FALLBACK_URL,
                json={
                    "bot_id": bot_id,
                    "text": text,
                },
            )
            if resp.status_code != 200:
                logger.warning("Father returned status %d for %s", resp.status_code, bot_id)
                return
            result = resp.json()
    except httpx.ConnectError:
        logger.warning("Father fallback unreachable (bot_id=%s)", bot_id)
        return
    except Exception:
        logger.exception("Father fallback error (bot_id=%s)", bot_id)
        return

    response_text = result.get("text", "")
    if response_text:
        await update.message.reply_text(response_text)


fallback_handler = MessageHandler(
    filters.TEXT & ~filters.COMMAND,
    handle_fallback,
)
```

- [ ] **Register in `src/bot/child/main.py`**

Add import at top (after existing imports):

```python
from src.handlers.fallback import fallback_handler
```

Add as LAST handler before `return app`:

```python
    app.add_handler(fallback_handler)
```

- [ ] **Create `tests/unit/test_fallback_handler.py`**

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Message, Update, User
from telegram.ext import ContextTypes

from src.handlers.fallback import handle_fallback, fallback_handler


class TestFallbackHandlerRegistration:
    def test_handler_is_message_handler(self):
        from telegram.ext import MessageHandler
        assert isinstance(fallback_handler, MessageHandler)

    def test_handler_filters_text_no_commands(self):
        from telegram.ext import filters
        assert fallback_handler.filters == filters.TEXT & ~filters.COMMAND


class TestHandleFallback:
    @pytest.fixture
    def mock_update(self):
        user = MagicMock(spec=User)
        user.id = 12345
        msg = MagicMock(spec=Message)
        msg.text = "Koji je danas dan?"
        update = MagicMock(spec=Update)
        update.message = msg
        update.effective_user = user
        return update

    @pytest.fixture
    def mock_context(self):
        ctx = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
        ctx.bot_data = {"_bot_id": "test-bot"}
        ctx.user_data = {}
        return ctx

    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_calls_father_and_replies(self, mock_client_cls, mock_update, mock_context):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = AsyncMock(return_value={
            "type": "answer",
            "text": "Danas je 30. jul 2026.",
        })
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client

        await handle_fallback(mock_update, mock_context)

        mock_client.post.assert_called_once()
        assert mock_update.message.reply_text.called

    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_silent_on_connection_error(self, mock_client_cls, mock_update, mock_context):
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(side_effect=httpx.ConnectError("connection refused"))
        mock_client_cls.return_value = mock_client

        await handle_fallback(mock_update, mock_context)

        assert not mock_update.message.reply_text.called

    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_silent_on_non_200(self, mock_client_cls, mock_update, mock_context):
        mock_resp = MagicMock()
        mock_resp.status_code = 500
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client

        await handle_fallback(mock_update, mock_context)

        assert not mock_update.message.reply_text.called

    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_empty_text_ignored(self, mock_client_cls, mock_update, mock_context):
        mock_update.message.text = ""
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client_cls.return_value = mock_client

        await handle_fallback(mock_update, mock_context)

        assert not mock_client.post.called
```

- [ ] **Run all tests**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && python3 -m pytest tests/unit/ -v
```

Expected: all existing tests + 3 new test files pass
