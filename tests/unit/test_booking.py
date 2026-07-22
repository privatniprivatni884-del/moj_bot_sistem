from __future__ import annotations

from datetime import date, time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler

from src.handlers.booking import (
    _build_confirm_keyboard,
    _build_date_keyboard,
    _generate_ics,
    booking_callback_handler,
    handle_booking_callback,
    show_services_for_booking,
)
from src.models.child import Appointment
from src.services.scheduler import Slot


@pytest.fixture
def mock_update_msg() -> MagicMock:
    update = MagicMock(spec=Update)
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    update.callback_query = None
    return update


@pytest.fixture
def mock_update_cb() -> MagicMock:
    update = MagicMock(spec=Update)
    update.callback_query = AsyncMock()
    update.callback_query.data = "svc:0"
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    update.effective_user.full_name = "Test User"
    update.effective_chat = MagicMock()
    update.effective_chat.id = 123
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    svc = SimpleNamespace(name="Šišanje", duration_minutes=30, price=15.0, buffer_minutes=0)
    cfg.bot.services = [svc]
    cfg.bot.schedule = []
    cfg.bot.owner_id = 8855637769
    cfg.bot.location = "Knez Mihailova 5, Beograd"
    return cfg


class TestShowServices:
    @patch("src.handlers.booking.load_config")
    async def test_shows_inline_buttons(self, mock_load, mock_update_msg, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        await show_services_for_booking(mock_update_msg, mock_context)
        mock_update_msg.message.reply_text.assert_awaited_once()
        _, kwargs = mock_update_msg.message.reply_text.call_args
        assert isinstance(kwargs["reply_markup"], InlineKeyboardMarkup)

    @patch("src.handlers.booking.load_config")
    async def test_empty_services(self, mock_load, mock_update_msg, mock_context, mock_cfg):
        mock_cfg.bot.services = []
        mock_load.return_value = mock_cfg
        await show_services_for_booking(mock_update_msg, mock_context)
        mock_update_msg.message.reply_text.assert_awaited_once_with("Trenutno nema dostupnih usluga.")


class TestHandleBookingCallback:
    @patch("src.handlers.booking.load_config")
    async def test_cancel(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "book_cancel"
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once_with("Zakazivanje otkazano.")

    @patch("src.handlers.booking.load_config")
    async def test_back_to_services(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "book_back_services"
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    async def test_select_service_shows_dates(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "svc:0"
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        assert mock_context.user_data["selected_service"] is not None
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izabrali ste:" in args

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_available_slots")
    async def test_select_date_shows_slots(self, mock_get_slots, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = f"date:{date.today().isoformat()}"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_get_slots.return_value = [Slot(date.today(), time(10, 0), time(10, 30))]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Dostupni termini" in args

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_available_slots")
    async def test_select_date_no_slots(self, mock_get_slots, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = f"date:{date.today().isoformat()}"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_get_slots.return_value = []
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Nema slobodnih termina" in args

    @patch("src.handlers.booking.load_config")
    async def test_select_slot_shows_confirmation(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "slot:10:00:00"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_date"] = date.today()
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        assert "selected_slot" in mock_context.user_data
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Potvrda" in args

    @patch("src.handlers.booking._confirm_booking")
    async def test_confirm(self, mock_confirm, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "book_confirm"
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_confirm.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    async def test_service_selection_shows_employee_picker(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "svc:0"
        mock_load.return_value = mock_cfg
        emp1 = MagicMock()
        emp1.id = 1
        emp1.name = "Marko"
        emp2 = MagicMock()
        emp2.id = 2
        emp2.name = "Milena"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = [emp1, emp2]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite" in args
        kb = mock_update_cb.callback_query.edit_message_text.call_args[1]["reply_markup"]
        buttons = kb.inline_keyboard
        texts = [b[0].text for b in buttons if b]
        assert "Marko" in texts
        assert "Milena" in texts

    @patch("src.handlers.booking.load_config")
    async def test_service_selection_skipped_when_no_employees(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "svc:0"
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izabrali ste:" in args

    @patch("src.handlers.booking.load_config")
    async def test_service_selection_skipped_when_one_employee(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "svc:0"
        mock_load.return_value = mock_cfg
        emp = MagicMock()
        emp.id = 1
        emp.name = "Marko"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = [emp]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izabrali ste:" in args
        assert mock_context.user_data["selected_employee_id"] == 1

    @patch("src.handlers.booking.load_config")
    async def test_employee_selection_goes_to_dates(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "emp:1"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        assert mock_context.user_data["selected_employee_id"] == 1
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite datum" in args

    @patch("src.handlers.booking.load_config")
    async def test_bilo_ko_selection_goes_to_dates(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "emp:any"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        assert mock_context.user_data["selected_employee_id"] == "any"
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite datum" in args

    @patch("src.handlers.booking._build_date_keyboard")
    @patch("src.handlers.booking.load_config")
    async def test_service_selection_uses_config_horizon(self, mock_load, mock_date_kb, mock_update_cb, mock_context, mock_cfg):
        mock_cfg.bot.booking_horizon_days = 7
        mock_update_cb.callback_query.data = "svc:0"
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_date_kb.assert_called_once_with(days_ahead=7, has_employee=False)

    @patch("src.handlers.booking.load_config")
    async def test_book_back_employees_from_date(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "book_back_employees"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 1
        mock_load.return_value = mock_cfg
        emp1 = MagicMock()
        emp1.id = 1
        emp1.name = "Marko"
        emp2 = MagicMock()
        emp2.id = 2
        emp2.name = "Milena"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = [emp1, emp2]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite" in args

    def test_handler_pattern(self):
        assert isinstance(booking_callback_handler, CallbackQueryHandler)


class TestGenerateICS:
    def test_generates_valid_ics(self):
        s = Slot(date(2026, 7, 21), time(10, 0), time(10, 30))
        ics = _generate_ics(s, "Šišanje", "Knez Mihailova 5")
        assert "BEGIN:VCALENDAR" in ics
        assert "DTSTART" in ics
        assert "DTEND" in ics
        assert "DTSTAMP" in ics
        assert "SUMMARY:Šišanje" in ics
        assert "LOCATION:Knez Mihailova 5" in ics

    def test_empty_location(self):
        s = Slot(date(2026, 7, 21), time(10, 0), time(10, 30))
        ics = _generate_ics(s, "Šišanje", "")
        assert "LOCATION:" in ics


class TestDateKeyboard:
    def test_default_horizon(self):
        kb = _build_date_keyboard()
        buttons = kb.inline_keyboard
        day_buttons = [b for row in buttons for b in row if b.callback_data.startswith("date:")]
        assert len(day_buttons) == 14

    def test_custom_horizon(self):
        kb = _build_date_keyboard(days_ahead=7)
        buttons = kb.inline_keyboard
        day_buttons = [b for row in buttons for b in row if b.callback_data.startswith("date:")]
        assert len(day_buttons) == 7


class TestConfirmKeyboard:
    def test_has_confirm_and_cancel(self):
        kb = _build_confirm_keyboard()
        buttons = kb.inline_keyboard
        assert len(buttons) == 2
        assert buttons[0][0].callback_data == "book_confirm"
        assert buttons[1][0].callback_data == "book_cancel"


class TestGetExistingSlotsExclude:
    @patch("src.handlers.booking.load_config")
    async def test_excludes_specified_appointment(self, mock_load, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        other = MagicMock()
        other.appointment_date = date(2026, 7, 25)
        other.start_time = time(11, 0)
        other.end_time = time(11, 30)
        other.id = 100
        result.all.return_value = [other]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.booking import _get_existing_slots
        slots = await _get_existing_slots(mock_cfg, date(2026, 7, 25), mock_context, exclude_appointment_id=99)
        assert len(slots) == 1
        assert slots[0].start == time(11, 0)

    @patch("src.handlers.booking.load_config")
    async def test_exclude_passed_to_query(self, mock_load, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.booking import _get_existing_slots
        await _get_existing_slots(mock_cfg, date(2026, 7, 25), mock_context, exclude_appointment_id=99)
        stmt = session.execute.call_args[0][0]
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "appointments.id != 99" in compiled or '"appointments".id != 99' in compiled

    @patch("src.handlers.booking.load_config")
    async def test_returns_all_when_no_exclude(self, mock_load, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        cfg = mock_cfg
        from src.handlers.booking import _get_existing_slots
        slots = await _get_existing_slots(cfg, date(2026, 7, 25), mock_context)
        assert slots == []
