from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CommandHandler

from src.decorators.owner_check import require_owner
from src.handlers.blacklist import (
    block_handler,
    cmd_block,
    cmd_list_blocked,
    cmd_unblock,
    list_blocked_handler,
    unblock_handler,
)
from src.models.child import Blacklist


@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 8855637769
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.args = []
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    return cfg


@pytest.fixture(autouse=True)
def _owner_gate_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    with patch("src.decorators.owner_check.load_config", return_value=cfg):
        yield


def _make_blacklist_entry(tg_id: int = 456, reason: str = "") -> MagicMock:
    e = MagicMock(spec=Blacklist)
    e.client_telegram_id = tg_id
    e.reason = reason
    e.is_active = True
    return e


def _mock_sm_with_owner(first_result=None, owner_result=None, entries=None):
    session = AsyncMock()
    owner_mock = MagicMock()
    owner_mock.scalar_one_or_none.return_value = owner_result
    first_mock = MagicMock()
    first_mock.scalar_one_or_none.return_value = first_result
    if entries is not None:
        list_mock = MagicMock()
        list_mock.scalars.return_value.all.return_value = entries
        session.execute.side_effect = [owner_mock, list_mock]
    elif owner_result is not None:
        session.execute.side_effect = [first_mock, owner_mock]
    else:
        session.execute.side_effect = [first_mock]
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    sm = MagicMock()
    sm.return_value = cm
    return sm, session


class TestCmdBlock:
    @patch("src.handlers.blacklist.load_config")
    async def test_not_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await require_owner(cmd_block)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.blacklist.load_config")
    async def test_no_args(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        await cmd_block(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "/blokiraj" in args

    @patch("src.handlers.blacklist.load_config")
    async def test_already_blocked(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["456"]
        mock_load.return_value = mock_cfg
        sm, _ = _mock_sm_with_owner(
            first_result=_make_blacklist_entry(456), owner_result=_make_blacklist_entry()
        )
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_block(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Korisnik je već blokiran.")

    @patch("src.handlers.blacklist.load_config")
    async def test_successful_block(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["456", "spam"]
        mock_load.return_value = mock_cfg
        sm, session = _mock_sm_with_owner(first_result=None, owner_result=_make_blacklist_entry())
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_block(mock_update, mock_context)
        session.add.assert_called_once()
        session.commit.assert_awaited_once()

    @patch("src.handlers.blacklist.load_config")
    async def test_block_invalid_id(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["not_a_number"]
        mock_load.return_value = mock_cfg
        await cmd_block(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Neispravan ID. Koristite: /blokiraj <telegram_id> [razlog]"
        )

    @patch("src.handlers.blacklist.load_config")
    async def test_block_no_database(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["456"]
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_block(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.handlers.blacklist.load_config")
    async def test_block_owner_not_found(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["456"]
        mock_load.return_value = mock_cfg
        session = AsyncMock()
        session.__aenter__.return_value = session
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result_mock)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_block(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    def test_handler_type(self):
        assert isinstance(block_handler, CommandHandler)
        assert block_handler.commands == {"blokiraj"}


class TestCmdUnblock:
    @patch("src.handlers.blacklist.load_config")
    async def test_not_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await require_owner(cmd_unblock)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.blacklist.load_config")
    async def test_not_blocked(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["456"]
        mock_load.return_value = mock_cfg
        sm, _ = _mock_sm_with_owner(first_result=None, owner_result=None)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_unblock(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Korisnik nije blokiran.")

    @patch("src.handlers.blacklist.load_config")
    async def test_successful_unblock(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["456"]
        mock_load.return_value = mock_cfg
        entry = _make_blacklist_entry(456)
        sm, session = _mock_sm_with_owner(first_result=entry, owner_result=_make_blacklist_entry())
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_unblock(mock_update, mock_context)
        assert entry.is_active is False
        session.commit.assert_awaited_once()

    @patch("src.handlers.blacklist.load_config")
    async def test_unblock_no_args(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        await cmd_unblock(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Koristite: /odblokiraj <telegram_id>"
        )

    @patch("src.handlers.blacklist.load_config")
    async def test_unblock_invalid_id(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["abc"]
        mock_load.return_value = mock_cfg
        await cmd_unblock(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Neispravan ID.")

    @patch("src.handlers.blacklist.load_config")
    async def test_unblock_no_database(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["456"]
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_unblock(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    def test_handler_type(self):
        assert isinstance(unblock_handler, CommandHandler)
        assert unblock_handler.commands == {"odblokiraj"}


class TestCmdListBlocked:
    @patch("src.handlers.blacklist.load_config")
    async def test_not_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await require_owner(cmd_list_blocked)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.blacklist.load_config")
    async def test_empty_list(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        sm, _ = _mock_sm_with_owner(
            first_result=None, owner_result=_make_blacklist_entry(), entries=[]
        )
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_list_blocked(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Nema blokiranih korisnika.")

    @patch("src.handlers.blacklist.load_config")
    async def test_shows_list(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        sm, _ = _mock_sm_with_owner(
            first_result=None,
            owner_result=_make_blacklist_entry(),
            entries=[_make_blacklist_entry(456, "spam")],
        )
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_list_blocked(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Blokirani" in args

    @patch("src.handlers.blacklist.load_config")
    async def test_list_blocked_no_database(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_list_blocked(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.handlers.blacklist.load_config")
    async def test_list_blocked_owner_not_found(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        sm, _ = _mock_sm_with_owner(first_result=None, owner_result=None)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_list_blocked(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    def test_handler_type(self):
        assert isinstance(list_blocked_handler, CommandHandler)
        assert list_blocked_handler.commands == {"lista_blokiranih"}
