from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from src.father.auth import require_auth
from src.services.registry_client import (
    _flush_pending,
    _make_event_key,
    event_flush_loop,
    register_with_father,
    send_analytics_to_father,
    send_event_to_father,
    send_report_to_father,
)


@pytest.fixture(autouse=True)
def _reset_event_queue():
    yield
    import src.services.registry_client as rc

    rc._pending_sm = None


class TestAuthDecorator:
    async def test_requires_api_key(self, aiohttp_client):
        app = web.Application()

        async def test_handler(request):
            return web.json_response({"ok": True})

        wrapped = require_auth(test_handler)
        app.router.add_get("/test", wrapped)
        client = await aiohttp_client(app)

        resp = await client.get("/test")
        assert resp.status == 401

        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            resp = await client.get("/test", headers={"X-API-Key": "valid-key"})
            assert resp.status == 200


class TestRegisterWithFather:
    async def test_skips_if_no_master_key(self):
        with patch.dict("os.environ", clear=True):
            result = await register_with_father(
                "test-bot",
                MagicMock(token_encrypted="enc", owner_id=123, template="tpl"),
                MagicMock(),
            )
        assert result is False

    async def test_registers_successfully(self):
        bot_cfg = MagicMock()
        bot_cfg.token_encrypted = "enc123"
        bot_cfg.owner_id = 5718409587
        bot_cfg.template = "frizer"
        db_cfg = MagicMock()

        resp_cm = AsyncMock()
        resp_cm.__aenter__.return_value = resp_cm
        resp_cm.status = 200
        resp_cm.json = AsyncMock(return_value={"status": "registered"})

        session = MagicMock()
        session.post.return_value = resp_cm

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession") as mock_cls,
        ):
            mock_cls.return_value.__aenter__.return_value = session
            result = await register_with_father("test-bot", bot_cfg, db_cfg)

        assert result is True
        session.post.assert_called_once()

    async def test_handles_failure_gracefully(self):
        bot_cfg = MagicMock()
        bot_cfg.token_encrypted = "enc"
        db_cfg = MagicMock()

        resp_cm = AsyncMock()
        resp_cm.__aenter__.return_value = resp_cm
        resp_cm.status = 500
        resp_cm.text = AsyncMock(return_value="error")

        session = AsyncMock()
        session.post.return_value = resp_cm
        session_cm = AsyncMock()
        session_cm.__aenter__.return_value = session

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession", return_value=session_cm),
        ):
            result = await register_with_father("test-bot", bot_cfg, db_cfg)

        assert result is False

    async def test_handles_connection_error(self):
        bot_cfg = MagicMock()
        db_cfg = MagicMock()

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.registry_client.aiohttp.ClientSession",
                side_effect=Exception("connection refused"),
            ),
        ):
            result = await register_with_father("test-bot", bot_cfg, db_cfg)

        assert result is False

    async def test_uses_config_father_api_url(self, monkeypatch):
        """register_with_father uses cfg.father.api_url when father_api_url not provided."""
        from src.config import BotConfig as CfgBotConfig
        from src.config import Config, FatherConfig
        from src.config import DatabaseConfig as CfgDatabaseConfig

        mock_cfg = Config(
            bot=CfgBotConfig(token_encrypted="x", owner_id=1, template="test"),
            database=CfgDatabaseConfig(),
            father=FatherConfig(api_url="http://custom-father:8081"),
        )
        monkeypatch.setattr("src.config.load_config", lambda _: mock_cfg)

        bot_cfg = MagicMock()
        bot_cfg.token_encrypted = "enc123"
        bot_cfg.owner_id = 5718409587
        bot_cfg.template = "frizer"
        db_cfg = MagicMock()

        resp_cm = AsyncMock()
        resp_cm.__aenter__.return_value = resp_cm
        resp_cm.status = 200
        resp_cm.json = AsyncMock(return_value={"status": "registered"})

        session = MagicMock()
        session.post.return_value = resp_cm

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession") as mock_cls,
        ):
            mock_cls.return_value.__aenter__.return_value = session
            await register_with_father("test-bot", bot_cfg, db_cfg)

        session.post.assert_called_once()
        called_url = session.post.call_args[0][0]
        assert "custom-father:8081" in called_url


class TestSendReportToFather:
    async def test_skips_if_no_master_key(self):
        with patch.dict("os.environ", clear=True):
            result = await send_report_to_father("bot", 5, 2, 100.0, 0)
        assert result is False

    async def test_sends_report_successfully(self):
        resp_cm = AsyncMock()
        resp_cm.__aenter__.return_value = resp_cm
        resp_cm.status = 200

        session = MagicMock()
        session.post.return_value = resp_cm

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession") as mock_cls,
        ):
            mock_cls.return_value.__aenter__.return_value = session
            result = await send_report_to_father(
                "test-bot",
                total_appointments=10,
                new_clients=3,
                revenue=250.0,
                no_shows=1,
                insights="Dobar dan",
            )

        assert result is True
        session.post.assert_called_once()
        call_kwargs = session.post.call_args[1]
        assert call_kwargs["json"]["bot_id"] == "test-bot"
        assert call_kwargs["json"]["total_appointments"] == 10
        assert call_kwargs["json"]["revenue"] == 250.0

    async def test_handles_failure_gracefully(self):
        resp_cm = AsyncMock()
        resp_cm.__aenter__.return_value = resp_cm
        resp_cm.status = 500

        session = AsyncMock()
        session.post.return_value = resp_cm
        session_cm = AsyncMock()
        session_cm.__aenter__.return_value = session

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession", return_value=session_cm),
        ):
            result = await send_report_to_father("test-bot", 0, 0, 0.0, 0)

        assert result is False

    async def test_handles_connection_error(self):
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.registry_client.aiohttp.ClientSession",
                side_effect=Exception("connection refused"),
            ),
        ):
            result = await send_report_to_father("test-bot", 0, 0, 0.0, 0)

        assert result is False


class TestSendEventToFather:
    async def test_skips_if_no_master_key(self):
        with patch.dict("os.environ", clear=True):
            result = await send_event_to_father("test-bot", "appointment_booked", {"a": 1})
        assert result is False

    async def test_sends_event_successfully(self):
        resp_cm = AsyncMock()
        resp_cm.__aenter__.return_value = resp_cm
        resp_cm.status = 200
        session = MagicMock()
        session.post.return_value = resp_cm

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession") as mock_cls,
        ):
            mock_cls.return_value.__aenter__.return_value = session
            result = await send_event_to_father(
                "test-bot", "appointment_booked", {"service": "Sisanje"}
            )

        assert result is True
        session.post.assert_called_once()
        kwargs = session.post.call_args
        assert kwargs[0][0].endswith("/api/event")
        payload = kwargs[1]["json"]
        assert payload["bot_id"] == "test-bot"
        assert payload["event_type"] == "appointment_booked"
        assert payload["payload"]["service"] == "Sisanje"

    async def test_handles_failure_gracefully(self):
        resp_cm = AsyncMock()
        resp_cm.__aenter__.return_value = resp_cm
        resp_cm.status = 500
        session = AsyncMock()
        session.post.return_value = resp_cm

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession") as mock_cls,
        ):
            mock_cls.return_value.__aenter__.return_value = session
            result = await send_event_to_father("test-bot", "x", {})
        assert result is False

    async def test_handles_connection_error(self):
        session = AsyncMock()
        session.post.side_effect = Exception("connection refused")

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession") as mock_cls,
        ):
            mock_cls.return_value.__aenter__.return_value = session
            result = await send_event_to_father("test-bot", "x", {})
        assert result is False


class TestSendAnalyticsToFather:
    async def test_skips_if_no_master_key(self):
        with patch.dict("os.environ", clear=True):
            result = await send_analytics_to_father(
                "bot", "daily", "2026-07-21", "2026-07-21", 8, 320.0, 5
            )
        assert result is False

    async def test_sends_analytics_successfully(self):
        resp_cm = AsyncMock()
        resp_cm.__aenter__.return_value = resp_cm
        resp_cm.status = 200

        session = MagicMock()
        session.post.return_value = resp_cm

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession") as mock_cls,
        ):
            mock_cls.return_value.__aenter__.return_value = session
            result = await send_analytics_to_father(
                bot_id="test-bot",
                period="daily",
                period_start="2026-07-21T00:00:00+00:00",
                period_end="2026-07-21T23:59:59+00:00",
                total_appointments=8,
                total_revenue=320.0,
                unique_clients=5,
            )

        assert result is True
        session.post.assert_called_once()
        call_kwargs = session.post.call_args[1]
        assert call_kwargs["json"]["bot_id"] == "test-bot"
        assert call_kwargs["json"]["period"] == "daily"

    async def test_handles_failure_gracefully(self):
        resp_cm = AsyncMock()
        resp_cm.__aenter__.return_value = resp_cm
        resp_cm.status = 500

        session = AsyncMock()
        session.post.return_value = resp_cm
        session_cm = AsyncMock()
        session_cm.__aenter__.return_value = session

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client.aiohttp.ClientSession", return_value=session_cm),
        ):
            result = await send_analytics_to_father(
                "bot", "weekly", "2026-07-14", "2026-07-21", 20, 800.0, 12
            )
        assert result is False

    async def test_handles_connection_error(self):
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch(
                "src.services.registry_client.aiohttp.ClientSession",
                side_effect=Exception("connection refused"),
            ),
        ):
            result = await send_analytics_to_father(
                "bot", "monthly", "2026-07-01", "2026-07-31", 50, 2000.0, 25
            )
        assert result is False


def _mock_event_session(pending_events=None):
    session = AsyncMock()
    session.__aenter__.return_value = session
    existing_result = MagicMock()
    existing_result.scalar_one_or_none.return_value = None
    flush_result = MagicMock()
    flush_result.scalars.return_value.all.return_value = pending_events or []
    session.execute.side_effect = [existing_result, flush_result]
    session.add = MagicMock()
    session.commit = AsyncMock()
    sm = MagicMock(return_value=session)
    return session, sm


class TestEventQueue:
    async def test_make_event_key_deterministic(self):
        key1 = _make_event_key("bot-1", "appointment_booked", {"a": 1})
        key2 = _make_event_key("bot-1", "appointment_booked", {"a": 1})
        key3 = _make_event_key("bot-1", "appointment_booked", {"a": 2})
        assert key1 == key2
        assert key1 != key3
        assert len(key1) == 32

    async def test_send_event_enqueues_and_flushes(self):
        from src.models.child import PendingEvent

        session, sm = _mock_event_session(pending_events=[])
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client._pending_sm", sm),
            patch(
                "src.services.registry_client._post_event",
                new_callable=AsyncMock,
                return_value=True,
            ) as post_mock,
        ):
            result = await send_event_to_father(
                "bot-1", "appointment_booked", {"service": "Sisanje"}
            )

        assert result is True
        assert session.add.call_count == 1
        added = session.add.call_args[0][0]
        assert isinstance(added, PendingEvent)
        assert added.event_type == "appointment_booked"
        assert post_mock.await_count == 0

    async def test_send_event_dedupes_sent_key(self):
        session = AsyncMock()
        session.__aenter__.return_value = session
        existing_result = MagicMock()
        existing_result.scalar_one_or_none.return_value = MagicMock()
        session.execute.return_value = existing_result
        session.add = MagicMock()
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client._pending_sm", sm),
        ):
            result = await send_event_to_father(
                "bot-1", "appointment_booked", {"service": "Sisanje"}
            )

        assert result is True
        session.add.assert_not_called()

    async def test_send_event_falls_back_to_direct_on_enqueue_error(self):
        class BrokenSm:
            def __call__(self):
                raise RuntimeError("db down")

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
            patch("src.services.registry_client._pending_sm", BrokenSm()),
            patch(
                "src.services.registry_client._post_event",
                new_callable=AsyncMock,
                return_value=True,
            ) as post_mock,
        ):
            result = await send_event_to_father("bot-1", "x", {})

        assert result is True
        post_mock.assert_awaited_once()

    async def test_flush_pending_marks_sent(self):
        from src.models.child import PendingEvent

        ev = MagicMock(spec=PendingEvent)
        ev.sent = False
        ev.attempts = 0
        ev.bot_id = "bot-1"
        ev.event_type = "appointment_booked"
        ev.payload_json = '{"a": 1}'
        ev.event_key = "key123"
        ev.created_at = MagicMock()

        session = AsyncMock()
        session.__aenter__.return_value = session
        flush_result = MagicMock()
        flush_result.scalars.return_value.all.return_value = [ev]
        session.execute.return_value = flush_result
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)

        with patch(
            "src.services.registry_client._post_event",
            new_callable=AsyncMock,
            return_value=True,
        ):
            await _flush_pending(sm)

        assert ev.sent is True
        assert ev.attempts == 1

    async def test_flush_pending_retries_failed(self):
        from src.models.child import PendingEvent

        ev = MagicMock(spec=PendingEvent)
        ev.sent = False
        ev.attempts = 0
        ev.bot_id = "bot-1"
        ev.event_type = "x"
        ev.payload_json = "{}"
        ev.event_key = "k"
        ev.created_at = MagicMock()

        session = AsyncMock()
        session.__aenter__.return_value = session
        flush_result = MagicMock()
        flush_result.scalars.return_value.all.return_value = [ev]
        session.execute.return_value = flush_result
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)

        with patch(
            "src.services.registry_client._post_event",
            new_callable=AsyncMock,
            return_value=False,
        ):
            await _flush_pending(sm)

        assert ev.sent is False
        assert ev.attempts == 1
        assert ev.next_attempt_at is not None

    async def test_event_flush_loop_iterates(self):
        app = MagicMock()
        app.bot_data.get.return_value = MagicMock()
        sleep_count = 0

        async def controlled_sleep(delay):
            nonlocal sleep_count
            sleep_count += 1
            if sleep_count >= 2:
                raise asyncio.CancelledError()

        with (
            patch("src.services.registry_client.asyncio.sleep", controlled_sleep),
            patch(
                "src.services.registry_client._flush_pending",
                new_callable=AsyncMock,
            ) as flush_mock,
        ):
            task = asyncio.create_task(event_flush_loop(app))
            await asyncio.wait([task])

        flush_mock.assert_awaited_once()
