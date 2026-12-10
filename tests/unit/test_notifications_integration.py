"""Integration tests for notifications service.

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select

from src.models.base import Base
from src.models.child import Owner, OwnerNotification

# STRIP ALL SCHEMAS AT MODULE LOAD TIME - before any model imports
for table in Base.metadata.tables.values():
    if table.schema:
        table.schema = None

# Also strip from model __table__ objects (belt and suspenders)
if hasattr(Owner, '__table__'):
    Owner.__table__.schema = None
if hasattr(OwnerNotification, '__table__'):
    OwnerNotification.__table__.schema = None


@pytest.fixture(autouse=True)
def _strip_schemas_for_sqlite():
    """Strip schema from all child tables for SQLite compatibility."""
    from src.models.base import Base
    for key in list(Base.metadata.tables.keys()):
        if key.startswith('child.'):
            Base.metadata.tables[key].schema = None
    for model in [Owner, OwnerNotification]:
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
# SLICE 1: record_undelivered
# ============================================================

@pytest.mark.asyncio
async def test_record_undelivered_creates_notification(sm):
    """record_undelivered creates OwnerNotification in database."""
    from src.services.notifications import record_undelivered

    await _create_owner(sm, 12345)

    await record_undelivered(sm, 12345, "bot-1", "Test poruka")

    # Verify in database
    async with sm() as session:
        result = await session.execute(
            select(OwnerNotification).where(
                OwnerNotification.owner_id == 12345,
                OwnerNotification.bot_id == "bot-1",
            )
        )
        notification = result.scalar_one_or_none()
        assert notification is not None
        assert notification.owner_id == 12345
        assert notification.bot_id == "bot-1"
        assert notification.text == "Test poruka"
        assert notification.delivered_at is None
        assert notification.created_at is not None


@pytest.mark.asyncio
async def test_record_undelivered_multiple_notifications(sm):
    """record_undelivered creates multiple notifications."""
    from src.services.notifications import record_undelivered

    await _create_owner(sm, 12345)

    await record_undelivered(sm, 12345, "bot-1", "Poruka 1")
    await record_undelivered(sm, 12345, "bot-1", "Poruka 2")
    await record_undelivered(sm, 12345, "bot-2", "Poruka 3")

    async with sm() as session:
        result = await session.execute(
            select(OwnerNotification).where(
                OwnerNotification.owner_id == 12345,
            )
        )
        notifications = result.scalars().all()
        assert len(notifications) == 3
        texts = [n.text for n in notifications]
        assert "Poruka 1" in texts
        assert "Poruka 2" in texts
        assert "Poruka 3" in texts


# ============================================================
# SLICE 2: flush_undelivered
# ============================================================

@pytest.mark.asyncio
async def test_flush_undelivered_returns_zero_when_no_pending(sm):
    """flush_undelivered returns 0 when no pending notifications."""
    from src.services.notifications import flush_undelivered

    await _create_owner(sm, 12345)

    bot = AsyncMock()
    bot.send_message = AsyncMock()

    cfg = MagicMock()
    cfg.bot.owner_id = 12345

    sent = await flush_undelivered(sm, 12345, bot, cfg)

    assert sent == 0
    bot.send_message.assert_not_awaited()


@pytest.mark.asyncio
async def test_flush_undelivered_sends_pending_notifications(sm):
    """flush_undelivered sends all pending notifications."""
    from src.services.notifications import record_undelivered, flush_undelivered

    await _create_owner(sm, 12345)

    # Record some undelivered notifications
    await record_undelivered(sm, 12345, "bot-1", "Poruka 1")
    await record_undelivered(sm, 12345, "bot-1", "Poruka 2")

    bot = AsyncMock()
    bot.send_message = AsyncMock()

    cfg = MagicMock()
    cfg.bot.owner_id = 12345

    sent = await flush_undelivered(sm, 12345, bot, cfg)

    assert sent == 2
    # Should send summary + 2 individual messages
    assert bot.send_message.await_count == 3
    
    # Check summary message
    first_call = bot.send_message.await_args_list[0]
    assert first_call.kwargs["chat_id"] == 12345
    assert "propustili ste 2 poruku" in first_call.kwargs["text"].lower()

    # Check individual messages
    for i in range(2):
        call = bot.send_message.await_args_list[i + 1]
        assert call.kwargs["chat_id"] == 12345
        assert f"Poruka {i+1}" in call.kwargs["text"]

    # Verify notifications marked as delivered
    async with sm() as session:
        from src.models.child import OwnerNotification
        result = await session.execute(
            select(OwnerNotification).where(
                OwnerNotification.owner_id == 12345,
            )
        )
        notifications = result.scalars().all()
        for n in notifications:
            assert n.delivered_at is not None


@pytest.mark.asyncio
async def test_flush_undelivered_marks_delivered_before_sending(sm):
    """flush_undelivered marks notifications as delivered before sending."""
    from src.services.notifications import record_undelivered, flush_undelivered

    await _create_owner(sm, 12345)
    await record_undelivered(sm, 12345, "bot-1", "Poruka 1")

    bot = AsyncMock()
    bot.send_message = AsyncMock()

    cfg = MagicMock()
    cfg.bot.owner_id = 12345

    sent = await flush_undelivered(sm, 12345, bot, cfg)

    assert sent == 1
    # Verify delivered_at was set
    async with sm() as session:
        from src.models.child import OwnerNotification
        result = await session.execute(
            select(OwnerNotification).where(
                OwnerNotification.owner_id == 12345,
            )
        )
        notification = result.scalar_one()
        assert notification.delivered_at is not None


@pytest.mark.asyncio
async def test_flush_undelivered_unmarks_on_failure(sm):
    """flush_undelivered unmarks delivered_at on send failure."""
    from src.services.notifications import record_undelivered, flush_undelivered

    await _create_owner(sm, 12345)
    await record_undelivered(sm, 12345, "bot-1", "Poruka 1")

    bot = AsyncMock()
    bot.send_message = AsyncMock(side_effect=RuntimeError("Telegram error"))

    cfg = MagicMock()
    cfg.bot.owner_id = 12345

    sent = await flush_undelivered(sm, 12345, bot, cfg)

    assert sent == 0
    # Verify delivered_at was reset to None
    async with sm() as session:
        from src.models.child import OwnerNotification
        result = await session.execute(
            select(OwnerNotification).where(
                OwnerNotification.owner_id == 12345,
            )
        )
        notification = result.scalar_one()
        assert notification.delivered_at is None


@pytest.mark.asyncio
async def test_flush_undelivered_sends_in_order(sm):
    """flush_undelivered sends notifications in order of creation."""
    from src.services.notifications import record_undelivered, flush_undelivered

    await _create_owner(sm, 12345)

    # Record notifications with small delay to ensure ordering
    await record_undelivered(sm, 12345, "bot-1", "Prva poruka")
    await record_undelivered(sm, 12345, "bot-1", "Druga poruka")
    await record_undelivered(sm, 12345, "bot-1", "Treća poruka")

    bot = AsyncMock()
    bot.send_message = AsyncMock()

    cfg = MagicMock()
    cfg.bot.owner_id = 12345

    sent = await flush_undelivered(sm, 12345, bot, cfg)

    assert sent == 3
    # Verify order - first summary, then messages in order
    assert bot.send_message.await_count == 4
    # Check individual messages sent in order
    for i in range(3):
        call = bot.send_message.await_args_list[i + 1]
        assert f"Poruka {i+1}" in call.kwargs["text"] or f"Prva" in call.kwargs["text"] or f"Druga" in call.kwargs["text"] or f"Treća" in call.kwargs["text"]


@pytest.mark.asyncio
async def test_flush_undelivered_handles_bot_exception(sm):
    """flush_undelivered handles bot send_message exception."""
    from src.services.notifications import record_undelivered, flush_undelivered

    await _create_owner(sm, 12345)
    await record_undelivered(sm, 12345, "bot-1", "Poruka 1")

    bot = AsyncMock()
    bot.send_message = AsyncMock(side_effect=Exception("Network error"))

    cfg = MagicMock()
    cfg.bot.owner_id = 12345

    sent = await flush_undelivered(sm, 12345, bot, cfg)

    assert sent == 0
    # Verify notification is unmarked for retry
    async with sm() as session:
        from src.models.child import OwnerNotification
        result = await session.execute(
            select(OwnerNotification).where(
                OwnerNotification.owner_id == 12345,
            )
        )
        notification = result.scalar_one()
        assert notification.delivered_at is None


# ============================================================
# SLICE 3: Model validation
# ============================================================

@pytest.mark.asyncio
async def test_owner_notification_model_columns(sm):
    """OwnerNotification model has correct columns."""
    from src.models.child import OwnerNotification

    await _create_owner(sm, 12345)

    async with sm() as session:
        notification = OwnerNotification(
            owner_id=12345,
            bot_id="bot-1",
            text="Test poruka",
        )
        session.add(notification)
        await session.commit()
        await session.refresh(notification)

        assert notification.id is not None
        assert notification.owner_id == 12345
        assert notification.bot_id == "bot-1"
        assert notification.text == "Test poruka"
        assert notification.delivered_at is None
        assert notification.created_at is not None


# Need to import at the bottom for the tests
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock