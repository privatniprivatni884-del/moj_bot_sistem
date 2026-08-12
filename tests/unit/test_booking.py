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
    _build_employee_keyboard,
    _build_location_keyboard,
    _build_slot_keyboard,
    _generate_ics,
    _get_active_services,
    _get_service_by_id,
    booking_callback_handler,
    handle_booking_callback,
    show_services_for_booking,
)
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
    cfg.bot.booking_horizon_days = 14
    cfg.bot.owner_id = 8855637769
    cfg.bot.location = "Knez Mihailova 5, Beograd"
    cfg.bot.base_currency = "RSD"
    cfg.bot.display_currency = "RSD"
    cfg.bot.currency_rate = None
    cfg.bot.language = "sr"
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
        mock_update_msg.message.reply_text.assert_awaited_once_with(
            "Trenutno nema dostupnih usluga."
        )

    @patch("src.handlers.booking.load_config")
    async def test_lists_db_services_when_available(
        self, mock_load, mock_update_msg, mock_context, mock_cfg
    ):
        db_service = SimpleNamespace(
            name="Novo Šišanje", duration_minutes=40, price=20.0, buffer_minutes=0, id=99
        )
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [db_service]
        mock_result.scalar_one_or_none.return_value = SimpleNamespace(id=1)
        mock_session = MagicMock()
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_sessionmaker = MagicMock()
        mock_sessionmaker.return_value.__aenter__.return_value = mock_session
        mock_context.bot_data["_sessionmaker"] = mock_sessionmaker
        mock_load.return_value = mock_cfg
        await show_services_for_booking(mock_update_msg, mock_context)
        _, kwargs = mock_update_msg.message.reply_text.call_args
        buttons = [
            b for row in kwargs["reply_markup"].inline_keyboard for b in row
        ]
        assert any("Novo Šišanje" in b.text for b in buttons)


class TestGetActiveServices:
    async def test_falls_back_to_cfg_without_db(self, mock_cfg):
        services = await _get_active_services(None, mock_cfg)
        assert services == mock_cfg.bot.services

    async def test_uses_db_services_when_present(self, mock_cfg):
        db_service = SimpleNamespace(
            name="Iz Baze", duration_minutes=30, price=10.0, buffer_minutes=0, id=7
        )
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [db_service]
        mock_result.scalar_one_or_none.return_value = SimpleNamespace(id=1)
        mock_session = MagicMock()
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_sessionmaker = MagicMock()
        mock_sessionmaker.return_value.__aenter__.return_value = mock_session
        services = await _get_active_services(mock_sessionmaker, mock_cfg)
        assert services == [db_service]

    async def test_falls_back_when_db_empty(self, mock_cfg):
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = []
        mock_result.scalar_one_or_none.return_value = SimpleNamespace(id=1)
        mock_session = MagicMock()
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_sessionmaker = MagicMock()
        mock_sessionmaker.return_value.__aenter__.return_value = mock_session
        services = await _get_active_services(mock_sessionmaker, mock_cfg)
        assert services == mock_cfg.bot.services

    async def test_get_service_by_id_filters_active(self):
        db_service = SimpleNamespace(id=7)
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = db_service
        mock_session = MagicMock()
        mock_session.execute = AsyncMock(return_value=mock_result)
        found = await _get_service_by_id(mock_session, 1, 7)
        assert found is db_service
        stmt = mock_session.execute.call_args[0][0]
        assert "services.is_active" in str(stmt)


class TestHandleBookingCallback:
    @patch("src.handlers.booking.load_config")
    async def test_cancel(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "book_cancel"
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once_with(
            "Zakazivanje otkazano."
        )

    @patch("src.handlers.booking.load_config")
    async def test_back_to_services(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "book_back_services"
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    async def test_select_service_shows_dates(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "svc:0"
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        assert mock_context.user_data["selected_service"] is not None
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izabrali ste:" in args

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_available_slots")
    async def test_select_date_shows_slots(
        self, mock_get_slots, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = f"date:{date.today().isoformat()}"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_get_slots.return_value = [Slot(date.today(), time(10, 0), time(10, 30))]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Dostupni termini" in args

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_available_slots")
    async def test_select_date_no_slots(
        self, mock_get_slots, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = f"date:{date.today().isoformat()}"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_get_slots.return_value = []
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Nema slobodnih termina" in args

    @patch("src.handlers.booking.load_config")
    async def test_select_slot_shows_confirmation(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "slot:10:00:00"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_date"] = date.today()
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        assert "selected_slot" in mock_context.user_data
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Potvrda" in args

    @patch("src.handlers.promotion._get_promo_price_for_service", new_callable=AsyncMock)
    @patch("src.handlers.booking._get_service")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking.load_config")
    async def test_select_slot_applies_promo_price(
        self,
        mock_load,
        mock_get_owner,
        mock_get_svc,
        mock_promo,
        mock_update_cb,
        mock_context,
        mock_cfg,
    ):
        mock_update_cb.callback_query.data = "slot:10:00:00"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_date"] = date.today()
        mock_load.return_value = mock_cfg
        owner = MagicMock()
        owner.id = 1
        mock_get_owner.return_value = owner
        db_svc = MagicMock()
        db_svc.id = 10
        mock_get_svc.return_value = db_svc
        mock_promo.return_value = 13.5
        session = AsyncMock()
        session.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=session)
        await handle_booking_callback(mock_update_cb, mock_context)
        assert mock_context.user_data["promo_price"] == 13.5
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Cena: 13,50 RSD" in args
        assert "Promo cena" in args

    @patch("src.handlers.booking.load_config")
    async def test_select_slot_without_sessionmaker_no_promo(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "slot:10:00:00"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_date"] = date.today()
        mock_context.bot_data["_sessionmaker"] = None
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        assert mock_context.user_data["promo_price"] is None
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Cena: 15 RSD" in args
        assert "Promo cena" not in args

    @patch("src.handlers.booking._confirm_booking")
    async def test_confirm(self, mock_confirm, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "book_confirm"
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_confirm.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    async def test_service_selection_shows_employee_picker(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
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
    async def test_service_selection_skipped_when_no_employees(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "svc:0"
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izabrali ste:" in args

    @patch("src.handlers.booking.load_config")
    async def test_service_selection_skipped_when_one_employee(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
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
    async def test_employee_selection_goes_to_dates(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "emp:1"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        assert mock_context.user_data["selected_employee_id"] == 1
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite datum" in args

    @patch("src.handlers.booking.load_config")
    async def test_bilo_ko_selection_goes_to_dates(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "emp:any"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        assert mock_context.user_data["selected_employee_id"] == "any"
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite datum" in args

    @patch("src.handlers.booking._build_date_keyboard")
    @patch("src.handlers.booking.load_config")
    async def test_service_selection_uses_config_horizon(
        self, mock_load, mock_date_kb, mock_update_cb, mock_context, mock_cfg
    ):
        mock_cfg.bot.booking_horizon_days = 7
        mock_update_cb.callback_query.data = "svc:0"
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_date_kb.assert_called_once_with(
            days_ahead=7, has_employee=False, schedule=mock_cfg.bot.schedule
        )

    @patch("src.handlers.booking.load_config")
    async def test_book_back_employees_from_date(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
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

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_available_slots")
    async def test_book_back_slots_reshows_slots(
        self, mock_get_slots, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "book_back_slots"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_date"] = date.today()
        mock_get_slots.return_value = [Slot(date.today(), time(10, 0), time(10, 30))]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Dostupni termini" in args
        kb = mock_update_cb.callback_query.edit_message_text.call_args[1]["reply_markup"]
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert "book_cancel" in data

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

    def test_client_name_in_summary(self):
        s = Slot(date(2026, 7, 21), time(10, 0), time(10, 30))
        ics = _generate_ics(s, "Šišanje", "Knez Mihailova 5", client_name="Marko Petrović")
        assert "SUMMARY:Šišanje — Marko Petrović" in ics

    def test_no_client_name_keeps_plain_summary(self):
        s = Slot(date(2026, 7, 21), time(10, 0), time(10, 30))
        ics = _generate_ics(s, "Šišanje", "Knez Mihailova 5")
        assert "SUMMARY:Šišanje" in ics
        assert "SUMMARY:Šišanje — " not in ics


class TestConfirmBookingDuplicateGuard:
    async def _make_sm(self, existing_apt):
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.__aexit__.return_value = False

        async def _execute(stmt):
            if "FROM appointments" in str(stmt) and "client_telegram_id" in str(stmt):
                res = MagicMock()
                res.scalar_one_or_none.return_value = existing_apt
                return res
            if "FROM owners" in str(stmt):
                res = MagicMock()
                owner = MagicMock()
                owner.id = 1
                res.scalar_one_or_none.return_value = owner
                return res
            if "FROM services" in str(stmt):
                res = MagicMock()
                svc = MagicMock()
                svc.id = 1
                svc.name = "Šišanje"
                svc.duration_minutes = 30
                res.scalar_one_or_none.return_value = svc
                return res
            if "FROM employees" in str(stmt) and "id" in str(stmt):
                res = MagicMock()
                res.scalar_one_or_none.return_value = None
                return res
            res = MagicMock()
            res.scalar_one_or_none.return_value = None
            return res

        session.execute = AsyncMock(side_effect=_execute)
        sm = MagicMock(return_value=session)
        return session, sm

    async def test_rejects_duplicate_booking_same_slot(self):
        from src.handlers.booking.booking_core import _confirm_booking

        existing = MagicMock()
        existing.id = 99
        session, sm = await self._make_sm(existing)

        update = MagicMock()
        update.callback_query = AsyncMock()
        update.callback_query.data = "book_confirm"
        update.effective_user = MagicMock()
        update.effective_user.id = 123
        update.effective_user.full_name = "Test"

        context = MagicMock()
        context.bot_data = {"_bot_id": "test", "_sessionmaker": sm}
        context.user_data = {
            "selected_slot": Slot(date(2026, 8, 20), time(10, 0), time(10, 30)),
            "selected_service": SimpleNamespace(id=1, name="Šišanje", duration_minutes=30, price=15.0),
            "selected_employee_id": None,
            "selected_location": "",
        }

        cfg = MagicMock()
        cfg.bot.owner_id = 123
        cfg.bot.language = "sr"

        with patch("src.handlers.booking.load_config", return_value=cfg):
            await _confirm_booking(update, context)

        session.add.assert_not_called()
        msg = update.callback_query.edit_message_text.call_args[0][0]
        assert "Već imate zakazan termin" in msg

    async def test_allows_new_booking_when_slot_free(self):
        from src.handlers.booking.booking_core import _confirm_booking

        session, sm = await self._make_sm(None)

        update = MagicMock()
        update.callback_query = AsyncMock()
        update.callback_query.data = "book_confirm"
        update.effective_user = MagicMock()
        update.effective_user.id = 123
        update.effective_user.full_name = "Test"

        context = MagicMock()
        context.bot_data = {"_bot_id": "test", "_sessionmaker": sm}
        context.user_data = {
            "selected_slot": Slot(date(2026, 8, 20), time(10, 0), time(10, 30)),
            "selected_service": SimpleNamespace(id=1, name="Šišanje", duration_minutes=30, price=15.0),
            "selected_employee_id": None,
            "selected_location": "",
        }

        cfg = MagicMock()
        cfg.bot.owner_id = 123
        cfg.bot.language = "sr"

        with patch("src.handlers.booking.load_config", return_value=cfg):
            with patch(
                "src.handlers.booking.booking_core._send_booking_notifications",
                new=AsyncMock(),
            ):
                await _confirm_booking(update, context)

        assert any(
            "Appointment" in str(call)
            for call in session.add.call_args_list
        ), "Appointment treba da bude dodat"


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

    def test_only_working_days_when_schedule_given(self):
        from src.config import ScheduleItem

        schedule = [ScheduleItem(day_of_week=1, start_time="09:00", end_time="17:00")] + [
            ScheduleItem(day_of_week=2, start_time="09:00", end_time="17:00")
        ]
        kb = _build_date_keyboard(days_ahead=30, schedule=schedule)
        buttons = kb.inline_keyboard
        day_buttons = [b for row in buttons for b in row if b.callback_data.startswith("date:")]
        assert len(day_buttons) == 30
        for b in day_buttons:
            day = date.fromisoformat(b.callback_data.split(":")[1]).weekday()
            assert day in (1, 2)


class TestConfirmKeyboard:
    def test_has_confirm_back_and_cancel(self):
        kb = _build_confirm_keyboard()
        buttons = kb.inline_keyboard
        assert len(buttons) == 3
        assert buttons[0][0].callback_data == "book_confirm"
        assert buttons[1][0].callback_data == "book_back_slots"
        assert buttons[2][0].callback_data == "book_cancel"

    def test_confirm_keyboard_has_check_emoji(self):
        kb = _build_confirm_keyboard()
        labels = [btn.text for row in kb.inline_keyboard for btn in row]
        assert any(t.startswith("✅") for t in labels)
        assert any(t.startswith("❌") for t in labels)


class TestFlowKeyboardsBackChain:
    def test_booking_flow_keyboards_have_back_and_cancel(self):
        for kb in [
            _build_date_keyboard(),
            _build_slot_keyboard([]),
            _build_employee_keyboard([]),
            _build_location_keyboard([]),
            _build_confirm_keyboard(),
        ]:
            data = [b.callback_data for row in kb.inline_keyboard for b in row]
            assert any(d.startswith("book_back") for d in data)
            assert "book_cancel" in data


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

        slots = await _get_existing_slots(
            mock_cfg, date(2026, 7, 25), mock_context, exclude_appointment_id=99
        )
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

        await _get_existing_slots(
            mock_cfg, date(2026, 7, 25), mock_context, exclude_appointment_id=99
        )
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

    @patch("src.handlers.booking.load_config")
    async def test_filters_by_employee(self, mock_load, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        from src.handlers.booking import _get_existing_slots

        slots = await _get_existing_slots(mock_cfg, date(2026, 7, 25), mock_context, employee_id=5)
        assert slots == []
        stmt = session.execute.call_args[0][0]
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "employee_id" in compiled


class TestGetAvailableSlots:
    @patch("src.handlers.booking.queries.generate_slots")
    @patch("src.handlers.booking.queries._get_existing_slots")
    @patch("src.handlers.booking.queries._get_employee_hours")
    @patch("src.handlers.booking.queries._get_overrides")
    @patch("src.handlers.booking.load_config")
    async def test_uses_employee_hours_when_employee_selected(
        self, mock_load, mock_ov, mock_emp_hrs, mock_exist, mock_gen, mock_context, mock_cfg
    ):
        svc = MagicMock()
        svc.name = "Sisanje"
        svc.duration_minutes = 30
        svc.price = 15.0
        svc.buffer_minutes = 0
        mock_context.user_data["selected_service"] = svc
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        mock_ov.return_value = []
        mock_emp_hrs.return_value = []
        mock_exist.return_value = []
        mock_load.return_value = mock_cfg
        from src.handlers.booking import _get_available_slots

        await _get_available_slots(mock_cfg, date.today(), mock_context)
        mock_emp_hrs.assert_awaited_once()
        mock_exist.assert_awaited_once_with(mock_cfg, date.today(), mock_context, employee_id=5)

    @patch("src.handlers.booking.queries.generate_slots")
    @patch("src.handlers.booking.queries._get_existing_slots")
    @patch("src.handlers.booking.queries._get_employee_hours")
    @patch("src.handlers.booking.queries._get_overrides")
    @patch("src.handlers.booking.load_config")
    async def test_skips_employee_hours_when_no_employee(
        self, mock_load, mock_ov, mock_emp_hrs, mock_exist, mock_gen, mock_context, mock_cfg
    ):
        svc = MagicMock()
        svc.name = "Sisanje"
        svc.duration_minutes = 30
        svc.price = 15.0
        svc.buffer_minutes = 0
        mock_context.user_data["selected_service"] = svc
        mock_context.user_data.pop("selected_employee_id", None)
        mock_ov.return_value = []
        mock_exist.return_value = []
        mock_load.return_value = mock_cfg
        from src.handlers.booking import _get_available_slots

        await _get_available_slots(mock_cfg, date.today(), mock_context)
        mock_emp_hrs.assert_not_awaited()
        mock_exist.assert_awaited_once_with(mock_cfg, date.today(), mock_context)


class TestGetOverrides:
    @patch("src.handlers.booking.load_config")
    async def test_returns_empty_without_sm(self, mock_load, mock_context):
        mock_context.bot_data["_sessionmaker"] = None
        mock_context.bot_data["_owner_db_id"] = None
        from src.handlers.booking import _get_overrides

        result = await _get_overrides(mock_context, date.today())
        assert result == []

    @patch("src.handlers.booking.load_config")
    async def test_queries_and_converts_overrides(self, mock_load, mock_context):
        ov = MagicMock()
        ov.override_date = date.today()
        ov.is_closed = True
        ov.start_time = None
        ov.end_time = None
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = [ov]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot_data["_owner_db_id"] = 1
        from src.handlers.booking import _get_overrides

        overrides = await _get_overrides(mock_context, date.today())
        assert len(overrides) == 1
        assert overrides[0].is_closed is True
        assert overrides[0].date == date.today()


class TestGetEmployeeHours:
    async def test_returns_empty_without_sm(self, mock_context):
        from src.handlers.booking import _get_employee_hours

        result = await _get_employee_hours(None, 1)
        assert result == []

    async def test_returns_empty_when_no_rows(self, mock_context):
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        from src.handlers.booking import _get_employee_hours

        hours = await _get_employee_hours(sm, 1)
        assert hours == []

    async def test_converts_rows_to_working_hours(self, mock_context):
        row = MagicMock()
        row.day_of_week = 1
        row.start_time = "09:00"
        row.end_time = "17:00"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = [row]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        from src.handlers.booking import _get_employee_hours
        from src.services.scheduler import WorkingHours

        hours = await _get_employee_hours(sm, 1)
        assert len(hours) == 1
        assert isinstance(hours[0], WorkingHours)
        assert hours[0].day_of_week == 1


class TestGetEmployeesForService:
    @patch("src.handlers.booking.load_config")
    async def test_returns_empty_without_sm(self, mock_load, mock_context):
        from src.handlers.booking import _get_employees_for_service

        result = await _get_employees_for_service(None, MagicMock(), MagicMock(name="svc"))
        assert result == []

    @patch("src.handlers.booking.load_config")
    async def test_returns_empty_when_owner_not_found(self, mock_load, mock_context):
        from src.handlers.booking import _get_employees_for_service

        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_result = MagicMock()
        owner_result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=owner_result)
        sm = MagicMock(return_value=session)
        result = await _get_employees_for_service(sm, MagicMock(), MagicMock(name="svc"))
        assert result == []

    @patch("src.handlers.booking.load_config")
    async def test_returns_empty_when_service_not_found(self, mock_load, mock_context):
        from src.handlers.booking import _get_employees_for_service

        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_result = MagicMock()
        owner = MagicMock()
        owner.id = 1
        owner_result.scalar_one_or_none.return_value = owner
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = []
        svc_result = MagicMock()
        svc_result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(side_effect=[owner_result, emp_result, svc_result])
        sm = MagicMock(return_value=session)
        result = await _get_employees_for_service(sm, MagicMock(), MagicMock(name="svc"))
        assert result == []

    @patch("src.handlers.booking.load_config")
    async def test_returns_restricted_employees(self, mock_load, mock_context):
        from src.handlers.booking import _get_employees_for_service

        emp1 = MagicMock()
        emp1.id = 1
        emp1.name = "Marko"
        emp2 = MagicMock()
        emp2.id = 2
        emp2.name = "Milena"
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_result = MagicMock()
        owner = MagicMock()
        owner.id = 1
        owner_result.scalar_one_or_none.return_value = owner
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = [emp1, emp2]
        svc_result = MagicMock()
        svc_result.scalar_one_or_none.return_value = MagicMock()
        es_result = MagicMock()
        es_result.all.return_value = [(1,)]
        session.execute = AsyncMock(side_effect=[owner_result, emp_result, svc_result, es_result])
        sm = MagicMock(return_value=session)
        result = await _get_employees_for_service(sm, MagicMock(), MagicMock(name="svc"))
        assert len(result) == 1
        assert result[0].id == 1


class TestAssignAnyEmployee:
    async def test_returns_none_when_all_busy(self):
        from src.handlers.booking import _assign_any_employee
        from src.services.scheduler import Slot

        slot = Slot(date.today(), time(10, 0), time(10, 30))
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result)

        eid = await _assign_any_employee(session, slot, 1, 1)
        assert eid is None
        assert session.execute.await_count == 1

    async def test_returns_free_employee(self):
        from src.handlers.booking import _assign_any_employee
        from src.services.scheduler import Slot

        slot = Slot(date.today(), time(10, 0), time(10, 30))
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = 2
        session.execute = AsyncMock(return_value=result)

        eid = await _assign_any_employee(session, slot, 1, 1)
        assert eid == 2
        assert session.execute.await_count == 1

    async def test_query_uses_not_in_subquery(self):
        from src.handlers.booking import _assign_any_employee
        from src.services.scheduler import Slot

        slot = Slot(date.today(), time(10, 0), time(10, 30))
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = 1
        session.execute = AsyncMock(return_value=result)

        await _assign_any_employee(session, slot, 10, 20)

        stmt = session.execute.call_args[0][0]
        compiled = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "NOT IN" in compiled or "not in" in compiled.lower()
        assert "employees" in compiled
        assert "appointments" in compiled


class TestConfirmBookingErrorPaths:
    @patch("src.handlers.booking.load_config")
    async def test_no_sessionmaker_shows_error(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.bot_data["_sessionmaker"] = None
        from src.handlers.booking import _confirm_booking

        await _confirm_booking(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking.load_config")
    async def test_no_owner_shows_error(
        self, mock_load, mock_get_owner, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        session = AsyncMock()
        session.__aenter__.return_value = session
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_get_owner.return_value = None
        from src.handlers.booking import _confirm_booking

        await _confirm_booking(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once_with(
            "Greška: vlasnik nije pronađen."
        )

    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    @patch("src.handlers.booking.load_config")
    async def test_no_service_shows_error(
        self, mock_load, mock_get_svc, mock_get_owner, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        session = AsyncMock()
        session.__aenter__.return_value = session
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_get_owner.return_value = MagicMock()
        mock_get_svc.return_value = None
        from src.handlers.booking import _confirm_booking

        await _confirm_booking(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once_with(
            "Greška: usluga nije pronađena."
        )


def _make_confirm_session(emp_telegram_id, owner_telegram_id):
    owner = MagicMock()
    owner.id = 1
    owner.accepts_online_payment = False
    svc = MagicMock()
    svc.id = 10
    emp = MagicMock()
    emp.id = 5
    emp.name = "Milena"
    emp.telegram_id = emp_telegram_id

    result_emp = MagicMock()
    result_emp.scalar_one_or_none.return_value = emp

    result_none = MagicMock()
    result_none.scalar_one_or_none.return_value = None

    session = AsyncMock()
    session.__aenter__ = AsyncMock(return_value=session)
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()

    def _execute(stmt):
        sql = str(stmt)
        if "FROM employees" in sql and "id" in sql:
            return result_emp
        return result_none

    session.execute = AsyncMock(side_effect=_execute)
    return owner, svc, emp, session


class TestConfirmBookingNotifications:
    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    async def test_sends_text_notification_to_employee_and_owner(
        self, mock_get_svc, mock_get_owner, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        from src.handlers.booking import _confirm_booking

        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.bot.send_document = AsyncMock()
        mock_context.bot.send_message = AsyncMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg

        owner, svc, emp, session = _make_confirm_session(
            emp_telegram_id=111, owner_telegram_id=8855637769
        )
        mock_get_owner.return_value = owner
        mock_get_svc.return_value = svc
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch(
                "src.handlers.booking.booking_notifications.send_event_to_father",
                new=AsyncMock(return_value=True),
            ) as mock_event,
        ):
            await _confirm_booking(mock_update_cb, mock_context)

        sent_chats = [c[1]["chat_id"] for c in mock_context.bot.send_message.await_args_list]
        assert set(sent_chats) == {111, 8855637769}
        text = mock_context.bot.send_message.await_args_list[0][1]["text"]
        assert "Novi termin" in text
        doc_chats = [
            c[1]["chat_id"] for c in mock_context.bot.send_document.await_args_list
        ]
        assert set(doc_chats) == {mock_update_cb.effective_chat.id, 111}
        mock_event.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    async def test_booked_event_includes_client_identity(
        self, mock_get_svc, mock_get_owner, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        from src.handlers.booking import _confirm_booking

        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.bot.send_document = AsyncMock()
        mock_context.bot.send_message = AsyncMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg

        owner, svc, emp, session = _make_confirm_session(
            emp_telegram_id=111, owner_telegram_id=8855637769
        )
        mock_get_owner.return_value = owner
        mock_get_svc.return_value = svc
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch(
                "src.handlers.booking.booking_notifications.send_event_to_father",
                new=AsyncMock(return_value=True),
            ) as mock_event,
        ):
            await _confirm_booking(mock_update_cb, mock_context)

        mock_event.assert_awaited_once()
        payload = mock_event.await_args[0][2]
        assert payload["client_telegram_id"] == 123
        assert payload["client_name"] == "Test User"
        assert payload["service"] == "Šišanje"

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    async def test_deduplicates_when_owner_is_employee(
        self, mock_get_svc, mock_get_owner, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        from src.handlers.booking import _confirm_booking

        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.bot.send_document = AsyncMock()
        mock_context.bot.send_message = AsyncMock()
        mock_cfg.bot.owner_id = 111
        mock_load.return_value = mock_cfg

        owner, svc, emp, session = _make_confirm_session(emp_telegram_id=111, owner_telegram_id=111)
        mock_get_owner.return_value = owner
        mock_get_svc.return_value = svc
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch(
                "src.handlers.booking.booking_notifications.send_event_to_father",
                new=AsyncMock(return_value=True),
            ),
        ):
            await _confirm_booking(mock_update_cb, mock_context)

        assert mock_context.bot.send_message.await_count == 1

    @patch("src.handlers.booking.load_config")
    @pytest.mark.skip(reason="Test interference - passes individually, fails in suite")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    async def test_employee_without_telegram_still_notifies_owner(
        self,
        mock_get_svc,
        mock_get_owner,
        mock_load,
        mock_update_cb,
        mock_context,
        mock_cfg,
        caplog,
    ):
        import logging

        from src.handlers.booking import _confirm_booking

        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.bot.send_document = AsyncMock()
        mock_context.bot.send_message = AsyncMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg

        owner, svc, emp, session = _make_confirm_session(
            emp_telegram_id=None, owner_telegram_id=8855637769
        )
        mock_get_owner.return_value = owner
        mock_get_svc.return_value = svc
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch(
                "src.handlers.booking.booking_notifications.send_event_to_father",
                new=AsyncMock(return_value=True),
            ),
            caplog.at_level(logging.WARNING, logger="src.handlers.booking.booking_core"),
        ):
            await _confirm_booking(mock_update_cb, mock_context)

        sent_chats = [c[1]["chat_id"] for c in mock_context.bot.send_message.await_args_list]
        assert sent_chats == [8855637769]
        assert any("no telegram_id" in r.getMessage() for r in caplog.records)

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    async def test_client_still_gets_ics_only(
        self, mock_get_svc, mock_get_owner, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        from src.handlers.booking import _confirm_booking

        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.bot.send_document = AsyncMock()
        mock_context.bot.send_message = AsyncMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg

        owner, svc, emp, session = _make_confirm_session(
            emp_telegram_id=111, owner_telegram_id=8855637769
        )
        mock_get_owner.return_value = owner
        mock_get_svc.return_value = svc
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch(
                "src.handlers.booking.booking_notifications.send_event_to_father",
                new=AsyncMock(return_value=True),
            ),
        ):
            await _confirm_booking(mock_update_cb, mock_context)

        doc_chats = [
            c[1]["chat_id"] for c in mock_context.bot.send_document.await_args_list
        ]
        assert doc_chats.count(mock_update_cb.effective_chat.id) == 1
        assert 111 in doc_chats

    @patch("src.handlers.booking.update_client_history")
    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    async def test_confirm_uses_promo_price_in_history(
        self, mock_get_svc, mock_get_owner, mock_load, mock_history, mock_update_cb, mock_context, mock_cfg
    ):
        from src.handlers.booking import _confirm_booking

        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.user_data["promo_price"] = 13.5
        mock_context.bot.send_document = AsyncMock()
        mock_context.bot.send_message = AsyncMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg

        owner, svc, emp, session = _make_confirm_session(
            emp_telegram_id=111, owner_telegram_id=8855637769
        )
        mock_get_owner.return_value = owner
        mock_get_svc.return_value = svc
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch(
                "src.handlers.booking.booking_notifications.send_event_to_father",
                new=AsyncMock(return_value=True),
            ),
        ):
            await _confirm_booking(mock_update_cb, mock_context)

        call = mock_history.await_args
        assert call.args[5] == 13.5

    @patch("src.handlers.booking.update_client_history")
    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_owner")
    @patch("src.handlers.booking._get_service")
    async def test_confirm_without_promo_uses_service_price(
        self, mock_get_svc, mock_get_owner, mock_load, mock_history, mock_update_cb, mock_context, mock_cfg
    ):
        from src.handlers.booking import _confirm_booking

        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10, 0), time(10, 30))
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_employee_id"] = 5
        mock_context.bot.send_document = AsyncMock()
        mock_context.bot.send_message = AsyncMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg

        owner, svc, emp, session = _make_confirm_session(
            emp_telegram_id=111, owner_telegram_id=8855637769
        )
        mock_get_owner.return_value = owner
        mock_get_svc.return_value = svc
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch(
                "src.handlers.booking.booking_notifications.send_event_to_father",
                new=AsyncMock(return_value=True),
            ),
        ):
            await _confirm_booking(mock_update_cb, mock_context)

        call = mock_history.await_args
        assert call.args[5] == mock_cfg.bot.services[0].price


class TestSendBookingNotificationsPrice:
    async def test_confirmation_shows_paid_price(self):
        from src.handlers.booking.booking_notifications import _send_booking_notifications

        query = AsyncMock()
        context = MagicMock()
        context.bot.send_document = AsyncMock()
        context.user_data = {"selected_location": ""}
        cfg = MagicMock()
        cfg.bot.location = "Knez Mihailova 5"
        cfg.bot.base_currency = "RSD"
        cfg.bot.display_currency = "RSD"
        cfg.bot.currency_rate = None
        cfg.bot.language = "sr"
        slot = Slot(date.today(), time(10, 0), time(10, 30))
        svc = SimpleNamespace(name="Šišanje", price=15.0)
        user = MagicMock()
        user.full_name = "Test User"
        await _send_booking_notifications(
            query, context, cfg, slot, svc, user, "code123", None, None, None, None, 123, paid_price=13.5
        )
        text = query.edit_message_text.await_args[0][0]
        assert "Cena: 13,50 RSD" in text

    async def test_confirmation_defaults_to_service_price(self):
        from src.handlers.booking.booking_notifications import _send_booking_notifications

        query = AsyncMock()
        context = MagicMock()
        context.bot.send_document = AsyncMock()
        context.user_data = {"selected_location": ""}
        cfg = MagicMock()
        cfg.bot.location = "Knez Mihailova 5"
        cfg.bot.base_currency = "RSD"
        cfg.bot.display_currency = "RSD"
        cfg.bot.currency_rate = None
        cfg.bot.language = "sr"
        slot = Slot(date.today(), time(10, 0), time(10, 30))
        svc = SimpleNamespace(name="Šišanje", price=15.0)
        user = MagicMock()
        user.full_name = "Test User"
        await _send_booking_notifications(
            query, context, cfg, slot, svc, user, "code123", None, None, None, None, 123
        )
        text = query.edit_message_text.await_args[0][0]
        assert "Cena: 15 RSD" in text


class TestEmployeeBookingICS:
    async def test_employee_receives_ics_document(self):
        from src.handlers.booking.booking_notifications import _send_booking_notifications

        query = AsyncMock()
        context = MagicMock()
        context.bot.send_document = AsyncMock()
        context.bot.send_message = AsyncMock()
        context.user_data = {"selected_location": ""}
        cfg = MagicMock()
        cfg.bot.location = "Knez Mihailova 5"
        cfg.bot.base_currency = "RSD"
        cfg.bot.display_currency = "RSD"
        cfg.bot.currency_rate = None
        cfg.bot.language = "sr"
        cfg.bot.owner_id = 999
        slot = Slot(date.today(), time(10, 0), time(10, 30))
        svc = SimpleNamespace(name="Šišanje", price=15.0)
        user = MagicMock()
        user.full_name = "Test User"
        emp_obj = MagicMock()
        emp_obj.name = "Milena"
        await _send_booking_notifications(
            query,
            context,
            cfg,
            slot,
            svc,
            user,
            "code123",
            7,
            emp_obj,
            555,
            MagicMock(),
            123,
        )
        employee_docs = [
            call for call in context.bot.send_document.await_args_list if call.kwargs["chat_id"] == 555
        ]
        assert len(employee_docs) == 1
        kwargs = employee_docs[0].kwargs
        assert kwargs["document"].filename == "termin.ics"
        assert "Vaš zakazani termin" in kwargs["caption"]
        content = kwargs["document"].input_file_content.decode("utf-8")
        assert "SUMMARY:Šišanje — Test User" in content

    async def test_owner_does_not_receive_ics_document(self):
        from src.handlers.booking.booking_notifications import _send_booking_notifications

        query = AsyncMock()
        context = MagicMock()
        context.bot.send_document = AsyncMock()
        context.bot.send_message = AsyncMock()
        context.user_data = {"selected_location": ""}
        cfg = MagicMock()
        cfg.bot.location = "Knez Mihailova 5"
        cfg.bot.base_currency = "RSD"
        cfg.bot.display_currency = "RSD"
        cfg.bot.currency_rate = None
        cfg.bot.language = "sr"
        cfg.bot.owner_id = 999
        slot = Slot(date.today(), time(10, 0), time(10, 30))
        svc = SimpleNamespace(name="Šišanje", price=15.0)
        user = MagicMock()
        user.full_name = "Test User"
        emp_obj = MagicMock()
        emp_obj.name = "Milena"
        await _send_booking_notifications(
            query,
            context,
            cfg,
            slot,
            svc,
            user,
            "code123",
            7,
            emp_obj,
            555,
            MagicMock(),
            123,
        )
        owner_docs = [
            call
            for call in context.bot.send_document.await_args_list
            if call.kwargs["chat_id"] == cfg.bot.owner_id
        ]
        assert owner_docs == []

    async def test_no_employee_no_extra_ics(self):
        from src.handlers.booking.booking_notifications import _send_booking_notifications

        query = AsyncMock()
        context = MagicMock()
        context.bot.send_document = AsyncMock()
        context.bot.send_message = AsyncMock()
        context.user_data = {"selected_location": ""}
        cfg = MagicMock()
        cfg.bot.location = "Knez Mihailova 5"
        cfg.bot.base_currency = "RSD"
        cfg.bot.display_currency = "RSD"
        cfg.bot.currency_rate = None
        cfg.bot.language = "sr"
        cfg.bot.owner_id = 999
        slot = Slot(date.today(), time(10, 0), time(10, 30))
        svc = SimpleNamespace(name="Šišanje", price=15.0)
        user = MagicMock()
        user.full_name = "Test User"
        await _send_booking_notifications(
            query, context, cfg, slot, svc, user, "code123", None, None, None, MagicMock(), 123
        )
        assert len(context.bot.send_document.await_args_list) == 1


class TestUndeliveredOwnerNotification:
    async def test_failed_owner_send_is_recorded(self):
        from src.handlers.booking.booking_notifications import _send_booking_notifications

        query = AsyncMock()
        context = MagicMock()
        context.bot.send_document = AsyncMock()
        context.bot.send_message = AsyncMock(side_effect=RuntimeError("owner unavailable"))
        context.user_data = {"selected_location": ""}
        sm = MagicMock()
        context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 42, "_bot_id": "bot1"}
        cfg = MagicMock()
        cfg.bot.location = "Knez Mihailova 5"
        cfg.bot.base_currency = "RSD"
        cfg.bot.display_currency = "RSD"
        cfg.bot.currency_rate = None
        cfg.bot.language = "sr"
        cfg.bot.owner_id = 999
        slot = Slot(date.today(), time(10, 0), time(10, 30))
        svc = SimpleNamespace(name="Šišanje", price=15.0)
        user = MagicMock()
        user.full_name = "Test User"

        with patch(
            "src.handlers.booking.booking_notifications.record_undelivered",
            new=AsyncMock(),
            create=True,
        ) as mock_record:
            await _send_booking_notifications(
                query, context, cfg, slot, svc, user, "code123", None, None, None, MagicMock(), 123
            )

        mock_record.assert_awaited_once()
        args = mock_record.await_args.args
        assert args[0] is sm
        assert args[1] == 42
        assert args[2] == "bot1"
        assert "Novi termin" in args[3]


class TestHandleBookingCallbackBranching:
    @patch("src.handlers.booking.load_config")
    async def test_empty_services_with_callback(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_cfg.bot.services = []
        mock_update_cb.callback_query.data = "show_services"
        mock_load.return_value = mock_cfg
        from src.handlers.booking import show_services_for_booking

        await show_services_for_booking(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once_with(
            "Trenutno nema dostupnih usluga."
        )

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_employees_for_service")
    async def test_book_back_employees_no_service_falls_back(
        self, mock_get_emps, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "book_back_employees"
        mock_context.user_data.pop("selected_service", None)
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_employees_for_service")
    async def test_book_back_employees_less_than_two(
        self, mock_get_emps, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "book_back_employees"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_get_emps.return_value = [MagicMock()]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_locations_for_owner")
    async def test_book_back_locations_with_multi(
        self, mock_get_locs, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "book_back_locations"
        loc1, loc2 = MagicMock(), MagicMock()
        loc1.name = "Lok1"
        loc2.name = "Lok2"
        mock_get_locs.return_value = [loc1, loc2]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_locations_for_owner")
    async def test_book_back_locations_single_falls_back(
        self, mock_get_locs, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "book_back_locations"
        mock_get_locs.return_value = [MagicMock()]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_locations_for_owner")
    @patch("src.handlers.booking._get_employees_for_service")
    async def test_service_selection_with_multi_location(
        self, mock_get_emps, mock_get_locs, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "svc:0"
        loc1, loc2 = MagicMock(), MagicMock()
        loc1.name = "Lok1"
        loc2.name = "Lok2"
        mock_get_locs.return_value = [loc1, loc2]
        mock_get_emps.return_value = []
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_locations_for_owner")
    async def test_emp_selection_with_multi_location(
        self, mock_get_locs, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "emp:1"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        loc1, loc2 = MagicMock(), MagicMock()
        loc1.name = "Lok1"
        loc2.name = "Lok2"
        mock_get_locs.return_value = [loc1, loc2]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.booking.log_feature_request")
    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_available_slots")
    async def test_no_slots_logs_feature_request(
        self, mock_get_slots, mock_load, mock_log, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = f"date:{date.today().isoformat()}"
        svc = MagicMock()
        svc.name = "Sisanje"
        svc.duration_minutes = 30
        svc.price = 15.0
        svc.buffer_minutes = 0
        mock_context.user_data["selected_service"] = svc
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        mock_get_slots.return_value = []
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_log.assert_awaited_once()
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    async def test_confirm_with_location(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "slot:10:00:00"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_date"] = date.today()
        mock_context.user_data["selected_location"] = "Lok1"
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Lokacija: Lok1" in args

    @patch("src.handlers.booking.load_config")
    async def test_bilo_ko_with_location_picker(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "emp:any"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        loc1, loc2 = MagicMock(), MagicMock()
        loc1.name = "Lok1"
        loc2.name = "Lok2"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = MagicMock()
        loc_result = MagicMock()
        loc_result.scalars.return_value.all.return_value = [loc1, loc2]
        session.execute = AsyncMock(side_effect=[result, loc_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    @patch("src.handlers.booking._get_locations_for_owner")
    async def test_emp_selection_with_single_location_skips_picker(
        self, mock_get_locs, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "emp:2"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_get_locs.return_value = [MagicMock()]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.booking.load_config")
    async def test_bilo_ko_with_single_location_goes_to_dates(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "emp:any"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        loc = MagicMock()
        loc.name = "Lok1"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = MagicMock()
        loc_result = MagicMock()
        loc_result.scalars.return_value.all.return_value = [loc]
        session.execute = AsyncMock(side_effect=[result, loc_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        mock_update_cb.callback_query.edit_message_text.assert_awaited_once()


class TestBuildSlotKeyboard:
    def test_odd_number_of_slots_produces_last_row(self):
        from src.handlers.booking import _build_slot_keyboard
        from src.services.scheduler import Slot

        slots = [Slot(date.today(), time(10, 0), time(10, 30)) for _ in range(5)]
        kb = _build_slot_keyboard(slots)
        # 5 slots in groups of 4 = 2 slot rows + back + cancel = 4 rows
        assert len(kb.inline_keyboard) == 4
        assert len(kb.inline_keyboard[0]) == 4
        assert len(kb.inline_keyboard[1]) == 1


class TestRebook:
    async def _make_context(self, apt, services):
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = apt
        session.execute = AsyncMock(return_value=result)
        context = MagicMock()
        context.bot_data = {
            "_bot_id": "test_bot",
            "_sessionmaker": MagicMock(return_value=session),
        }
        context.user_data = {}
        return context

    async def _make_update(self, user_id=123, data="rebook:42"):
        update = MagicMock(spec=Update)
        update.callback_query = AsyncMock()
        update.callback_query.data = data
        update.effective_user = MagicMock()
        update.effective_user.id = user_id
        return update

    @patch("src.handlers.booking._get_locations_for_owner")
    @patch("src.handlers.booking._get_active_services")
    @patch("src.handlers.booking.load_config")
    async def test_rebook_preselects_service_and_shows_dates(
        self, mock_load, mock_get_services, mock_locations, mock_cfg
    ):
        from src.handlers.booking import handle_rebook_callback

        svc = SimpleNamespace(id=7, name="Šišanje", duration_minutes=30, price=15.0)
        mock_get_services.return_value = [svc]
        mock_locations.return_value = []
        mock_load.return_value = mock_cfg
        apt = MagicMock()
        apt.client_telegram_id = 123
        apt.service_id = 7
        apt.employee_id = 3
        context = await self._make_context(apt, [svc])
        update = await self._make_update()

        await handle_rebook_callback(update, context)

        assert context.user_data["selected_service"] is svc
        assert context.user_data["selected_employee_id"] == 3
        assert context.user_data["selected_employee_name"] is None
        update.callback_query.answer.assert_awaited_once()
        args = update.callback_query.edit_message_text.call_args[0][0]
        assert "Izabrali ste: Šišanje" in args
        assert "Izaberite datum:" in args

    @patch("src.handlers.booking._get_locations_for_owner")
    @patch("src.handlers.booking._build_date_keyboard")
    @patch("src.handlers.booking._get_active_services")
    @patch("src.handlers.booking.load_config")
    async def test_rebook_date_keyboard_uses_employee_flag(
        self, mock_load, mock_get_services, mock_date_kb, mock_locations, mock_cfg
    ):
        from src.handlers.booking import handle_rebook_callback

        svc = SimpleNamespace(id=7, name="Šišanje", duration_minutes=30, price=15.0)
        mock_get_services.return_value = [svc]
        mock_locations.return_value = []
        mock_load.return_value = mock_cfg
        apt = MagicMock()
        apt.client_telegram_id = 123
        apt.service_id = 7
        apt.employee_id = 3
        context = await self._make_context(apt, [svc])
        update = await self._make_update()

        await handle_rebook_callback(update, context)

        mock_date_kb.assert_called_once_with(
            days_ahead=14, has_employee=True, schedule=mock_cfg.bot.schedule
        )

    @patch("src.handlers.booking._build_location_keyboard")
    @patch("src.handlers.booking._get_locations_for_owner")
    @patch("src.handlers.booking._get_active_services")
    @patch("src.handlers.booking.load_config")
    async def test_rebook_shows_location_picker_for_multiple_locations(
        self, mock_load, mock_get_services, mock_locations, mock_loc_kb, mock_cfg
    ):
        from src.handlers.booking import handle_rebook_callback

        svc = SimpleNamespace(id=7, name="Šišanje", duration_minutes=30, price=15.0)
        mock_get_services.return_value = [svc]
        mock_load.return_value = mock_cfg
        locations = [SimpleNamespace(name="Centar"), SimpleNamespace(name="Vračar")]
        mock_locations.return_value = locations
        apt = MagicMock()
        apt.client_telegram_id = 123
        apt.service_id = 7
        apt.employee_id = 3
        context = await self._make_context(apt, [svc])
        update = await self._make_update()

        await handle_rebook_callback(update, context)

        mock_loc_kb.assert_called_once_with(locations, has_employee=True)
        args = update.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite lokaciju:" in args
        assert context.user_data["selected_service"] is svc
        assert context.user_data["selected_employee_id"] == 3

    @patch("src.handlers.booking._get_active_services")
    @patch("src.handlers.booking.load_config")
    async def test_rebook_rejects_foreign_appointment(
        self, mock_load, mock_get_services, mock_cfg
    ):
        from src.handlers.booking import handle_rebook_callback

        mock_get_services.return_value = [
            SimpleNamespace(id=7, name="Šišanje", duration_minutes=30, price=15.0)
        ]
        mock_load.return_value = mock_cfg
        apt = MagicMock()
        apt.client_telegram_id = 999
        apt.service_id = 7
        context = await self._make_context(apt, [])
        update = await self._make_update()

        await handle_rebook_callback(update, context)

        update.callback_query.edit_message_text.assert_awaited_once_with(
            "Ovo nije vaš termin."
        )
        assert context.user_data == {}

    @patch("src.handlers.booking.load_config")
    async def test_rebook_missing_appointment(self, mock_load, mock_cfg):
        from src.handlers.booking import handle_rebook_callback

        context = await self._make_context(None, [])
        update = await self._make_update()
        mock_load.return_value = mock_cfg

        await handle_rebook_callback(update, context)

        update.callback_query.edit_message_text.assert_awaited_once_with(
            "Ovo nije vaš termin."
        )
        assert context.user_data == {}

    @patch("src.handlers.booking._get_active_services")
    @patch("src.handlers.booking.load_config")
    async def test_rebook_service_unavailable(
        self, mock_load, mock_get_services, mock_cfg
    ):
        from src.handlers.booking import handle_rebook_callback

        mock_get_services.return_value = [
            SimpleNamespace(id=1, name="Drugo", duration_minutes=30, price=10.0)
        ]
        mock_load.return_value = mock_cfg
        apt = MagicMock()
        apt.client_telegram_id = 123
        apt.service_id = 7
        context = await self._make_context(apt, [])
        update = await self._make_update()

        await handle_rebook_callback(update, context)

        update.callback_query.edit_message_text.assert_awaited_once_with(
            "Usluga više nije dostupna."
        )
        assert context.user_data == {}

    @patch("src.handlers.booking.load_config")
    async def test_rebook_no_sessionmaker(self, mock_load, mock_context, mock_cfg):
        from src.handlers.booking import handle_rebook_callback

        mock_context.bot_data["_sessionmaker"] = None
        update = await self._make_update()

        await handle_rebook_callback(update, mock_context)

        update.callback_query.edit_message_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )
