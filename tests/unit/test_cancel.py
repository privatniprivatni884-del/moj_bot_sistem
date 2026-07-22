from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import InlineKeyboardMarkup
from telegram.ext import CallbackQueryHandler, CommandHandler

from src.handlers.cancel import (
    cancel_callback_handler,
    cancel_handler,
    cmd_cancel,
    handle_my_apt_callback,
    show_my_appointments,
)
from src.models.child import Appointment

if TYPE_CHECKING:
    pass


@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    update.callback_query = None
    return update


@pytest.fixture
def mock_update_cb() -> MagicMock:
    update = MagicMock()
    update.callback_query = AsyncMock()
    update.callback_query.data = "myapt:confirm:1"
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    update.effective_chat = MagicMock()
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
    cfg.bot.cancel_deadline_min = 120
    cfg.bot.owner_id = 8855637769
    return cfg


def _make_apt(status: str = "confirmed", days_ahead: int = 2, hour: int = 10, apt_id: int = 1) -> MagicMock:
    apt = MagicMock(spec=Appointment)
    apt.id = apt_id
    apt.status = status
    apt.appointment_date = date.today() + timedelta(days=days_ahead)
    apt.start_time = time(hour, 0)
    return apt


def _mock_sm(apt_mock: MagicMock | None = None) -> tuple[MagicMock, AsyncMock]:
    session = AsyncMock()
    session.execute.return_value = MagicMock()
    session.execute.return_value.scalar_one_or_none.return_value = apt_mock
    session.execute.return_value.scalars = MagicMock()
    session.execute.return_value.scalars.return_value.all.return_value = []
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    sm = MagicMock()
    sm.return_value = cm
    return sm, session


def _mock_sm_with_apts(*apts) -> tuple[MagicMock, AsyncMock]:
    session = AsyncMock()
    result_mock = MagicMock()
    result_mock.scalars.return_value.all.return_value = list(apts)
    session.execute.return_value = result_mock
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    sm = MagicMock()
    sm.return_value = cm
    return sm, session


# ── /otkazi ──


class TestCmdCancel:
    async def test_no_args_shows_help(self, mock_update, mock_context):
        await cmd_cancel(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "/otkazi" in args

    async def test_no_db_shows_error(self, mock_update, mock_context):
        mock_context.args = ["abc123"]
        await cmd_cancel(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.handlers.cancel.load_config")
    async def test_invalid_code(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["invalid"]
        sm, _ = _mock_sm(None)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await cmd_cancel(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "nije ispravna" in args

    @patch("src.handlers.cancel.load_config")
    async def test_already_cancelled(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["abc123"]
        sm, _ = _mock_sm(_make_apt(status="cancelled"))
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await cmd_cancel(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "već otkazan" in args

    @patch("src.handlers.cancel.load_config")
    async def test_deadline_passed(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["abc123"]
        apt = _make_apt(days_ahead=0, hour=(datetime.now() + timedelta(hours=1)).hour)
        sm, _ = _mock_sm(apt)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_cfg.bot.cancel_deadline_min = 9999
        mock_load.return_value = mock_cfg
        await cmd_cancel(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "nije moguće" in args

    @patch("src.handlers.cancel.load_config")
    async def test_successful_cancel(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["abc123"]
        apt = _make_apt()
        sm, session = _mock_sm(apt)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await cmd_cancel(mock_update, mock_context)
        assert apt.status == "cancelled"
        session.commit.assert_awaited_once()
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "otkazan" in args

    def test_handler_type(self):
        assert isinstance(cancel_handler, CommandHandler)
        assert cancel_handler.commands == {"otkazi"}


# ── ❌ Otkaži termin (Telegram ID) ──


class TestShowMyAppointments:
    async def test_no_db(self, mock_update, mock_context):
        await show_my_appointments(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.handlers.cancel.load_config")
    async def test_no_appointments(self, mock_load, mock_update, mock_context, mock_cfg):
        sm, _ = _mock_sm_with_apts()
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await show_my_appointments(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Nemate zakazanih termina."
        )

    @patch("src.handlers.cancel.load_config")
    async def test_shows_appointments(self, mock_load, mock_update, mock_context, mock_cfg):
        apt = _make_apt()
        sm, _ = _mock_sm_with_apts(apt)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await show_my_appointments(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        _, kwargs = mock_update.message.reply_text.call_args
        assert isinstance(kwargs["reply_markup"], InlineKeyboardMarkup)


class TestHandleMyAptCallback:
    @patch("src.handlers.cancel.load_config")
    async def test_cancel(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "myapt:cancel"
        mock_load.return_value = mock_cfg
        await handle_my_apt_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once_with(
            "Otkazivanje otkazano."
        )

    @patch("src.handlers.cancel.load_config")
    async def test_confirm_cancels_appointment(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        apt = _make_apt()
        sm, session = _mock_sm(apt)
        mock_update_cb.callback_query.data = "myapt:confirm:1"
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await handle_my_apt_callback(mock_update_cb, mock_context)
        assert apt.status == "cancelled"
        session.commit.assert_awaited_once()

    @patch("src.handlers.cancel.load_config")
    async def test_deadline_passed(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        apt = _make_apt(days_ahead=0, hour=(datetime.now() + timedelta(hours=1)).hour)
        mock_update_cb.callback_query.data = "myapt:confirm:1"
        sm, _ = _mock_sm(apt)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_cfg.bot.cancel_deadline_min = 9999
        mock_load.return_value = mock_cfg
        await handle_my_apt_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "nije moguće" in args

    def test_handler_type(self):
        assert isinstance(cancel_callback_handler, CallbackQueryHandler)
