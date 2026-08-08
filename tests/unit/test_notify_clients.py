from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CommandHandler

from src.decorators.owner_check import require_owner
from src.handlers.notify_clients import cmd_notify_clients, notify_clients_handler
from src.models.child import UnmetDemand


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


def _make_demand(
    did: int = 1, tg_id: int = 12345, service: str = "masaža", notified: bool = False
) -> MagicMock:
    d = MagicMock(spec=UnmetDemand)
    d.id = did
    d.client_telegram_id = tg_id
    d.detected_service = service
    d.is_notified = notified
    d.owner_id = 1
    return d


def _mock_session_with_owner(scalar_result=None):
    session = AsyncMock()
    session.__aenter__.return_value = session

    owner_mock = MagicMock()
    owner_mock.scalar_one_or_none.return_value = MagicMock()

    results = [owner_mock]
    if scalar_result is not None:
        m = MagicMock()
        m.scalars.return_value.all.return_value = scalar_result
        results.append(m)

    session.execute = AsyncMock(side_effect=results)
    session.commit = AsyncMock()
    return session


class TestCmdNotifyClients:
    @patch("src.handlers.notify_clients.load_config")
    async def test_not_owner_rejected(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.effective_user.id = 999
        await require_owner(cmd_notify_clients)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args

    @patch("src.handlers.notify_clients.load_config")
    async def test_no_args(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = []
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        await cmd_notify_clients(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Koristi" in args

    @patch("src.handlers.notify_clients.load_config")
    async def test_notifies_clients(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["masaža"]
        demand1 = _make_demand(1, 111, "masaža")
        demand2 = _make_demand(2, 222, "masaža")
        session = _mock_session_with_owner(scalar_result=[demand1, demand2])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot.send_message = AsyncMock()
        await cmd_notify_clients(mock_update, mock_context)
        assert mock_context.bot.send_message.call_count == 2
        assert demand1.is_notified is True
        assert demand2.is_notified is True
        session.commit.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Obavešteno 2" in args

    @patch("src.handlers.notify_clients.load_config")
    async def test_no_interested_clients(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["masaža"]
        session = _mock_session_with_owner(scalar_result=[])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_notify_clients(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Nema klijenata" in args

    def test_handler_type(self):
        assert isinstance(notify_clients_handler, CommandHandler)
