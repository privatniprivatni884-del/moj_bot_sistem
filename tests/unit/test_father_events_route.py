from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.streams import StreamReader
from aiohttp.test_utils import make_mocked_request
from sqlalchemy.exc import IntegrityError

from src.father.routes.events import handle_event_push


def _mock_db_cfg():
    cfg = MagicMock()
    cfg.host = "localhost"
    cfg.port = 5432
    cfg.user = "test_user"
    cfg.password = "test_pass"
    cfg.database = "test_db"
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
    return make_mocked_request(
        method="POST",
        path="/api/event",
        headers=headers,
        app={"db_cfg": _mock_db_cfg()},
        payload=reader,
    )


def _mock_session(existing: object = None):
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.scalar_one_or_none.return_value = existing
    session.execute.return_value = result
    session.add = MagicMock()
    session.commit = AsyncMock()
    sm = MagicMock(return_value=session)
    return session, sm


class TestEventPush:
    async def test_pushes_event_and_updates_last_event_at(self):
        session, sm = _mock_session(existing=None)
        request = _make_post_request(
            b'{"bot_id": "frizer-e276ed25", "event_type": "appointment_booked", "payload": {"a": 1}}'
        )

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch("src.father.routes.events.get_sessionmaker", return_value=sm),
        ):
            resp = await handle_event_push(request)

        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["status"] == "ok"
        session.add.assert_called_once()
        session.commit.assert_awaited_once()
        assert session.execute.await_count >= 1

    async def test_duplicate_event_key_skipped(self):
        session, sm = _mock_session(existing=MagicMock())
        request = _make_post_request(
            b'{"bot_id": "frizer-e276ed25", "event_type": "appointment_booked", "event_key": "k1"}'
        )

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch("src.father.routes.events.get_sessionmaker", return_value=sm),
        ):
            resp = await handle_event_push(request)

        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["duplicate"] is True
        session.add.assert_not_called()

    async def test_integrity_error_on_commit_returns_duplicate(self):
        session, sm = _mock_session(existing=None)
        session.commit = AsyncMock(
            side_effect=IntegrityError("INSERT INTO bot_events", {}, Exception("dup"))
        )
        request = _make_post_request(
            b'{"bot_id": "frizer-e276ed25", "event_type": "appointment_booked", "event_key": "k1"}'
        )

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch("src.father.routes.events.get_sessionmaker", return_value=sm),
        ):
            resp = await handle_event_push(request)

        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["duplicate"] is True
        session.add.assert_called_once()
        session.rollback.assert_awaited_once()
        assert session.commit.await_count == 1

    async def test_missing_fields_returns_400(self):
        request = _make_post_request(b'{"bot_id": "frizer-e276ed25"}')
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            resp = await handle_event_push(request)
        assert resp.status == 400

    async def test_invalid_bot_id_returns_400(self):
        request = _make_post_request(
            b'{"bot_id": "Bad ID; DROP", "event_type": "appointment_booked"}'
        )
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            resp = await handle_event_push(request)
        assert resp.status == 400

    async def test_invalid_json_returns_400(self):
        request = _make_post_request(b"not json")
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            resp = await handle_event_push(request)
        assert resp.status == 400

    async def test_unauthorized_without_key(self):
        request = _make_post_request(b"{}", authorized=False)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
            resp = await handle_event_push(request)
        assert resp.status == 401
