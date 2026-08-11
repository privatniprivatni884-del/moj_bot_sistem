from __future__ import annotations

from datetime import date, datetime, time, timedelta
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import InlineKeyboardMarkup
from telegram.ext import CallbackQueryHandler

from src.handlers.cancel import (
    cancel_callback_handler,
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
    cfg.bot.timezone = "Europe/Belgrade"
    return cfg


def _make_apt(
    status: str = "confirmed",
    days_ahead: int = 2,
    hour: int = 10,
    apt_id: int = 1,
    recurring_rule_id: int | None = None,
) -> MagicMock:
    apt = MagicMock(spec=Appointment)
    apt.id = apt_id
    apt.status = status
    apt.appointment_date = date.today() + timedelta(days=days_ahead)
    apt.start_time = time(hour, 0)
    apt.recurring_rule_id = recurring_rule_id
    apt.client_telegram_id = 123
    apt.client_name = "Test Klijent"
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


# ── ❌ Otkaži termin (Telegram ID) ──


class TestShowMyAppointments:
    async def test_no_db(self, mock_update, mock_context):
        await show_my_appointments(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.handlers.cancel.load_config")
    async def test_no_appointments(self, mock_load, mock_update, mock_context, mock_cfg):
        from src.bot.child.ui_labels import close_markup

        sm, _ = _mock_sm_with_apts()
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await show_my_appointments(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Nemate zakazanih termina.", reply_markup=close_markup()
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

    @patch("src.handlers.cancel.load_config")
    async def test_shows_recurring_indicator(self, mock_load, mock_update, mock_context, mock_cfg):
        apt = _make_apt(recurring_rule_id=5)
        sm, _ = _mock_sm_with_apts(apt)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await show_my_appointments(mock_update, mock_context)
        _, kwargs = mock_update.message.reply_text.call_args
        buttons = kwargs["reply_markup"].inline_keyboard
        assert any("\U0001f504" in b.text for row in buttons for b in row)

    @patch("src.handlers.cancel.load_config")
    async def test_cancel_button_has_close_emoji(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        apt = _make_apt()
        sm, _ = _mock_sm_with_apts(apt)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await show_my_appointments(mock_update, mock_context)
        _, kwargs = mock_update.message.reply_text.call_args
        buttons = kwargs["reply_markup"].inline_keyboard
        labels = [b.text for row in buttons for b in row]
        assert any(t.startswith("❌") for t in labels)

    async def test_cancel_list_has_close_button(self, mock_update, mock_context):
        apt = _make_apt()
        sm, _ = _mock_sm_with_apts(apt)
        mock_context.bot_data["_sessionmaker"] = sm
        await show_my_appointments(mock_update, mock_context)
        _, kwargs = mock_update.message.reply_text.call_args
        assert "sub:close" in str(kwargs["reply_markup"])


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
    async def test_confirm_cancels_appointment(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        apt = _make_apt()
        sm, session = _mock_sm(apt)
        mock_update_cb.callback_query.data = "myapt:confirm:1"
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await handle_my_apt_callback(mock_update_cb, mock_context)
        assert apt.status == "cancelled"
        session.commit.assert_awaited_once()

    @patch("src.handlers.cancel.load_config")
    async def test_recurring_asks_scope(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        apt = _make_apt(recurring_rule_id=5)
        sm, session = _mock_sm(apt)
        mock_update_cb.callback_query.data = "myapt:confirm:1"
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await handle_my_apt_callback(mock_update_cb, mock_context)
        assert apt.status == "confirmed"
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "ponavlja" in args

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

    @patch("src.handlers.cancel.load_config")
    async def test_recurring_scope_single(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        apt = _make_apt(recurring_rule_id=5)
        sm, session = _mock_sm(apt)
        mock_update_cb.callback_query.data = "myapt:recurring_scope:1:single"
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await handle_my_apt_callback(mock_update_cb, mock_context)
        assert apt.status == "cancelled"
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Samo ovaj termin" in args

    @patch("src.handlers.cancel.load_config")
    async def test_cmd_cancel_recurring_shows_note(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["abc123"]
        apt = _make_apt(recurring_rule_id=5)
        sm, session = _mock_sm(apt)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await cmd_cancel(mock_update, mock_context)
        assert apt.status == "cancelled"
        args = mock_update.message.reply_text.call_args[0][0]
        assert "serije" in args

    def test_handler_type(self):
        assert isinstance(cancel_callback_handler, CallbackQueryHandler)


# ── appointment_cancelled event ──


class TestCancelEvent:
    def _assert_event(self, mock_event, bot_id="test_bot", recurring_rule_id=None):
        mock_event.assert_awaited_once()
        args = mock_event.await_args[0]
        assert args[0] == bot_id
        assert args[1] == "appointment_cancelled"
        payload = args[2]
        if recurring_rule_id is not None:
            assert payload["recurring_rule_id"] == recurring_rule_id
        else:
            assert "recurring_rule_id" not in payload
        return payload

    def _assert_client_identity(self, payload):
        assert payload["client_telegram_id"] == 123
        assert payload["client_name"] == "Test Klijent"

    @patch("src.handlers.cancel.load_config")
    @patch("src.handlers.cancel.send_event_to_father")
    async def test_cmd_cancel_emits_event(
        self, mock_event, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["abc123"]
        apt = _make_apt()
        sm, _ = _mock_sm(apt)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await cmd_cancel(mock_update, mock_context)
        payload = self._assert_event(mock_event)
        assert payload["appointment_id"] == apt.id
        assert payload["date"] == apt.appointment_date.isoformat()
        assert payload["time"] == apt.start_time.strftime("%H:%M")
        self._assert_client_identity(payload)

    @patch("src.handlers.cancel.load_config")
    @patch("src.handlers.cancel.send_event_to_father")
    async def test_confirm_emits_event(
        self, mock_event, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        apt = _make_apt()
        sm, _ = _mock_sm(apt)
        mock_update_cb.callback_query.data = "myapt:confirm:1"
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await handle_my_apt_callback(mock_update_cb, mock_context)
        payload = self._assert_event(mock_event)
        assert payload["appointment_id"] == apt.id
        assert payload["date"] == apt.appointment_date.isoformat()
        assert payload["time"] == apt.start_time.strftime("%H:%M")
        self._assert_client_identity(payload)

    @patch("src.handlers.cancel.load_config")
    @patch("src.handlers.cancel.send_event_to_father")
    async def test_recurring_scope_single_emits_event(
        self, mock_event, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        apt = _make_apt(recurring_rule_id=5)
        sm, _ = _mock_sm(apt)
        mock_update_cb.callback_query.data = "myapt:recurring_scope:1:single"
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await handle_my_apt_callback(mock_update_cb, mock_context)
        payload = self._assert_event(mock_event)
        assert payload["appointment_id"] == apt.id
        assert payload["date"] == apt.appointment_date.isoformat()
        assert payload["time"] == apt.start_time.strftime("%H:%M")
        self._assert_client_identity(payload)

    @patch("src.handlers.cancel.load_config")
    @patch("src.handlers.cancel.send_event_to_father")
    async def test_recurring_scope_all_emits_event_with_rule_id(
        self, mock_event, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        apt = _make_apt(recurring_rule_id=5)
        sm, _ = _mock_sm(apt)
        mock_update_cb.callback_query.data = "myapt:recurring_scope:1:all"
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await handle_my_apt_callback(mock_update_cb, mock_context)
        payload = self._assert_event(mock_event, recurring_rule_id=apt.recurring_rule_id)
        assert payload["appointment_id"] == apt.id
        assert payload["date"] == apt.appointment_date.isoformat()
        assert payload["time"] == apt.start_time.strftime("%H:%M")
        self._assert_client_identity(payload)


# ── Employee notification on cancellation ──


class TestEmployeeCancelNotify:
    @patch("src.handlers.cancel.load_config")
    async def test_cmd_cancel_notifies_employee(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        with patch("src.handlers.cancel._notify_employee_cancelled", new=AsyncMock()) as mock:
            apt = _make_apt()
            apt.employee_id = 3
            sm, _ = _mock_sm(apt)
            mock_context.args = ["abc123"]
            mock_context.bot_data["_sessionmaker"] = sm
            mock_load.return_value = mock_cfg
            await cmd_cancel(mock_update, mock_context)
            mock.assert_awaited_once_with(mock_context, sm, apt)

    async def test_notify_sends_message_to_employee(self, mock_context):
        from src.handlers.cancel import _notify_employee_cancelled

        emp = MagicMock()
        emp.telegram_id = 999
        emp.is_active = True
        r = MagicMock()
        r.scalar_one_or_none.return_value = emp
        session = AsyncMock()
        session.execute.return_value = r
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.return_value = cm
        apt = _make_apt()
        apt.employee_id = 3
        apt.client_name = "Marko"
        mock_context.bot.send_message = AsyncMock()
        await _notify_employee_cancelled(mock_context, sm, apt)
        mock_context.bot.send_message.assert_awaited_once()
        _, kwargs = mock_context.bot.send_message.call_args
        assert kwargs["chat_id"] == 999
        assert "Marko" in kwargs["text"]
        assert "Otkazan termin" in kwargs["text"]

    async def test_notify_skips_without_employee(self, mock_context):
        from src.handlers.cancel import _notify_employee_cancelled

        apt = _make_apt()
        apt.employee_id = None
        mock_context.bot.send_message = AsyncMock()
        await _notify_employee_cancelled(mock_context, MagicMock(), apt)
        mock_context.bot.send_message.assert_not_awaited()

    async def test_notify_skips_without_telegram_id(self, mock_context):
        from src.handlers.cancel import _notify_employee_cancelled

        emp = MagicMock()
        emp.telegram_id = None
        r = MagicMock()
        r.scalar_one_or_none.return_value = emp
        session = AsyncMock()
        session.execute.return_value = r
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.return_value = cm
        apt = _make_apt()
        apt.employee_id = 3
        mock_context.bot.send_message = AsyncMock()
        await _notify_employee_cancelled(mock_context, sm, apt)
        mock_context.bot.send_message.assert_not_awaited()
