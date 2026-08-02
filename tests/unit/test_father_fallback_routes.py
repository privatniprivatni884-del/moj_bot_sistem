from __future__ import annotations

import json
from datetime import time
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.streams import StreamReader
from aiohttp.test_utils import make_mocked_request

from src.father.routes.fallback import (
    _build_business_context,
    _circuit_breaker,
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
    return cfg


def _make_post_request(body: bytes):
    protocol = MagicMock()
    protocol.transport = MagicMock()
    reader = StreamReader(protocol, 2**16)
    reader.feed_data(body)
    reader.feed_eof()
    return make_mocked_request(
        method="POST",
        path="/api/fallback",
        headers={"Content-Type": "application/json"},
        app={"db_cfg": _mock_db_cfg()},
        payload=reader,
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
    @patch(
        "src.father.routes.fallback.chat_completion",
        return_value='{"type": "answer", "text": "Danas je 30. jul 2026."}',
    )
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_returns_answer(self, mock_sm, mock_chat, mock_cb):
        mock_session = AsyncMock()
        mock_execute = MagicMock()
        mock_execute.scalar_one_or_none.return_value = None
        mock_execute.scalars.return_value.all.return_value = []
        mock_session.execute.return_value = mock_execute
        mock_session.commit = AsyncMock()
        sm = MagicMock()  # sessionmaker
        ctx = MagicMock()  # context manager from sm()
        ctx.__aenter__.return_value = mock_session
        sm.return_value = ctx
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        request = _make_post_request(b'{"bot_id": "test-123", "text": "Koji je dan?"}')

        resp = await fallback_handler(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["type"] == "answer"

    @patch("src.father.routes.fallback._is_circuit_open", return_value=True)
    async def test_circuit_breaker_returns_early(self, mock_cb):
        from src.father.routes.fallback import fallback_handler

        request = _make_post_request(b'{"bot_id": "test-123", "text": "Pitanje"}')

        resp = await fallback_handler(request)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["type"] == "unknown"

    async def test_missing_fields(self):
        from src.father.routes.fallback import fallback_handler

        request = _make_post_request(b'{"bot_id": "test-123"}')

        resp = await fallback_handler(request)
        assert resp.status == 400
