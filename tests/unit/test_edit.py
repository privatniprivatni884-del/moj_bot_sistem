from __future__ import annotations

from datetime import date, time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import InlineKeyboardMarkup, Update
from telegram.ext import CallbackQueryHandler

from src.models.child import Appointment


@pytest.fixture
def mock_update_cb_owner() -> MagicMock:
    update = MagicMock(spec=Update)
    update.callback_query = AsyncMock()
    update.callback_query.data = "edit_sel:1"
    update.effective_user = MagicMock()
    update.effective_user.id = 999
    update.effective_chat = MagicMock()
    update.effective_chat.id = 999
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None, "_edit_proposals": {}}
    ctx.user_data = {}
    ctx.bot.send_message = AsyncMock()
    return ctx


@pytest.fixture
def mock_appointment() -> MagicMock:
    apt = MagicMock(spec=Appointment)
    apt.id = 1
    apt.owner_id = 1
    apt.service_id = 1
    apt.employee_id = 1
    apt.client_telegram_id = 456
    apt.client_name = "Pera Peric"
    apt.appointment_date = date(2026, 8, 1)
    apt.start_time = time(10, 0)
    apt.end_time = time(10, 30)
    apt.status = "confirmed"
    apt.cancellation_code = "abc123"
    return apt


class TestEditSelect:
    @patch("src.handlers.edit.load_config")
    async def test_select_appointment_shows_what_menu(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_load.return_value.owner_id = 999
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_select_handler
        await edit_select_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once()
        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Izmena termina" in args
        assert mock_context.user_data["edit_appointment_id"] == 1

    @patch("src.handlers.edit.load_config")
    async def test_select_cancelled_appointment_shows_error(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_load.return_value.owner_id = 999
        mock_appointment.status = "cancelled"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_select_handler
        await edit_select_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Termin nije dostupan za izmenu."
        )


class TestEditWhatMenu:
    @patch("src.handlers.edit.load_config")
    async def test_what_menu_shows_buttons(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_load.return_value.owner_id = 999
        mock_update_cb_owner.callback_query.data = "edit_what:1"
        mock_context.user_data["edit_appointment_id"] = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_what_handler
        await edit_what_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Šta želite da izmenite?" in args
        kb = mock_update_cb_owner.callback_query.edit_message_text.call_args[1]["reply_markup"]
        texts = [b[0].text for b in kb.inline_keyboard if b]
        assert "Datum/Vreme" in texts[0]
        assert any("Gotovo" in t for t in texts)


class TestEditChange:
    @patch("src.handlers.edit.load_config")
    async def test_change_service_shows_services(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_load.return_value.owner_id = 999
        mock_update_cb_owner.callback_query.data = "edit_svc:1"
        mock_context.user_data["edit_appointment_id"] = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.bot.services = [
            MagicMock(name="Šišanje", duration_minutes=30, price=15.0),
            MagicMock(name="Farbanje", duration_minutes=60, price=30.0),
        ]

        from src.handlers.edit import edit_change_handler
        await edit_change_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Šišanje" in args or "Izaberite" in args

    @patch("src.handlers.edit.load_config")
    async def test_change_service_pick(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_svc_pick:1:2"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {}
        mock_load.return_value.owner_id = 999

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.bot.services = [
            MagicMock(name="Šišanje", duration_minutes=30, price=15.0),
            MagicMock(name="Farbanje", duration_minutes=60, price=30.0, id=2),
        ]

        from src.handlers.edit import edit_pick_handler
        await edit_pick_handler(mock_update_cb_owner, mock_context)

        assert mock_context.user_data["edit_new_service_id"] == 2
        assert mock_context.user_data["edit_changes"]["service"] is True

    @patch("src.handlers.edit.load_config")
    async def test_change_date_shows_dates(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_date:1"
        mock_context.user_data["edit_appointment_id"] = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.owner_id = 999

        from src.handlers.edit import edit_change_handler
        await edit_change_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite novi datum" in args

    @patch("src.handlers.edit._get_working_hours")
    @patch("src.handlers.booking._get_overrides")
    @patch("src.handlers.booking._get_existing_slots")
    @patch("src.handlers.edit.load_config")
    async def test_date_pick_shows_slots(self, mock_load, mock_get_slots, mock_get_overrides, mock_wh, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_date_pick:1:2026-08-05"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_get_slots.return_value = [
            MagicMock(day=date(2026, 8, 5), start=time(10, 0), end=time(10, 30)),
            MagicMock(day=date(2026, 8, 5), start=time(11, 0), end=time(11, 30)),
        ]
        mock_get_overrides.return_value = []
        from src.services.scheduler import WorkingHours
        mock_wh.return_value = [WorkingHours(2, time(8, 0), time(20, 0))]
        mock_load.return_value.bot.services = [MagicMock(id=1, duration_minutes=30)]
        mock_load.return_value.bot.schedule = []
        mock_load.return_value.entity_id = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.owner_id = 999

        from src.handlers.edit import edit_pick_handler
        await edit_pick_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Dostupni termini" in args

    @patch("src.handlers.edit.load_config")
    async def test_slot_pick_saves_slot(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_slot_pick:1:10:00:00"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_new_service_id"] = 1
        mock_context.user_data["edit_changes"] = {}

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.owner_id = 999
        mock_load.return_value.bot.services = [
            MagicMock(name="Šišanje", duration_minutes=30, price=15.0, id=1),
        ]

        from src.handlers.edit import edit_pick_handler
        await edit_pick_handler(mock_update_cb_owner, mock_context)

        assert mock_context.user_data["edit_changes"]["date"] is True
        assert mock_context.user_data["edit_new_start_time"] is not None

    @patch("src.handlers.edit.load_config")
    async def test_employee_pick_saves_employee(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_emp_pick:1:3"
        mock_context.user_data["edit_changes"] = {}

        session = AsyncMock()
        session.__aenter__.return_value = session
        emp_result = MagicMock()
        emp_result.scalar_one_or_none.return_value = MagicMock(name="Ana")
        apt_result = MagicMock()
        apt_result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(side_effect=[emp_result, apt_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.owner_id = 999

        from src.handlers.edit import edit_pick_handler
        await edit_pick_handler(mock_update_cb_owner, mock_context)

        assert mock_context.user_data["edit_new_employee_id"] == 3
        assert mock_context.user_data["edit_changes"]["employee"] is True

    @patch("src.handlers.edit.load_config")
    async def test_employee_list_shows_employees(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_emp:1"

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = [
            MagicMock(id=1, name="Ana"),
            MagicMock(id=2, name="Marko"),
        ]
        # Two different session calls - first for appointment, second for employees
        session.execute = AsyncMock(side_effect=[result, emp_result, emp_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.owner_id = 999

        from src.handlers.edit import edit_change_handler
        await edit_change_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite novog zaposlenog" in args


class TestEditDone:
    @patch("src.handlers.edit.load_config")
    async def test_done_with_changes_prompts_reason(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_done:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {"date": True}
        mock_context.user_data["edit_new_date"] = date(2026, 8, 5)
        mock_context.user_data["edit_new_start_time"] = time(14, 0)
        mock_context.user_data["edit_new_end_time"] = time(14, 30)
        mock_context.user_data["edit_new_service_id"] = 1

        from src.handlers.edit import edit_done_handler
        await edit_done_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once()
        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "razlog izmene" in args

    @patch("src.handlers.edit.load_config")
    async def test_done_no_changes_shows_error(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_done:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {}

        from src.handlers.edit import edit_done_handler
        await edit_done_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Niste uneli nijednu izmenu."
        )


class TestEditSubmit:
    @patch("src.handlers.edit.load_config")
    async def test_submit_sends_notification_to_client(self, mock_load, mock_update_cb_owner, mock_context, mock_appointment):
        mock_update_cb_owner.callback_query.data = "edit_submit:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {"date": True, "employee": True}
        mock_context.user_data["edit_reason"] = "Ana je na bolovanju"
        mock_context.user_data["edit_new_date"] = date(2026, 8, 5)
        mock_context.user_data["edit_new_start_time"] = time(14, 0)
        mock_context.user_data["edit_new_end_time"] = time(14, 30)
        mock_context.user_data["edit_new_service_id"] = 1
        mock_context.user_data["edit_new_employee_id"] = 2

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        svc_result = MagicMock()
        svc_result.scalar_one_or_none.return_value = MagicMock(name="Šišanje")
        session.execute = AsyncMock(side_effect=[result, svc_result, result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot_data["_edit_proposals"] = {}
        mock_load.return_value.owner_id = 999

        from src.handlers.edit import edit_submit_handler
        await edit_submit_handler(mock_update_cb_owner, mock_context)

        assert 1 in mock_context.bot_data["_edit_proposals"]
        mock_context.bot.send_message.assert_called_once()

    @patch("src.handlers.edit.load_config")
    async def test_cancel_clears_state(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "edit_cancel:1"

        from src.handlers.edit import edit_cancel_handler
        await edit_cancel_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Izmena termina otkazana."
        )
