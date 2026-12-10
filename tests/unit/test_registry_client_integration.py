"""Integration tests for registry_client service.

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles

from src.models.base import Base


# Register JSONB -> JSON compilation for SQLite
@compiles(JSONB, "sqlite")
def _compile_jsonb_sqlite(type_, compiler_, **kw):
    return compiler_.visit_JSON(type_)


# STRIP ALL SCHEMAS AT MODULE LOAD TIME - before any model imports
for table in Base.metadata.tables.values():
    if table.schema:
        table.schema = None

# Import models AFTER schema stripping
from src.models.child import (  # noqa: E402
    Owner,
    PendingEvent,
)

# Also strip from model __table__ objects (belt and suspenders)
for model in [Owner, PendingEvent]:
    if hasattr(model, '__table__'):
        model.__table__.schema = None


@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig

    class MockBotConfig:
        token_encrypted = "enc123"
        owner_id = 12345
        template = "frizer"

    class MockConfig:
        bot = MockBotConfig()
        database = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

    return MockConfig()


@pytest.fixture(autouse=True)
def _strip_schemas_for_sqlite():
    """Strip schema from all child tables for SQLite compatibility."""
    from src.models.base import Base
    for key in list(Base.metadata.tables.keys()):
        if key.startswith('child.'):
            Base.metadata.tables[key].schema = None
    for model in [Owner, PendingEvent]:
        if hasattr(model, '__table__'):
            model.__table__.schema = None


@pytest.fixture(autouse=True)
def _bind_sessionmaker(sm, monkeypatch):
    """Bind sessionmaker to test database for modules that use get_sessionmaker."""
    monkeypatch.setattr("src.database.get_sessionmaker", lambda _cfg: sm)


# Helper functions
async def _create_owner(sm, owner_id: int = 12345):
    """Create test owner."""
    async with sm() as session:
        owner = Owner(
            id=owner_id,
            telegram_id=owner_id,
            name=f"Owner {owner_id}",
            phone="+38160000000",
            email="test@test.com",
            business_name=f"Biznis {owner_id}",
            timezone="Europe/Belgrade",
            language="sr",
            is_active=True,
            accepts_online_payment=False,
            is_worker=False,
            onboarding_complete=True,
        )
        session.add(owner)
        await session.commit()
        return owner


# ============================================================
# SLICE 1: _make_event_key
# ============================================================

@pytest.mark.asyncio
async def test_make_event_key_deterministic(sm, db_cfg):
    """_make_event_key returns same key for same inputs."""
    from src.services.registry_client import _make_event_key

    key1 = _make_event_key("bot-1", "appointment_booked", {"a": 1})
    key2 = _make_event_key("bot-1", "appointment_booked", {"a": 1})
    key3 = _make_event_key("bot-1", "appointment_booked", {"a": 2})

    assert key1 == key2
    assert key1 != key3
    assert len(key1) == 32


# ============================================================
# SLICE 2: register_with_father
# ============================================================

@pytest.mark.asyncio
async def test_register_with_father_skips_no_master_key(sm, db_cfg):
    """register_with_father returns False when BOT_MASTER_KEY not set."""
    from unittest.mock import MagicMock

    from src.services.registry_client import register_with_father

    with pytest.MonkeyPatch().context() as mp:
        mp.delenv("BOT_MASTER_KEY", raising=False)
        bot_cfg = MagicMock()
        bot_cfg.token_encrypted = "enc"
        bot_cfg.owner_id = 5718409587
        bot_cfg.template = "frizer"

        result = await register_with_father("test-bot", bot_cfg, MagicMock())
        assert result is False


@pytest.mark.asyncio
async def test_register_with_father_handles_connection_error(sm, db_cfg):
    """register_with_father handles connection errors gracefully."""
    from unittest.mock import MagicMock, patch

    from src.services.registry_client import register_with_father

    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("BOT_MASTER_KEY", "test-key")
        bot_cfg = MagicMock()
        bot_cfg.token_encrypted = "enc"
        bot_cfg.owner_id = 5718409587
        bot_cfg.template = "frizer"

        with patch("src.services.registry_client.aiohttp.ClientSession", side_effect=Exception("connection refused")):
            result = await register_with_father("test-bot", bot_cfg, MagicMock())
            assert result is False


# ============================================================
# SLICE 3: send_report_to_father
# ============================================================

@pytest.mark.asyncio
async def test_send_report_to_father_skips_no_master_key(sm, db_cfg):
    """send_report_to_father returns False when BOT_MASTER_KEY not set."""
    from src.services.registry_client import send_report_to_father

    with pytest.MonkeyPatch().context() as mp:
        mp.delenv("BOT_MASTER_KEY", raising=False)
        result = await send_report_to_father("bot", 5, 2, 100.0, 0)
        assert result is False


@pytest.mark.asyncio
async def test_send_report_to_father_handles_connection_error(sm, db_cfg):
    """send_report_to_father handles connection errors gracefully."""
    from unittest.mock import patch

    from src.services.registry_client import send_report_to_father

    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("BOT_MASTER_KEY", "test-key")
        with patch("src.services.registry_client.aiohttp.ClientSession", side_effect=Exception("connection refused")):
            result = await send_report_to_father("test-bot", 0, 0, 0.0, 0)
            assert result is False


# ============================================================
# SLICE 4: send_event_to_father
# ============================================================

@pytest.mark.asyncio
async def test_send_event_to_father_skips_no_master_key(sm, db_cfg):
    """send_event_to_father returns False when BOT_MASTER_KEY not set."""
    from src.services.registry_client import send_event_to_father

    with pytest.MonkeyPatch().context() as mp:
        mp.delenv("BOT_MASTER_KEY", raising=False)
        result = await send_event_to_father("test-bot", "appointment_booked", {"a": 1})
        assert result is False


@pytest.mark.asyncio
async def test_send_event_to_father_handles_connection_error(sm, db_cfg):
    """send_event_to_father handles connection errors gracefully."""
    from unittest.mock import patch

    from src.services.registry_client import send_event_to_father

    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("BOT_MASTER_KEY", "test-key")
        with patch("src.services.registry_client.aiohttp.ClientSession", side_effect=Exception("connection refused")):
            result = await send_event_to_father("test-bot", "x", {})
            assert result is False


# ============================================================
# SLICE 5: send_analytics_to_father
# ============================================================

@pytest.mark.asyncio
async def test_send_analytics_to_father_skips_no_master_key(sm, db_cfg):
    """send_analytics_to_father returns False when BOT_MASTER_KEY not set."""
    from src.services.registry_client import send_analytics_to_father

    with pytest.MonkeyPatch().context() as mp:
        mp.delenv("BOT_MASTER_KEY", raising=False)
        result = await send_analytics_to_father(
            "bot", "daily", "2026-07-21", "2026-07-21", 8, 320.0, 5
        )
        assert result is False


@pytest.mark.asyncio
async def test_send_analytics_to_father_handles_connection_error(sm, db_cfg):
    """send_analytics_to_father handles connection errors gracefully."""
    from unittest.mock import patch

    from src.services.registry_client import send_analytics_to_father

    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("BOT_MASTER_KEY", "test-key")
        with patch("src.services.registry_client.aiohttp.ClientSession", side_effect=Exception("connection refused")):
            result = await send_analytics_to_father(
                "bot", "monthly", "2026-07-01", "2026-07-31", 50, 2000.0, 25
            )
            assert result is False


# ============================================================
# SLICE 6: Event Queue - _flush_pending
# ============================================================

@pytest.mark.asyncio
async def test_flush_pending_marks_sent(sm, db_cfg):
    """_flush_pending marks events as sent after successful post."""
    from unittest.mock import AsyncMock, patch

    from src.services.registry_client import _flush_pending

    await _create_owner(sm, 12345)

    async with sm() as session:
        ev = PendingEvent(
            bot_id="bot-1",
            event_type="appointment_booked",
            payload_json='{"service": "Sisanje"}',
            event_key="key123",
            attempts=0,
            sent=False,
            created_at=datetime.now(timezone.utc),
            next_attempt_at=datetime.now(timezone.utc) - timedelta(seconds=10),
        )
        session.add(ev)
        await session.commit()
        await session.refresh(ev)
    ev_id = ev.id

    with patch("src.services.registry_client._post_event", new_callable=AsyncMock, return_value=True):
        await _flush_pending(sm)

    # Verify in database
    async with sm() as session:
        result = await session.execute(select(PendingEvent).where(PendingEvent.id == ev_id))
        updated_ev = result.scalar_one()
        assert updated_ev.sent is True
        assert updated_ev.attempts == 1


@pytest.mark.asyncio
async def test_flush_pending_retries_failed(sm, db_cfg):
    """_flush_pending increments attempts and sets next_attempt_at on failure."""
    from unittest.mock import AsyncMock, patch

    from src.services.registry_client import _flush_pending

    await _create_owner(sm, 12345)

    async with sm() as session:
        ev = PendingEvent(
            bot_id="bot-1",
            event_type="x",
            payload_json="{}",
            event_key="k",
            attempts=0,
            sent=False,
            created_at=datetime.now(timezone.utc),
            next_attempt_at=datetime.now(timezone.utc) - timedelta(seconds=10),
        )
        session.add(ev)
        await session.commit()
        await session.refresh(ev)
    ev_id = ev.id

    with patch("src.services.registry_client._post_event", new_callable=AsyncMock, return_value=False):
        await _flush_pending(sm)

    # Verify in database
    async with sm() as session:
        result = await session.execute(select(PendingEvent).where(PendingEvent.id == ev_id))
        updated_ev = result.scalar_one()
        assert updated_ev.sent is False
        assert updated_ev.attempts == 1
        assert updated_ev.next_attempt_at is not None


# ============================================================
# SLICE 7: event_flush_loop
# ============================================================

@pytest.mark.asyncio
async def test_event_flush_loop_iterates(sm, db_cfg):
    """event_flush_loop calls _flush_pending on each iteration."""
    import asyncio
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.services.registry_client import event_flush_loop

    app = MagicMock()
    app.bot_data.get.return_value = MagicMock()
    sleep_count = 0

    async def controlled_sleep(delay):
        nonlocal sleep_count
        sleep_count += 1
        if sleep_count >= 2:
            raise asyncio.CancelledError()

    with patch("src.services.registry_client.asyncio.sleep", controlled_sleep), \
         patch("src.services.registry_client._flush_pending", new_callable=AsyncMock) as flush_mock:
        task = asyncio.create_task(event_flush_loop(app))
        await asyncio.wait([task])

    flush_mock.assert_awaited_once()


# ============================================================
# SLICE 8: send_event_to_father enqueues and flushes
# ============================================================

@pytest.mark.asyncio
async def test_send_event_enqueues_and_flushes(sm, db_cfg):
    """send_event_to_father enqueues event and flushes."""
    from unittest.mock import AsyncMock, patch

    from src.services.registry_client import send_event_to_father

    await _create_owner(sm, 12345)

    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("BOT_MASTER_KEY", "test-key")
        with patch("src.services.registry_client._pending_sm", sm), \
             patch("src.services.registry_client._post_event", new_callable=AsyncMock, return_value=True) as post_mock:
            result = await send_event_to_father(
                "bot-1", "appointment_booked", {"service": "Sisanje"}
            )

        assert result is True
        # Verify event was enqueued in database
        async with sm() as session:
            result = await session.execute(select(PendingEvent).where(PendingEvent.bot_id == "bot-1"))
            ev = result.scalar_one()
            assert ev.event_type == "appointment_booked"
            assert ev.payload_json == '{"service": "Sisanje"}'
        assert post_mock.await_count == 1  # Flushed immediately


@pytest.mark.asyncio
async def test_send_event_dedupes_sent_key(sm, db_cfg):
    """send_event_to_father deduplicates already sent events."""
    from unittest.mock import AsyncMock, patch

    from src.services.registry_client import send_event_to_father

    await _create_owner(sm, 12345)

    # First, create an event with a known event_key
    async with sm() as session:
        ev = PendingEvent(
            bot_id="bot-1",
            event_type="appointment_booked",
            payload_json='{"service": "Sisanje"}',
            event_key="known_key_123",
            attempts=0,
            sent=False,
            created_at=datetime.now(timezone.utc),
        )
        session.add(ev)
        await session.commit()

    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("BOT_MASTER_KEY", "test-key")
        with patch("src.services.registry_client._pending_sm", sm), \
             patch("src.services.registry_client._post_event", new_callable=AsyncMock, return_value=True):
            result = await send_event_to_father(
                "bot-1", "appointment_booked", {"service": "Sisanje"}
            )

        assert result is True
        # Verify no duplicate was created
        async with sm() as session:
            result = await session.execute(select(PendingEvent).where(PendingEvent.event_key == "known_key_123"))
            events = list(result.scalars().all())
            assert len(events) == 1


# ============================================================
# SLICE 9: send_event_falls_back_to_direct_on_enqueue_error
# ============================================================

@pytest.mark.asyncio
async def test_send_event_falls_back_to_direct_on_enqueue_error(sm, db_cfg):
    """send_event_to_father falls back to direct post on DB error."""
    from unittest.mock import AsyncMock, patch

    from src.services.registry_client import send_event_to_father

    await _create_owner(sm, 12345)

    class BrokenSm:
        def __call__(self):
            raise RuntimeError("db down")

    with pytest.MonkeyPatch().context() as mp:
        mp.setenv("BOT_MASTER_KEY", "test-key")
        with patch("src.services.registry_client._pending_sm", BrokenSm()), \
             patch("src.services.registry_client._post_event", new_callable=AsyncMock, return_value=True) as post_mock:
            result = await send_event_to_father("bot-1", "x", {})

        assert result is True
        post_mock.assert_awaited_once()
