# Dostava neprepoznatih klijentskih poruka vlasniku — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kada klijent pošalje poruku koju bot ne prepozna, vlasnik dobije poruku sa sadržajem — odmah ili kroz postojeći tok pitanja sa dugmadima — bez duplih obaveštenja.

**Architecture:** Popravlja se koren problema: model `llama-3.3-70b-versatile` više ne postoji na Groq-u (404) pa se svaka neprepoznata poruka gubi. Uvodi se konstanta `DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"` na jednom mestu, father-ov `/api/fallback` vraća `escalate: true` i na error putanjama, a child šalje vlasniku direktno obaveštenje kada eskalacija ne prođe. Dnevni izveštaj dobija tačan naslov sekcije.

**Tech Stack:** Python 3.12, python-telegram-bot 20.x, aiohttp, sqlalchemy asyncio, Groq API, pytest.

## Global Constraints

- Coverage floor: `pytest --cov=src --cov-fail-under=90` (slabo ≥90%).
- `ruff check src/ tests/` mora biti čisto pre svakog komita.
- Pokretanje testova iz repoa (venv nije u PATH): `.venv/bin/python -m pytest ...`.
- Pre-commit house-rules zahteva `ruff` u PATH → **komituj** sa `PATH="$PWD/.venv/bin:$PATH" git commit ...`.
- BEZ komentara u kodu osim ako je eksplicitno traženo.
- Korisničke poruke na srpskom (latinični tekst).

---

### Task 1: Zajednička konstanta modela `DEFAULT_GROQ_MODEL` (S1)

**Files:**
- Modify: `src/father/groq_client.py:21`
- Modify: `src/father/routes/fallback.py:44` (import linija) i `:35` (FALLBACK_MODEL)
- Modify: `src/crews/father/config.py:1-9` (import + default)
- Modify: `src/crews/godfather/config.py:1-9`
- Modify: `src/handlers/guidance.py:304`
- Test: `tests/unit/test_crews_father_config.py`, `tests/unit/test_crews_godfather_config.py`, `tests/unit/test_father_fallback_routes.py`, `tests/unit/test_guidance.py`

**Interfaces:**
- Consumes: ništa (prvi task).
- Produces: `DEFAULT_GROQ_MODEL: str` u `src/father/groq_client.py`. Kasniji taskovi NE zavise od njega direktno, ali `FALLBACK_MODEL` mora ostati == `DEFAULT_GROQ_MODEL`.

- [ ] **Step 1: Ažuriraj postojеćе testove da zahtevaju novu konstantu (failing)**

U `tests/unit/test_crews_father_config.py`:

```python
from src.crews.father.config import estimate_cost, father_get_llm
from src.father.groq_client import DEFAULT_GROQ_MODEL


def test_father_llm_defaults():
    llm = father_get_llm()
    assert llm is not None
    assert llm.model == DEFAULT_GROQ_MODEL
```

U `tests/unit/test_crews_godfather_config.py`:

```python
from src.crews.godfather.config import godfather_get_llm
from src.father.groq_client import DEFAULT_GROQ_MODEL


def test_godfather_llm_defaults():
    llm = godfather_get_llm()
    assert llm is not None
    assert llm.model == DEFAULT_GROQ_MODEL
```

U `tests/unit/test_father_fallback_routes.py`, na kraj fajla dodati:

```python
class TestFallbackModelConstant:
    def test_fallback_model_matches_default(self):
        from src.father.groq_client import DEFAULT_GROQ_MODEL
        from src.father.routes.fallback import FALLBACK_MODEL

        assert FALLBACK_MODEL == DEFAULT_GROQ_MODEL
```

U `tests/unit/test_guidance.py`, na kraj fajla dodati:

```python
class TestAiGuidanceModel:
    @pytest.mark.asyncio
    async def test_ai_guidance_uses_default_model(self):
        from unittest.mock import AsyncMock, MagicMock

        from src.father.groq_client import DEFAULT_GROQ_MODEL
        from src.handlers.guidance import _ai_guidance

        class FakeContent:
            content = "odgovor"

        class FakeChoice:
            message = FakeContent()

        class FakeResponse:
            choices = [FakeChoice()]

        client = AsyncMock()
        client.chat.completions.create = AsyncMock(return_value=FakeResponse())
        update = MagicMock()
        update.message.text = "pitanje"
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.user_data = {"_ai_help_count": 0}

        with (
            patch.dict("os.environ", {"GROQ_API_KEY": "test-key"}),
            patch("groq.AsyncGroq", return_value=client),
        ):
            result = await _ai_guidance(update, context)

        assert result is True
        assert client.chat.completions.create.call_args.kwargs["model"] == DEFAULT_GROQ_MODEL
        assert client.chat.completions.create.call_args.kwargs["model"] != "llama-3.3-70b-versatile"
```

- [ ] **Step 2: Run testove da potvrdiš da padaju**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_father_config.py tests/unit/test_crews_godfather_config.py tests/unit/test_father_fallback_routes.py tests/unit/test_guidance.py -v`
Expected: FAIL — `DEFAULT_GROQ_MODEL` ne postoji (ImportError) i/ili `llm.model != DEFAULT_GROQ_MODEL`.

- [ ] **Step 3: Implementacija — konstanta i 5 pozivnih mesta**

U `src/father/groq_client.py`, dodati konstantu i promeniti default:

```python
from __future__ import annotations

import logging
import os

from groq import AsyncGroq

logger = logging.getLogger(__name__)

DEFAULT_GROQ_MODEL = "openai/gpt-oss-120b"


def get_groq_client() -> AsyncGroq:
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise ValueError("GROQ_API_KEY environment variable is not set")
    return AsyncGroq(api_key=api_key)


async def chat_completion(
    system_prompt: str,
    user_message: str,
    model: str = DEFAULT_GROQ_MODEL,
    temperature: float = 0.1,
) -> str:
```

U `src/father/routes/fallback.py`, zameniti import i `FALLBACK_MODEL`:

```python
from src.father.groq_client import DEFAULT_GROQ_MODEL, chat_completion
```
```python
FALLBACK_MODEL = DEFAULT_GROQ_MODEL
```

U `src/crews/father/config.py` dodati import i promeniti `father_get_llm`:

```python
from src.father.groq_client import DEFAULT_GROQ_MODEL
```
```python
def father_get_llm() -> FakeLLM:
    model = os.environ.get("FATHER_AI_MODEL", DEFAULT_GROQ_MODEL)
    return FakeLLM(model=model)
```

U `src/crews/godfather/config.py` dodati import i promeniti `godfather_get_llm`:

```python
from src.father.groq_client import DEFAULT_GROQ_MODEL
```
```python
def godfather_get_llm() -> FakeLLM:
    model = os.environ.get("GODFATHER_AI_MODEL", DEFAULT_GROQ_MODEL)
    return FakeLLM(model=model)
```

U `src/handlers/guidance.py`, u vrh fajla (pored postojećih importa):

```python
from src.father.groq_client import DEFAULT_GROQ_MODEL
```

i u `_ai_guidance`, zameniti:

```python
        response = await client.chat.completions.create(
            model="llama-3.3-70b-versatile",
```
sa:
```python
        response = await client.chat.completions.create(
            model=DEFAULT_GROQ_MODEL,
```

- [ ] **Step 4: Run testove da potvrdiš da prolaze**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_father_config.py tests/unit/test_crews_godfather_config.py tests/unit/test_father_fallback_routes.py tests/unit/test_guidance.py -v`
Expected: PASS.

- [ ] **Step 5: Ruff + commit**

Run: `.venv/bin/ruff check src/ tests/` — Expected: `All checks passed!`
Run: `PATH="$PWD/.venv/bin:$PATH" git add -A && PATH="$PWD/.venv/bin:$PATH" git commit -m "fix(ai): umesto mrtvog llama-3.3-70b-versatile koristi openai/gpt-oss-120b"`

---

### Task 2: Father fallback — `escalate: true` na error putanjama (S2)

**Files:**
- Modify: `src/father/routes/fallback.py` (circuit-open, budget, APIError odgovori)
- Test: `tests/unit/test_father_fallback_routes.py`

**Interfaces:**
- Consumes: `FALLBACK_MODEL` (Task 1), postojеći `fallback_handler`.
- Produces: odgovori `/api/fallback` sadrže `escalate` bool na svim putanjama „ne mogu da odgovorim". Child (Task 3) čita `result.get("escalate", False)`.

- [ ] **Step 1: Napiši failing testove**

U `tests/unit/test_father_fallback_routes.py`, na kraj dodati:

```python
import pytest
from groq import APIError


class TestFallbackEscalateOnError:
    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_api_error_returns_escalate_true(self, mock_sm, mock_budget, mock_cb):
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch(
                "src.father.routes.fallback.chat_completion",
                side_effect=APIError("model not found 404"),
            ),
            patch("src.father.routes.fallback._query_knowledge_base", return_value=None),
        ):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "Dobar dan"}')
            resp = await fallback_handler(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["type"] == "unknown"
        assert body["escalate"] is True
        assert body["context"] != ""

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=0)
    @patch("src.father.routes.fallback._client_limiter.allow", return_value=True)
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_budget_exhausted_returns_escalate_true(
        self, mock_sm, mock_client, mock_budget, mock_cb
    ):
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
        ):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "Pitanje"}')
            resp = await fallback_handler(request)
        body = json.loads(resp.body)
        assert body["type"] == "unknown"
        assert body["escalate"] is True
        assert body["context"] != ""

    @patch("src.father.routes.fallback._is_circuit_open", return_value=True)
    async def test_circuit_open_returns_escalate_true(self, mock_cb):
        from src.father.routes.fallback import fallback_handler

        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "Pitanje"}')
            resp = await fallback_handler(request)
        body = json.loads(resp.body)
        assert body["type"] == "unknown"
        assert body["escalate"] is True
```

- [ ] **Step 2: Run testove da potvrdiš da padaju**

Run: `.venv/bin/python -m pytest tests/unit/test_father_fallback_routes.py -v`
Expected: FAIL — `body["escalate"] is True` — trenutno nema `escalate` ključa (None).

- [ ] **Step 3: Implementacija — tri error putanje**

U `src/father/routes/fallback.py`:

Circuit breaker open (dodati `escalate`; `context` nije dostupan pre open-a):

```python
    if _is_circuit_open(bot_id):
        logger.info("Circuit breaker open — skipping LLM for %s", bot_id)
        return web.json_response(
            {
                "type": "unknown",
                "text": "Trenutno ne mogu da odgovorim na pitanje. Molim vas pokusajte kasnije.",
                "escalate": True,
            }
        )
```

Budget exhausted (unutar `_child_session`, `context` dostupan):

```python
        if not call_llm:
            logger.info("LLM budget exhausted for %s", bot_id)
            return web.json_response(
                {
                    "type": "unknown",
                    "text": "Nemam te informacije, potrudicu se da ih za vas dobavim!",
                    "escalate": True,
                    "context": context,
                }
            )
```

APIError catch (unutar `_child_session`, `context` dostupan):

```python
        except APIError as exc:
            duration_ms = int((time.time() - t0) * 1000)
            _record_failure(bot_id)
            logger.warning("Groq API error for %s: %s", bot_id, exc)
            async with father_sm() as fs:
                await _log_cost(fs, FALLBACK_MODEL, duration_ms, False, str(exc))
                await fs.commit()
            return web.json_response(
                {
                    "type": "unknown",
                    "text": "Trenutno ne mogu da odgovorim na pitanje. Molim vas pokusajte kasnije.",
                    "escalate": True,
                    "context": context,
                }
            )
```

- [ ] **Step 4: Run testove da potvrdiš da prolaze**

Run: `.venv/bin/python -m pytest tests/unit/test_father_fallback_routes.py -v`
Expected: PASS. Posebno proveri da i `test_circuit_breaker_returns_early`, `test_budget_exhausted_skips_llm` i `test_client_throttled_skips_llm` i dalje prolaze (client throttle OSTOJI bez escalate).

- [ ] **Step 5: Ruff + commit**

Run: `.venv/bin/ruff check src/ tests/` — Expected: `All checks passed!`
Run: `PATH="$PWD/.venv/bin:$PATH" git add -A && PATH="$PWD/.venv/bin:$PATH" git commit -m "fix(father): escalate i pri padu LLM-a (APIError/circuit/budget)"`

---

### Task 3: Child — trenutna notifikacija vlasnika bez duplikata (S3)

**Files:**
- Modify: `src/handlers/fallback.py`
- Test: `tests/unit/test_fallback_handler.py`

**Interfaces:**
- Consumes: `_owner_id`, `_sessionmaker` u `context.bot_data`; father odgovor sa `escalate` (Task 2).
- Produces: `_notify_owner(context, user, text, bot_answer="") -> bool` i `_owner_notice(...) -> str`. Kasniji taskovi ih ne koriste, samo testovi.

- [ ] **Step 1: Napiši failing testove**

U `tests/unit/test_fallback_handler.py`, na kraj dodati:

```python
class TestOwnerNotification:
    @pytest.fixture
    def notify_context(self, mock_context, mock_cfg):
        mock_context.bot_data["_owner_id"] = mock_cfg.bot.owner_id
        mock_context.bot = AsyncMock()
        return mock_context

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_notifies_owner_when_answer(
        self, mock_client_cls, mock_load, mock_update, notify_context, mock_cfg
    ):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"type": "answer", "text": "Danas je lep dan."})
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()):
            await handle_fallback(mock_update, notify_context)

        sent = notify_context.bot.send_message.await_args
        assert sent.kwargs["chat_id"] == 999
        assert "Koji je danas dan?" in sent.kwargs["text"]
        assert notify_context.bot.send_message.await_count == 1

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_skips_notification_for_owner_message(
        self, mock_client_cls, mock_load, mock_update, notify_context, mock_cfg
    ):
        mock_update.effective_user.id = mock_cfg.bot.owner_id
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"type": "answer", "text": "Pomoc: /setup"})
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()):
            await handle_fallback(mock_update, notify_context)

        assert not notify_context.bot.send_message.called

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_notifies_owner_when_escalation_fails(
        self, mock_client_cls, mock_load, mock_update, notify_context, mock_cfg
    ):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(
            return_value={"type": "unknown", "text": "Nemam te informacije", "escalate": True}
        )
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with (
            patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()),
            patch("src.handlers.questions.escalate_question", new=AsyncMock(return_value=False)),
        ):
            await handle_fallback(mock_update, notify_context)

        assert notify_context.bot.send_message.await_count == 1

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_no_notification_when_escalated(
        self, mock_client_cls, mock_load, mock_update, notify_context, mock_cfg
    ):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(
            return_value={"type": "unknown", "text": "Nemam te informacije", "escalate": True}
        )
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with (
            patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()),
            patch("src.handlers.questions.escalate_question", new=AsyncMock(return_value=True)),
        ):
            await handle_fallback(mock_update, notify_context)

        assert not notify_context.bot.send_message.called

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_notifies_owner_on_connection_error(
        self, mock_client_cls, mock_load, mock_update, notify_context, mock_cfg
    ):
        import httpx

        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(side_effect=httpx.ConnectError("refused"))
        mock_client_cls.return_value = mock_client
        mock_load.return_value = mock_cfg

        with patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()):
            await handle_fallback(mock_update, notify_context)

        assert notify_context.bot.send_message.await_count == 1

    @patch("src.handlers.fallback.load_config")
    @patch("src.handlers.fallback.httpx.AsyncClient")
    async def test_owner_notice_throttled_per_client_day(
        self, mock_client_cls, mock_load, mock_update, mock_cfg
    ):
        from src.handlers.fallback import MAX_OWNER_NOTICES_PER_CLIENT_DAY

        session = AsyncMock()
        session.scalar = AsyncMock(return_value=MAX_OWNER_NOTICES_PER_CLIENT_DAY)
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.return_value = cm

        ctx = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
        ctx.bot_data = {
            "_bot_id": "test-bot",
            "_sessionmaker": sm,
            "_owner_id": mock_cfg.bot.owner_id,
        }
        ctx.bot = AsyncMock()
        mock_load.return_value = mock_cfg
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json = MagicMock(return_value={"type": "answer", "text": "OK"})
        mock_client = AsyncMock()
        mock_client.__aenter__.return_value = mock_client
        mock_client.post = AsyncMock(return_value=mock_resp)
        mock_client_cls.return_value = mock_client

        with patch("src.handlers.unmet_demand.log_unmet_demand", new=AsyncMock()):
            await handle_fallback(mock_update, ctx)

        assert not ctx.bot.send_message.called
        assert not session.commit.called
```

- [ ] **Step 2: Run testove da potvrdiš da padaju**

Run: `.venv/bin/python -m pytest tests/unit/test_fallback_handler.py -v`
Expected: FAIL — `notify_context.bot.send_message` nije pozvan (trenutno nema notifikacije).

- [ ] **Step 3: Implementacija — helperi + ugradnja u `handle_fallback`**

U `src/handlers/fallback.py` dodati pomoćne funkcije (posle `_UNAVAILABLE_TEXT` / `_resolve_role`):

```python
MAX_OWNER_NOTICES_PER_CLIENT_DAY = 5


def _owner_notice(
    client_name: str | None, client_id: int | None, text: str, bot_answer: str = ""
) -> str:
    name = client_name or f"klijent #{client_id or '?'}"
    lines = ["👤 Nova poruka klijenta:", f"Od: {name} (#{client_id})", f"💬 {text}"]
    if bot_answer:
        lines.append(f"🤖 Odgovor: {bot_answer}")
    return "\n".join(lines)


async def _notify_owner(context, user, text: str, bot_answer: str = "") -> bool:
    owner_id = context.bot_data.get("_owner_id")
    if owner_id is None or user.id == owner_id:
        return False
    bot = getattr(context, "bot", None)
    if bot is None:
        return False
    sm = context.bot_data.get("_sessionmaker")
    if sm is not None:
        try:
            from datetime import datetime, timezone

            from sqlalchemy import func, select

            from src.models.child import UnmetDemand

            start_of_day = datetime.now(timezone.utc).replace(
                hour=0, minute=0, second=0, microsecond=0
            )
            async with sm() as session:
                notified = (
                    await session.scalar(
                        select(func.count(UnmetDemand.id)).where(
                            UnmetDemand.client_telegram_id == user.id,
                            UnmetDemand.is_notified.is_(True),
                            UnmetDemand.created_at >= start_of_day,
                        )
                    )
                    or 0
                )
                if notified >= MAX_OWNER_NOTICES_PER_CLIENT_DAY:
                    logger.info("Owner notice throttled for client %s", user.id)
                    return False
                result = await session.execute(
                    select(UnmetDemand)
                    .where(
                        UnmetDemand.client_telegram_id == user.id,
                        UnmetDemand.client_message == text,
                    )
                    .order_by(UnmetDemand.id.desc())
                    .limit(1)
                )
                demand = result.scalars().first()
                notice = _owner_notice(user.full_name or "", user.id, text, bot_answer)
                try:
                    await bot.send_message(chat_id=owner_id, text=notice)
                except Exception:
                    logger.exception("Failed to notify owner about fallback message")
                    return False
                if demand is not None:
                    demand.is_notified = True
                await session.commit()
                return True
        except Exception:
            logger.exception("Failed to notify owner about fallback message")
            return False
    notice = _owner_notice(user.full_name or "", user.id, text, bot_answer)
    try:
        await bot.send_message(chat_id=owner_id, text=notice)
        return True
    except Exception:
        logger.exception("Failed to notify owner about fallback message")
        return False
```

Promeniti `handle_fallback`:

a) U error/`ConnectError`/`Exception` granama, posle `await update.message.reply_text(_UNAVAILABLE_TEXT)` dodati `await _notify_owner(context, user, text.strip())`. Sva tri mesta (`resp.status_code != 200`, `httpx.ConnectError`, `except Exception`).

b) Eskalacioni blok promeniti iz (trenutno):

```python
    if answer_type in ("unknown", "out_of_domain") and result.get("escalate", False):
        from src.handlers.questions import escalate_question

        try:
            escalated = await escalate_question(context, user, text.strip(), result)
        except Exception:
            logger.exception("Failed to escalate question (bot_id=%s)", bot_id)
            escalated = False
        if escalated:
            await update.message.reply_text(
                "Prosleđujem vaše pitanje vlasniku, javićemo se. 🙌"
            )
            return
```

u:

```python
    if answer_type in ("unknown", "out_of_domain") and result.get("escalate", False):
        from src.handlers.questions import escalate_question

        try:
            escalated = await escalate_question(context, user, text.strip(), result)
        except Exception:
            logger.exception("Failed to escalate question (bot_id=%s)", bot_id)
            escalated = False
        if not escalated:
            await _notify_owner(context, user, text.strip())
        await update.message.reply_text("Prosleđujem vaše pitanje vlasniku, javićemo se. 🙌")
        return
```

c) Na kraju (posle bloka `if response_text:`), dodati notifikaciju za ANSWER slučaj:

```python
    if response_text:
        await update.message.reply_text(response_text)
    await _notify_owner(context, user, text.strip(), response_text)
```

(`_notify_owner` interno preskače vlasnika i slučajeve bez `_owner_id`.)

- [ ] **Step 4: Run testove da potvrdiš da prolaze**

Run: `.venv/bin/python -m pytest tests/unit/test_fallback_handler.py -v`
Expected: PASS (stari i novi testovi). Proveri `test_calls_father_with_auth_and_sender`, `test_no_escalation_without_escalate_flag`, `test_escalates_unknown_question` — contextovi bez `_owner_id` preskaču notifikaciju.

- [ ] **Step 5: Ruff + commit**

Run: `.venv/bin/ruff check src/ tests/` — Expected: `All checks passed!`
Run: `PATH="$PWD/.venv/bin:$PATH" git add -A && PATH="$PWD/.venv/bin:$PATH" git commit -m "feat(fallback): vlasnik odmah dobija neprepoznate klijentske poruke"`

---

### Task 4: Dnevni izveštaj — tačan naslov sekcije (S4)

**Files:**
- Modify: `src/services/reporter.py:139-147`
- Test: `tests/unit/test_reporter.py`

**Interfaces:**
- Consumes: ništa novo.
- Produces: izveštaj sa sekcijom `📥 Neprepoznate poruke:`.

- [ ] **Step 1: Napiši failing test**

U `tests/unit/test_reporter.py`, na kraj dodati:

```python
async def test_report_warnings_use_new_label():
    sm = await _make_sm([0, 0, 0, 0, 0.0, 0, 1, 0])

    result = await generate_daily_report(sm, owner_id=1)
    assert isinstance(result, ReportData)
    assert "📥 Neprepoznate poruke:" in result.text
    assert "Nepročitano" not in result.text
```

- [ ] **Step 2: Run test da potvrdiš da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_reporter.py::test_report_warnings_use_new_label -v`
Expected: FAIL — `"📥 Neprepoznate poruke:"` nije u tekstu.

- [ ] **Step 3: Implementacija**

U `src/services/reporter.py`, promeniti naslov sekcije:

```python
    if unmet > 0 or features > 0:
        lines.extend(
            [
                "",
                "📥 Neprepoznate poruke:",
            ]
        )
```

- [ ] **Step 4: Run testove da potvrdiš da prolaze**

Run: `.venv/bin/python -m pytest tests/unit/test_reporter.py -v`
Expected: PASS (i `test_report_without_warnings`, koji traži `"Nepročitano" not in text`, prolazi).

- [ ] **Step 5: Ruff + commit**

Run: `.venv/bin/ruff check src/ tests/` — Expected: `All checks passed!`
Run: `PATH="$PWD/.venv/bin:$PATH" git add -A && PATH="$PWD/.venv/bin:$PATH" git commit -m "fix(izvestaj): naslov Neprepoznate poruke umesto Nepročitano"`

---

### Task 5: Finalna verifikacija + deploy

**Files:**
- Bez izmena (verifikacija).

- [ ] **Step 1: Cela suita + coverage**

Run: `.venv/bin/python -m pytest --cov=src --cov-report=term-missing tests/ -q 2>&1 | tail -5`
Expected: `2225 passed` (ili više sa novim testovima), `Required test coverage of 90% reached`, TOTAL ≥90%.

- [ ] **Step 2: Ruff cela baza ili `src/ tests/`**

Run: `.venv/bin/ruff check src/ tests/` — Expected: `All checks passed!`

- [ ] **Step 3: Git status i istorija**

Run: `git status --short --branch && git log --oneline -5`
Expected: čist worktree, 4 nova komita na vrhu.

- [ ] **Step 4: Deploy (uz saglasnost korisnika)**

Pitaj korisnika za restart father-a i child-a (nije automatsko):

```bash
systemctl --user restart father-bot.service child-bot@frizer-e276ed25.service godfather-bot.service
```

Zatim ručna provera na Telegramu: klijent pošalje neprepoznatu poruku → vlasnik dobije obaveštenje; dnevni izveštaj ponovo ispravan.

---

## Self-Review

**Spec coverage:**
- S1 (model konstanta, 5 mesta) → Task 1. ✓
- S2 (escalate na APIError/circuit/budget) → Task 2. ✓
- S3 (child notifikacija bez duplikata) → Task 3. ✓
- S4 (naslov izveštaja) → Task 4. ✓
- S5 (testovi za sve + cela suita/coverage/ruff) → Task 1-5. ✓
- Egde-case „propala eskalacija → B isporuči" → Task 3 (`escalate_question` False → `_notify_owner`). ✓
- Zaštita od preplavljivanja B (max 5/klijent/dan) → Task 3 (`MAX_OWNER_NOTICES_PER_CLIENT_DAY`, `test_owner_notice_throttled_per_client_day`). ✓

**Placeholder scan:** nema TBD/TODO; svaki korak ima kompletan kod i komandu.

**Type consistency:** `_notify_owner(context, user, text, bot_answer="") -> bool`, `_owner_notice(...) -> str`; `DEFAULT_GROQ_MODEL: str`; testovi pozivaju iste potpise.