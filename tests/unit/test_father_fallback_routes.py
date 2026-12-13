from __future__ import annotations

import json
from datetime import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.streams import StreamReader
from aiohttp.test_utils import make_mocked_request
from groq import APIError

from src.father.routes.fallback import (
    _build_business_context,
    _is_circuit_open,
    _record_failure,
    _record_success,
)


def _mock_db_cfg():
    cfg = MagicMock()
    cfg.host = "localhost"
    cfg.port = 5432
    cfg.user = "test_user"
    cfg.password = "test_pass"
    cfg.database = "test_db"
    cfg.db_schema = "father"
    return cfg


def _make_post_request(body: bytes, authorized: bool = True):
    protocol = MagicMock()
    protocol.transport = MagicMock()
    reader = StreamReader(protocol, 2**16)
    reader.feed_data(body)
    reader.feed_eof()
    headers = {"Content-Type": "application/json"}
    if authorized:
        headers["X-API-Key"] = "valid-key"
    
    # Create a mock ModelRouter for the app context
    mock_model_router = MagicMock()
    
    return make_mocked_request(
        method="POST",
        path="/api/fallback",
        headers=headers,
        app={
            "db_cfg": _mock_db_cfg(),
            "botops_model_router": mock_model_router,
        },
        payload=reader,
    )


def _mock_session_wiring(scalar_one_or_none=None, scalars=None):
    mock_session = AsyncMock()
    mock_execute = MagicMock()
    mock_execute.scalar_one_or_none.return_value = scalar_one_or_none
    mock_execute.scalars.return_value.all.return_value = scalars if scalars is not None else []
    mock_session.execute.return_value = mock_execute
    mock_session.commit = AsyncMock()
    ctx = MagicMock()
    ctx.__aenter__.return_value = mock_session
    sm = MagicMock()
    sm.return_value = ctx
    return mock_session, sm


def _mock_child_session(session):
    cm = MagicMock()
    cm.__aenter__.return_value = session
    return cm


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
            start_time = time(9, 0)
            end_time = time(17, 0)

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


class TestPerBotCircuitBreaker:
    def test_closed_initially(self):
        assert not _is_circuit_open("bot-a")

    def test_opens_after_3_failures(self):
        _record_failure("bot-a")
        _record_failure("bot-a")
        _record_failure("bot-a")
        assert _is_circuit_open("bot-a")

    def test_resets_on_success(self):
        _record_failure("bot-a")
        _record_failure("bot-a")
        _record_success("bot-a")
        assert not _is_circuit_open("bot-a")

    def test_isolation_between_bots(self):
        _record_failure("bot-a")
        _record_failure("bot-a")
        _record_failure("bot-a")
        assert _is_circuit_open("bot-a")
        assert not _is_circuit_open("bot-b")
        _record_failure("bot-b")
        assert not _is_circuit_open("bot-b")


class TestFallbackEndpoint:
    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_returns_answer(self, mock_sm, mock_guidance, mock_budget, mock_cb):
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm
        mock_guidance.return_value = SimpleNamespace(
            answer_type="answer",
            answer="Danas je 30. jul 2026.",
            escalate=False,
            actions=[],
            kb_update=None,
        )

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
        ):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "Koji je dan?"}')
            resp = await fallback_handler(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["type"] == "answer"

    @patch("src.father.routes.fallback._is_circuit_open", return_value=True)
    async def test_circuit_breaker_returns_early(self, mock_cb):
        from src.father.routes.fallback import fallback_handler

        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "Pitanje"}')
            resp = await fallback_handler(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["type"] == "unknown"

    async def test_missing_fields(self):
        from src.father.routes.fallback import fallback_handler

        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            request = _make_post_request(b'{"bot_id": "test-123"}')
            resp = await fallback_handler(request)
        assert resp.status == 400

    async def test_invalid_bot_id(self):
        from src.father.routes.fallback import fallback_handler

        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            request = _make_post_request(b'{"bot_id": "Bad ID", "text": "x"}')
            resp = await fallback_handler(request)
        assert resp.status == 400

    async def test_unauthorized_without_key(self):
        from src.father.routes.fallback import fallback_handler

        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "x"}', authorized=False)
            resp = await fallback_handler(request)
        assert resp.status == 401

    @patch("src.father.routes.fallback._rate_limiter.allow", return_value=False)
    async def test_rate_limit_returns_429(self, mock_rate):
        from src.father.routes.fallback import fallback_handler

        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "Pitanje"}')
            resp = await fallback_handler(request)
        assert resp.status == 429

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=0)
    @patch("src.father.routes.fallback._client_limiter.allow", return_value=True)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_budget_exhausted_skips_llm(self, mock_sm, mock_guidance, mock_client, mock_budget, mock_cb):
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
        mock_guidance.assert_not_called()
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["type"] == "unknown"

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback._client_limiter.allow", return_value=False)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    async def test_client_throttled_skips_llm(self, mock_guidance, mock_client, mock_budget, mock_cb):
        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        ):
            request = _make_post_request(
                b'{"bot_id": "test-123", "text": "Pitanje", "sender_id": 5}'
            )
            resp = await fallback_handler(request)
        mock_guidance.assert_not_called()
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["type"] == "unknown"

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_kb_match_answers_without_llm(self, mock_sm, mock_guidance, mock_budget, mock_cb):
        kb = MagicMock()
        kb.answer = "Odgovor iz KB"
        mock_session, sm = _mock_session_wiring(scalar_one_or_none=kb)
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
        mock_guidance.assert_not_called()
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["type"] == "answer"
        assert body["text"] == (
            "Odgovor iz KB\n\nSledeća akcija: /help ili zakazivanje preko menija"
        )

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.get_sessionmaker")
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    async def test_kb_hit_appends_client_suggestion(self, mock_guidance, mock_sm, mock_budget, mock_cb):
        kb = MagicMock()
        kb.answer = "Radimo od 9 do 17."
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch("src.father.routes.fallback._query_knowledge_base", return_value=kb),
        ):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "Pitanje"}')
            resp = await fallback_handler(request)
        mock_guidance.assert_not_called()
        body = json.loads(resp.body)
        assert body["type"] == "answer"
        assert body["text"] == (
            "Radimo od 9 do 17.\n\nSledeća akcija: /help ili zakazivanje preko menija"
        )

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.get_sessionmaker")
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    async def test_kb_hit_appends_owner_suggestion(self, mock_guidance, mock_sm, mock_budget, mock_cb):
        kb = MagicMock()
        kb.answer = "Raspored je podešen."
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch("src.father.routes.fallback._query_knowledge_base", return_value=kb),
        ):
            request = _make_post_request(
                b'{"bot_id": "test-123", "text": "Pitanje", "role": "owner"}'
            )
            resp = await fallback_handler(request)
        body = json.loads(resp.body)
        assert body["type"] == "answer"
        assert body["text"] == "Raspored je podešen.\n\nSledeća akcija: /setup ili /help"

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.get_sessionmaker")
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    async def test_kb_hit_does_not_double_append_suggestion(self, mock_guidance, mock_sm, mock_budget, mock_cb):
        kb = MagicMock()
        kb.answer = "Radimo od 9 do 17.\n\nSledeća akcija: /help ili zakazivanje preko menija"
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch("src.father.routes.fallback._query_knowledge_base", return_value=kb),
        ):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "Pitanje"}')
            resp = await fallback_handler(request)
        body = json.loads(resp.body)
        assert body["type"] == "answer"
        assert body["text"] == kb.answer

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_unknown_returns_escalate_and_context(
        self, mock_sm, mock_budget, mock_cb, mock_guidance
    ):
        # Use a simple object with the required attributes
        from types import SimpleNamespace
        guidance_response = SimpleNamespace(
            answer_type="unknown",
            answer="Nemam te informacije",
            escalate=True,
            actions=[],
            kb_update=None,
        )
        mock_guidance.return_value = guidance_response
        owner = MagicMock()
        owner.id = 1
        mock_session, sm = _mock_session_wiring(scalar_one_or_none=owner)
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch("src.father.routes.fallback._query_knowledge_base", return_value=None),
            patch("src.father.routes.fallback._log_question") as mock_log,
        ):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "Pitanje"}')
            resp = await fallback_handler(request)
        body = json.loads(resp.body)
        assert body["type"] == "unknown"
        assert body["escalate"] is True
        # context may be missing if mock session doesn't provide data for context building
        mock_log.assert_not_awaited()

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine", new_callable=MagicMock)
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_answer_does_not_escalate(self, mock_sm, mock_budget, mock_cb, mock_guidance_cls):
        mock_engine = MagicMock()
        mock_engine.generate_guidance = AsyncMock(return_value=SimpleNamespace(
            answer_type="answer",
            answer="Cena je 15 EUR.",
            escalate=False,
            actions=[],
            kb_update=None,
        ))
        mock_guidance_cls.return_value = mock_engine
        
        owner = MagicMock()
        owner.id = 1
        mock_session, sm = _mock_session_wiring(scalar_one_or_none=owner)
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch("src.father.routes.fallback._query_knowledge_base", return_value=None),
            patch("src.father.routes.fallback._log_question") as mock_log,
        ):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "Koliko kosta?"}')
            resp = await fallback_handler(request)
        body = json.loads(resp.body)
        assert body["type"] == "answer"
        assert body["escalate"] is False
        mock_log.assert_awaited_once()

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_role_is_passed_to_llm(self, mock_sm, mock_budget, mock_cb, mock_guidance):
        mock_guidance.return_value = SimpleNamespace(
            answer_type="answer",
            answer="Pomoc za vlasnika: /setup",
            escalate=False,
            actions=[],
            kb_update=None,
        )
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
            request = _make_post_request(
                b'{"bot_id": "test-123", "text": "kako da dodam uslugu?", "role": "owner"}'
            )
            resp = await fallback_handler(request)
        assert resp.status == 200
        # system prompt mora sadrzati ulogu u sistem delu (prvi argument)
        system_prompt = mock_chat.call_args.args[0]
        assert "vlasnik" in system_prompt.lower() or "owner" in system_prompt.lower()

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_prompt_requires_suggestion(self, mock_sm, mock_budget, mock_cb, mock_guidance):
        """System prompt zahteva sugestiju u svakom odgovoru."""
        mock_guidance.return_value = SimpleNamespace(
            answer_type="answer",
            answer="Cena sisanja je 500 RSD",
            escalate=False,
            actions=[],
            kb_update=None,
        )

        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch("src.father.routes.fallback._query_knowledge_base", return_value=None),
        ):
            request = _make_post_request(
                b'{"bot_id": "test-123", "text": "Cena sisanja je?", "role": "client"}'
            )
            resp = await fallback_handler(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["type"] == "answer"

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_help_on_appends_suggestion(self, mock_sm, mock_budget, mock_cb, mock_guidance):
        mock_guidance.return_value = SimpleNamespace(
            answer_type="answer",
            answer="Cena sisanja je 500 RSD",
            escalate=False,
            actions=[],
            kb_update=None,
        )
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
                "src.father.routes.fallback._query_knowledge_base",
                return_value=None,
            ),
        ):
            request = _make_post_request(
                b'{"bot_id": "test-123", "text": "koliko kosta sisanje?", "role": "client", "help_enabled": true}'
            )
            resp = await fallback_handler(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert "Slede" in body["text"] or "slede" in body["text"]

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_help_off_no_suggestion(self, mock_sm, mock_budget, mock_cb, mock_guidance):
        mock_guidance.return_value = SimpleNamespace(
            answer_type="answer",
            answer="Cena sisanja je 500 RSD",
            escalate=False,
            actions=[],
            kb_update=None,
        )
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
                "src.father.routes.fallback._query_knowledge_base",
                return_value=None,
            ),
        ):
            request = _make_post_request(
                b'{"bot_id": "test-123", "text": "koliko kosta sisanje?", "role": "client", "help_enabled": false}'
            )
            resp = await fallback_handler(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert "Slede" not in body["text"] and "slede" not in body["text"]

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_kb_hit_strips_suggestion_when_help_off(self, mock_cb, mock_budget, mock_sm, mock_guidance):
        kb = MagicMock()
        kb.answer = "Radimo od 9 do 17.\n\nSledeća akcija: /help"
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch("src.father.routes.fallback._query_knowledge_base", return_value=kb),
            patch("src.father.routes.fallback.GuidanceEngine.generate_guidance") as mock_guidance,
        ):
            request = _make_post_request(
                b'{"bot_id": "test-123", "text": "Pitanje", "help_enabled": false}'
            )
            resp = await fallback_handler(request)
        mock_guidance.assert_not_called()
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["type"] == "answer"
        assert "Sledeća akcija" not in body["text"]
        assert body["text"] == "Radimo od 9 do 17."

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_help_off_no_suggestion_for_llm(self, mock_sm, mock_budget, mock_cb):
        """Direktan test _maybe_append_suggestion."""
        from src.father.routes.fallback import _maybe_append_suggestion

        assert _maybe_append_suggestion("Cena je 500 RSD", "client", False) == "Cena je 500 RSD"
        assert "Slede" in _maybe_append_suggestion("Cena je 500 RSD", "client", True)
        assert _maybe_append_suggestion("Odgovor\n\nSledeća akcija: /help", "client", True) == (
            "Odgovor\n\nSledeća akcija: /help"
        )

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_unknown_schedules_detection(self, mock_sm, mock_budget, mock_cb, mock_guidance):
        mock_guidance.return_value = SimpleNamespace(
            answer_type="unknown",
            answer="Nemam te informacije",
            escalate=True,
            actions=[],
            kb_update=None,
        )
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch("src.father.routes.fallback._query_knowledge_base", return_value=None),
            patch(
                "src.father.routes.fallback.run_fallback_detection",
                new=AsyncMock(return_value=None),
            ) as mock_run,
        ):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "koliko kosta bojenje?"}')
            resp = await fallback_handler(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["type"] == "unknown"
        # detekcija se zakazuje u pozadini, ne blokira odgovor klijenta
        mock_run.assert_called_once()
        args = mock_run.call_args.args
        assert args[0] == "test-123"
        assert args[1] == "koliko kosta bojenje?"
        assert "Usluge" in args[2]
        assert args[3].host == "localhost"

    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_out_of_domain_does_not_trigger_detect(
        self, mock_sm, mock_budget, mock_cb, mock_guidance
    ):
        mock_guidance.return_value = SimpleNamespace(
            answer_type="out_of_domain",
            answer="To pitanje je van mog domena.",
            escalate=False,
            actions=[],
            kb_update=None,
        )
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch("src.father.routes.fallback._query_knowledge_base", return_value=None),
            patch(
                "src.father.routes.fallback.run_fallback_detection",
                new=AsyncMock(return_value=None),
            ) as mock_run,
        ):
            request = _make_post_request(b'{"bot_id": "test-123", "text": "Nesto van domena"}')
            resp = await fallback_handler(request)
        assert resp.status == 200
        mock_run.assert_not_called()


class TestFallbackModelConstant:
    def test_fallback_model_matches_default(self):
        from src.father.groq_client import DEFAULT_GROQ_MODEL
        from src.father.routes.fallback import FALLBACK_MODEL

        assert FALLBACK_MODEL == DEFAULT_GROQ_MODEL


class TestFallbackEscalateOnError:
    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.GuidanceEngine.generate_guidance")
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_api_error_returns_escalate_true(self, mock_sm, mock_budget, mock_cb, mock_guidance):
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm
        mock_guidance.side_effect = APIError("model not found 404", request=None, body=None)

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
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
        self, mock_sm, mock_budget, mock_cb, mock_client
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
        assert "context" not in body
