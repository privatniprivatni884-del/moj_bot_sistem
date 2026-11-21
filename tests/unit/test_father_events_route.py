from __future__ import annotations

import json
import sys
from unittest.mock import MagicMock, patch

from aiohttp.streams import StreamReader
from aiohttp.test_utils import make_mocked_request
from sqlalchemy.exc import IntegrityError


def _import_handle_event_push():
    """Import handle_event_push after patches are applied."""
    # Remove cached module to force re-import with patched get_sessionmaker
    for mod in list(sys.modules.keys()):
        if mod.startswith('src.father.routes.events'):
            del sys.modules[mod]
    from src.father.routes.events import handle_event_push
    return handle_event_push


def _mock_db_cfg():
    cfg = MagicMock()
    cfg.host = "localhost"
    cfg.port = 5432
    cfg.user = "test_user"
    cfg.password = "test_pass"
    cfg.database = "test_db"
    cfg.url = "postgresql+asyncpg://test_user:test_pass@localhost:5432/test_db"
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


class MockAsyncSession:
    """A fully mocked async session that doesn't connect to a real database."""

    def __init__(self, existing=None):
        self._existing = existing
        self._added = []
        self._committed = False
        self._rolled_back = False
        self._flushed = False
        self._execute_calls = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        pass

    async def execute(self, query):
        self._execute_calls += 1
        result = MagicMock()
        query_str = str(query)
        if "bot_events" in query_str and "event_key" in query_str:
            # This is the duplicate check query
            return_value = self._existing
        elif "bot_registry" in query_str:
            # This is the update query
            return_value = None
        else:
            return_value = None
        # Make scalar_one_or_none a callable that returns the value
        result.scalar_one_or_none = MagicMock(return_value=return_value)
        return result

    async def scalar_one_or_none(self):
        return None

    def add(self, obj):
        self._added.append(obj)

    async def commit(self):
        self._committed = True
        if self._existing:
            raise IntegrityError("INSERT INTO bot_events", {}, Exception("dup"))

    async def rollback(self):
        self._rolled_back = True

    async def flush(self):
        self._flushed = True

    async def close(self):
        pass


def _mock_session(existing=None):
    """Create a fully mocked async session that doesn't connect to a real database."""
    return MockAsyncSession(existing)


class TestEventPush:
    async def test_pushes_event_and_updates_last_event_at(self):
        session = _mock_session(existing=None)
        request = _make_post_request(
            b'{"bot_id": "frizer-e276ed25", "event_type": "appointment_booked", "payload": {"a": 1}}'
        )

        # Mock the entire sessionmaker to return our mock session directly
        # Also mock BotEvent to prevent ORM flush behavior
        # Patch src.database.get_sessionmaker since that's where handle_event_push imports from
        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch("src.database.get_sessionmaker", return_value=lambda: session),
            patch("src.father.routes.events.BotEvent", MagicMock()),
            patch("src.father.routes.events.BotRegistry", MagicMock()),
        ):
            handle_event_push = _import_handle_event_push()
            resp = await handle_event_push(request)

        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["status"] == "ok"
        assert len(session._added) == 1
        assert session._committed is True
        assert session._execute_calls >= 1

    async def test_duplicate_event_key_skipped(self):
        session = _mock_session(existing=MagicMock())
        request = _make_post_request(
            b'{"bot_id": "frizer-e276ed25", "event_type": "appointment_booked", "event_key": "k1"}'
        )

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch("src.database.get_sessionmaker", return_value=lambda: session),
            patch("src.father.routes.events.BotEvent", MagicMock()),
            patch("src.father.routes.events.BotRegistry", MagicMock()),
        ):
            handle_event_push = _import_handle_event_push()
            resp = await handle_event_push(request)

        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["duplicate"] is True
        assert len(session._added) == 0

    async def test_integrity_error_on_commit_returns_duplicate(self):
        session = _mock_session(existing=None)
        # Simulate integrity error on commit
        async def commit_with_error():
            raise IntegrityError("INSERT INTO bot_events", {}, Exception("dup"))
        session.commit = commit_with_error

        request = _make_post_request(
            b'{"bot_id": "frizer-e276ed25", "event_type": "appointment_booked", "event_key": "k1"}'
        )

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch("src.database.get_sessionmaker", return_value=lambda: session),
            patch("src.father.routes.events.BotEvent", MagicMock()),
            patch("src.father.routes.events.BotRegistry", MagicMock()),
        ):
            handle_event_push = _import_handle_event_push()
            resp = await handle_event_push(request)

        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["duplicate"] is True
        assert len(session._added) == 1

    async def test_missing_fields_returns_400(self):
        session = _mock_session(existing=None)
        request = _make_post_request(b'{"bot_id": "frizer-e276ed25"}')

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch("src.database.get_sessionmaker", return_value=lambda: session),
            patch("src.father.routes.events.BotEvent", MagicMock()),
            patch("src.father.routes.events.BotRegistry", MagicMock()),
        ):
            handle_event_push = _import_handle_event_push()
            resp = await handle_event_push(request)

        assert resp.status == 400
        body = json.loads(resp.body)
        assert "error" in body

    async def test_invalid_bot_id_returns_400(self):
        session = _mock_session(existing=None)
        request = _make_post_request(
            b'{"bot_id": "Bad ID; DROP", "event_type": "appointment_booked"}'
        )

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch("src.database.get_sessionmaker", return_value=lambda: session),
            patch("src.father.routes.events.BotEvent", MagicMock()),
            patch("src.father.routes.events.BotRegistry", MagicMock()),
        ):
            handle_event_push = _import_handle_event_push()
            resp = await handle_event_push(request)

        assert resp.status == 400
        body = json.loads(resp.body)
        assert "error" in body

    async def test_invalid_json_returns_400(self):
        session = _mock_session(existing=None)
        request = _make_post_request(b"not json")

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch("src.database.get_sessionmaker", return_value=lambda: session),
            patch("src.father.routes.events.BotEvent", MagicMock()),
            patch("src.father.routes.events.BotRegistry", MagicMock()),
        ):
            handle_event_push = _import_handle_event_push()
            resp = await handle_event_push(request)

        assert resp.status == 400

    async def test_unauthorized_without_key(self):
        session = _mock_session(existing=None)
        request = _make_post_request(b"{}", authorized=False)

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch("src.database.get_sessionmaker", return_value=lambda: session),
            patch("src.father.routes.events.BotEvent", MagicMock()),
            patch("src.father.routes.events.BotRegistry", MagicMock()),
        ):
            handle_event_push = _import_handle_event_push()
            resp = await handle_event_push(request)

        assert resp.status == 401
