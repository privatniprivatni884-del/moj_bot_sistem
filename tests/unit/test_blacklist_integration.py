"""Integration tests for blacklist handlers.

Uses real SQLite database with created tables - no mocks.
Uses the `sm` fixture from conftest.py which handles schema stripping for SQLite.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta
import uuid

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
from src.models.child import (
    Owner,
    Blacklist,
)

# Also strip from model __table__ objects (belt and suspenders)
for model in [Owner, Blacklist]:
    if hasattr(model, '__table__'):
        model.__table__.schema = None


@pytest.fixture
def db_cfg():
    from src.config import DatabaseConfig

    class MockBotConfig:
        services = []
        schedule = []
        locations = {}
        base_currency = "RSD"
        display_currency = "RSD"
        currency_rate = 1.0
        booking_type = "fixed"
        location = ""
        buffer_minutes = 0
        booking_horizon_days = 14
        cancel_deadline_min = 120
        owner_id = 12345
        owner_telegram_id = 12345
        template = "frizer"
        timezone = "Europe/Belgrade"
        language = "sr"
        base_currency = "RSD"
        display_currency = "RSD"
        currency_rate = 1.0
        booking_type = "fixed"
        location = ""
        buffer_minutes = 0
        booking_horizon_days = 14
        cancel_deadline_min = 120
        owner_id = 12345
        owner_telegram_id = 12345
        template = "frizer"
        timezone = "Europe/Belgrade"
        language = "sr"
        cancel_deadline_min = 120

    class MockConfig:
        bot = MockBotConfig()
        database = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")

    return MockConfig()


@pytest.fixture(autouse=True)
def _env_flag(monkeypatch):
    monkeypatch.setenv("ENABLE_BOOKING", "true")


@pytest.fixture(autouse=True)
def _strip_schemas_for_sqlite():
    """Strip schema from all child tables for SQLite compatibility."""
    from src.models.base import Base
    for key in list(Base.metadata.tables.keys()):
        if key.startswith('child.'):
            Base.metadata.tables[key].schema = None
    for model in [Owner, Blacklist]:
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
# SLICE 1: cmd_block
# ============================================================

@pytest.mark.asyncio
async def test_cmd_block_rejects_non_owner(sm, db_cfg):
    """cmd_block rejects non-owner users."""
    from src.handlers.blacklist import cmd_block
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 999

    mock_context = MagicMock()
    mock_context.args = ["456"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg):
        await require_owner(cmd_block)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        assert "Samo vlasnik" in mock_update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_cmd_block_no_args(sm, db_cfg):
    """cmd_block requires at least one argument."""
    from src.handlers.blacklist import cmd_block
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_block)(mock_update, mock_context)
        reply = mock_update.message.reply_text.call_args[0][0]
        assert "/blokiraj" in reply


@pytest.mark.asyncio
async def test_cmd_block_already_blocked(sm, db_cfg):
    """cmd_block rejects already blocked user."""
    from src.handlers.blacklist import cmd_block
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)
    # Pre-create blocked entry
    async with sm() as session:
        entry = Blacklist(
            owner_id=1,
            client_telegram_id=456,
            client_name="456",
            reason="spam",
            is_active=True,
        )
        session.add(entry)
        await session.commit()

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["456"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_block)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Korisnik je već blokiran.")


@pytest.mark.asyncio
async def test_cmd_block_successful(sm, db_cfg):
    """cmd_block successfully blocks a user."""
    from src.handlers.blacklist import cmd_block
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["456", "spam"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_block)(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    args = mock_update.message.reply_text.call_args[0][0]
    assert "je blokiran" in args
    assert "spam" in args

    # Verify in database
    async with sm() as session:
        result = await session.execute(select(Blacklist).where(Blacklist.client_telegram_id == 456))
        entry = result.scalar_one_or_none()
        assert entry is not None
        assert entry.client_telegram_id == 456
        assert entry.reason == "spam"
        assert entry.is_active is True


@pytest.mark.asyncio
async def test_cmd_block_invalid_id(sm, db_cfg):
    """cmd_block rejects invalid ID."""
    from src.handlers.blacklist import cmd_block
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["not_a_number"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_block)(mock_update, mock_context)
        msg = mock_update.message.reply_text.call_args[0][0]
        assert "Neispravan ID." in msg


@pytest.mark.asyncio
async def test_cmd_block_no_database(sm, db_cfg):
    """cmd_block shows error when database unavailable."""
    from src.handlers.blacklist import cmd_block
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["456"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": None}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_block)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")


# ============================================================
# SLICE 2: cmd_unblock
# ============================================================

@pytest.mark.asyncio
async def test_cmd_unblock_rejects_non_owner(sm, db_cfg):
    """cmd_unblock rejects non-owner users."""
    from src.handlers.blacklist import cmd_unblock
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 999

    mock_context = MagicMock()
    mock_context.args = ["456"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg):
        await require_owner(cmd_unblock)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        assert "Samo vlasnik" in mock_update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_cmd_unblock_not_blocked(sm, db_cfg):
    """cmd_unblock shows error when user not blocked."""
    from src.handlers.blacklist import cmd_unblock
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["456"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_unblock)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Korisnik nije blokiran.")


@pytest.mark.asyncio
async def test_cmd_unblock_successful(sm, db_cfg):
    """cmd_unblock successfully unblocks a user."""
    from src.handlers.blacklist import cmd_unblock
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)
    # Pre-create blocked entry
    async with sm() as session:
        entry = Blacklist(
            owner_id=1,
            client_telegram_id=456,
            client_name="456",
            reason="spam",
            is_active=True,
        )
        session.add(entry)
        await session.commit()

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["456"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await cmd_unblock(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once_with("Korisnik 456 je odblokiran.")

    # Verify in database (soft delete)
    async with sm() as session:
        result = await session.execute(select(Blacklist).where(Blacklist.client_telegram_id == 456))
        entry = result.scalar_one()
        assert entry.is_active is False


@pytest.mark.asyncio
async def test_cmd_unblock_no_args(sm, db_cfg):
    """cmd_unblock shows usage when no args."""
    from src.handlers.blacklist import cmd_unblock
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_unblock)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Koristite: /odblokiraj <telegram_id>")


@pytest.mark.asyncio
async def test_cmd_unblock_invalid_id(sm, db_cfg):
    """cmd_unblock rejects invalid ID."""
    from src.handlers.blacklist import cmd_unblock
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["abc"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_unblock)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Neispravan ID.")


@pytest.mark.asyncio
async def test_cmd_unblock_no_database(sm, db_cfg):
    """cmd_unblock shows error when database unavailable."""
    from src.handlers.blacklist import cmd_unblock
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = ["456"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": None}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_unblock)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")


# ============================================================
# SLICE 3: cmd_list_blocked
# ============================================================

@pytest.mark.asyncio
async def test_cmd_list_blocked_rejects_non_owner(sm, db_cfg):
    """cmd_list_blocked rejects non-owner users."""
    from src.handlers.blacklist import cmd_list_blocked
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 999

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg):
        await require_owner(cmd_list_blocked)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        assert "Samo vlasnik" in mock_update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_cmd_list_blocked_empty(sm, db_cfg):
    """cmd_list_blocked shows empty message when no blocked users."""
    from src.handlers.blacklist import cmd_list_blocked
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_list_blocked)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Nema blokiranih korisnika.")


@pytest.mark.asyncio
async def test_cmd_list_blocked_shows_list(sm, db_cfg):
    """cmd_list_blocked shows list of blocked users."""
    from src.handlers.blacklist import cmd_list_blocked
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    owner = await _create_owner(sm, 12345)
    # Pre-create blocked entries
    async with sm() as session:
        entry1 = Blacklist(
            owner_id=owner.id,
            client_telegram_id=456,
            client_name="456",
            reason="spam",
            is_active=True,
        )
        entry2 = Blacklist(
            owner_id=owner.id,
            client_telegram_id=789,
            client_name="789",
            reason="",
            is_active=True,
        )
        session.add_all([entry1, entry2])
        await session.commit()

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_list_blocked)(mock_update, mock_context)

    mock_update.message.reply_text.assert_awaited_once()
    args = mock_update.message.reply_text.call_args[0][0]
    assert "Blokirani korisnici" in args
    assert "456" in args
    assert "789" in args


@pytest.mark.asyncio
async def test_cmd_list_blocked_no_database(sm, db_cfg):
    """cmd_list_blocked shows error when database unavailable."""
    from src.handlers.blacklist import cmd_list_blocked
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345

    mock_context = MagicMock()
    mock_context.args = []
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": None}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_list_blocked)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")


# ============================================================
# SLICE 4: Model validation
# ============================================================

@pytest.mark.asyncio
async def test_blacklist_model_columns(sm, db_cfg):
    """Blacklist model has correct columns."""
    from src.models.child import Blacklist

    async with sm() as session:
        entry = Blacklist(
            owner_id=1,
            client_telegram_id=456,
            client_name="456",
            reason="spam",
            is_active=True,
        )
        session.add(entry)
        await session.commit()
        await session.refresh(entry)

        assert entry.id is not None
        assert entry.owner_id == 1
        assert entry.client_telegram_id == 456
        assert entry.client_name == "456"
        assert entry.reason == "spam"
        assert entry.is_active is True
        assert entry.created_at is not None
        assert entry.updated_at is not None


# ============================================================
# SLICE 5: Soft delete behavior
# ============================================================

@pytest.mark.asyncio
async def test_blacklist_soft_delete(sm, db_cfg):
    """Blacklist entries are soft deleted (is_active = False)."""
    from src.handlers.blacklist import cmd_block, cmd_unblock
    from src.decorators.owner_check import require_owner
    from unittest.mock import AsyncMock, MagicMock, patch

    await _create_owner(sm, 12345)

    # Block user
    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345
    mock_context = MagicMock()
    mock_context.args = ["456", "spam"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await require_owner(cmd_block)(mock_update, mock_context)

    # Unblock user
    mock_update = MagicMock()
    mock_update.message = AsyncMock()
    mock_update.effective_user = MagicMock()
    mock_update.effective_user.id = 12345
    mock_context = MagicMock()
    mock_context.args = ["456"]
    mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": sm}
    mock_context.user_data = {}

    with patch("src.decorators.owner_check.load_config", return_value=db_cfg), \
         patch("src.handlers.blacklist.load_config", return_value=db_cfg):
        await cmd_unblock(mock_update, mock_context)

    # Verify entry still exists but is inactive
    async with sm() as session:
        result = await session.execute(select(Blacklist).where(Blacklist.client_telegram_id == 456))
        entry = result.scalar_one()
        assert entry.is_active is False
        # Reason is preserved on unblock (only is_active set to False)
        assert entry.reason == "spam"