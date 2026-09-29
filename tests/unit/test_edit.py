from __future__ import annotations

from datetime import date, time, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Update

from src.models.child import Appointment, Employee, EmployeeService, Service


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
    apt.appointment_date = date.today() + timedelta(days=2)
    apt.start_time = time(10, 0)
    apt.end_time = time(10, 30)
    apt.status = "confirmed"
    apt.cancellation_code = "abc123"
    return apt


class TestEditSelect:
    @patch("src.handlers.edit.load_config")
    async def test_select_appointment_shows_what_menu(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_load.return_value.bot.owner_id = 999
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
        assert mock_context.user_data["edit_initiator"] == "owner"

    @patch("src.handlers.edit.load_config")
    async def test_select_cancelled_appointment_shows_error(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_load.return_value.bot.owner_id = 999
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
    async def test_what_menu_shows_buttons(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_load.return_value.bot.owner_id = 999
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
    async def test_change_service_shows_services(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_load.return_value.bot.owner_id = 999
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
    async def test_change_date_back_uses_back_emoji(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_date:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {}

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_change_handler

        await edit_change_handler(mock_update_cb_owner, mock_context)

        kb = mock_update_cb_owner.callback_query.edit_message_text.call_args[1][
            "reply_markup"
        ]
        labels = [b[0].text for b in kb.inline_keyboard if b]
        assert any(t.startswith("\u25c0\ufe0f") for t in labels)

    @patch("src.handlers.edit.load_config")
    async def test_change_service_pick(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_svc_pick:1:2"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {}
        mock_load.return_value.bot.owner_id = 999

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
    async def test_change_date_shows_dates(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_date:1"
        mock_context.user_data["edit_appointment_id"] = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_change_handler

        await edit_change_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite novi datum" in args

    @patch("src.handlers.edit._get_working_hours")
    @patch("src.handlers.booking._get_overrides")
    @patch("src.handlers.booking._get_existing_slots")
    @patch("src.handlers.edit.load_config")
    async def test_date_pick_shows_slots(
        self,
        mock_load,
        mock_get_slots,
        mock_get_overrides,
        mock_wh,
        mock_update_cb_owner,
        mock_context,
        mock_appointment,
    ):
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
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_pick_handler

        await edit_pick_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Dostupni termini" in args

    @patch("src.handlers.edit.load_config")
    async def test_slot_pick_saves_slot(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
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
        mock_load.return_value.bot.owner_id = 999
        mock_load.return_value.bot.services = [
            MagicMock(name="Šišanje", duration_minutes=30, price=15.0, id=1),
        ]

        from src.handlers.edit import edit_pick_handler

        await edit_pick_handler(mock_update_cb_owner, mock_context)

        assert mock_context.user_data["edit_changes"]["date"] is True
        assert mock_context.user_data["edit_new_start_time"] is not None

    @patch("src.handlers.edit.load_config")
    async def test_employee_pick_saves_employee(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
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
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_pick_handler

        await edit_pick_handler(mock_update_cb_owner, mock_context)

        assert mock_context.user_data["edit_new_employee_id"] == 3
        assert mock_context.user_data["edit_changes"]["employee"] is True

    @patch("src.handlers.edit.load_config")
    async def test_employee_list_shows_employees(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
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
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_change_handler

        await edit_change_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite novog zaposlenog" in args


class TestEditBackChain:
    @patch("src.handlers.edit.load_config")
    async def test_change_date_has_cancel(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_date:1"
        mock_context.user_data["edit_appointment_id"] = 1
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_change_handler

        await edit_change_handler(mock_update_cb_owner, mock_context)

        kb = mock_update_cb_owner.callback_query.edit_message_text.call_args[1][
            "reply_markup"
        ]
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert any(d.startswith("edit_cancel") for d in data)

    @patch("src.handlers.edit.load_config")
    async def test_change_service_has_cancel(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_svc:1"
        mock_context.user_data["edit_appointment_id"] = 1
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.bot.owner_id = 999
        mock_load.return_value.bot.services = [MagicMock(name="Šišanje", duration_minutes=30)]

        from src.handlers.edit import edit_change_handler

        await edit_change_handler(mock_update_cb_owner, mock_context)

        kb = mock_update_cb_owner.callback_query.edit_message_text.call_args[1][
            "reply_markup"
        ]
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert any(d.startswith("edit_cancel") for d in data)

    @patch("src.handlers.edit.load_config")
    async def test_change_employee_has_cancel(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_emp:1"
        mock_context.user_data["edit_appointment_id"] = 1
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = [MagicMock(id=1, name="Ana")]
        session.execute = AsyncMock(side_effect=[result, emp_result, emp_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_change_handler

        await edit_change_handler(mock_update_cb_owner, mock_context)

        kb = mock_update_cb_owner.callback_query.edit_message_text.call_args[1][
            "reply_markup"
        ]
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert any(d.startswith("edit_cancel") for d in data)

    @patch("src.handlers.edit._get_working_hours")
    @patch("src.handlers.booking._get_overrides")
    @patch("src.handlers.booking._get_existing_slots")
    @patch("src.handlers.edit.load_config")
    async def test_slot_picker_has_cancel(
        self,
        mock_load,
        mock_get_slots,
        mock_get_overrides,
        mock_wh,
        mock_update_cb_owner,
        mock_context,
        mock_appointment,
    ):
        mock_update_cb_owner.callback_query.data = "edit_date_pick:1:2026-08-05"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_get_slots.return_value = [
            MagicMock(day=date(2026, 8, 5), start=time(10, 0), end=time(10, 30)),
        ]
        mock_get_overrides.return_value = []
        from src.services.scheduler import WorkingHours

        mock_wh.return_value = [WorkingHours(2, time(8, 0), time(20, 0))]
        mock_load.return_value.bot.services = [MagicMock(id=1, duration_minutes=30)]
        mock_load.return_value.bot.schedule = []
        mock_load.return_value.bot.owner_id = 999

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_pick_handler

        await edit_pick_handler(mock_update_cb_owner, mock_context)

        kb = mock_update_cb_owner.callback_query.edit_message_text.call_args[1][
            "reply_markup"
        ]
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert any(d.startswith("edit_cancel") for d in data)


class TestEditDone:
    @patch("src.handlers.edit.load_config")
    async def test_done_with_changes_prompts_reason(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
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
    async def test_done_no_changes_shows_error(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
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
    async def test_submit_sends_notification_to_client(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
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
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_submit_handler

        await edit_submit_handler(mock_update_cb_owner, mock_context)

        assert 1 in mock_context.bot_data["_edit_proposals"]
        mock_context.bot.send_message.assert_called_once()
        send_kwargs = mock_context.bot.send_message.call_args[1]
        assert send_kwargs["chat_id"] == 456
        data = [
            btn.callback_data for row in send_kwargs["reply_markup"].inline_keyboard for btn in row
        ]
        assert "client_edit_accept:1" in data
        assert "client_edit_reject:1" in data
        assert mock_context.bot_data["_edit_proposals"][1]["initiator"] == "owner"

    @patch("src.handlers.edit.load_config")
    async def test_cancel_clears_state(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "edit_cancel:1"

        from src.handlers.edit import edit_cancel_handler

        await edit_cancel_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Izmena termina otkazana."
        )


class TestEditSelectEdgeCases:
    @patch("src.handlers.edit.load_config")
    async def test_select_auth_fail_owner_mismatch(
        self, mock_load, mock_update_cb_owner, mock_context
    ):
        mock_load.return_value.bot.owner_id = 888
        from src.handlers.edit import edit_select_handler

        await edit_select_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Nemate dozvolu za ovu akciju."
        )

    @patch("src.handlers.edit.load_config")
    async def test_select_no_sessionmaker(self, mock_load, mock_update_cb_owner, mock_context):
        mock_load.return_value.bot.owner_id = 999
        mock_context.bot_data["_sessionmaker"] = None

        from src.handlers.edit import edit_select_handler

        await edit_select_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.handlers.edit.load_config")
    async def test_select_past_date(self, mock_load, mock_update_cb_owner, mock_context):
        mock_load.return_value.bot.owner_id = 999
        past_apt = MagicMock(spec=Appointment)
        past_apt.id = 1
        past_apt.status = "confirmed"
        past_apt.appointment_date = date(2020, 1, 1)

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = past_apt
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_select_handler

        await edit_select_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Ne možete menjadi prošle termine."
        )

    @patch("src.handlers.edit.load_config")
    async def test_select_existing_proposal(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_load.return_value.bot.owner_id = 999
        from src.handlers.edit import BOT_DATA_PROPOSALS_KEY

        mock_context.bot_data[BOT_DATA_PROPOSALS_KEY] = {1: {"existing": "proposal"}}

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
            "Već postoji aktivni predlog izmene za ovaj termin. Sačekajte odgovor klijenta."
        )


class TestEditWhatEdgeCases:
    async def test_what_no_sessionmaker(self, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "edit_what:1"
        mock_context.bot_data["_sessionmaker"] = None

        from src.handlers.edit import edit_what_handler

        await edit_what_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_not_called()

    @patch("src.handlers.edit.load_config")
    async def test_what_no_appointment(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "edit_what:1"

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_what_handler

        await edit_what_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_not_called()


class TestEditChangeEdgeCases:
    async def test_change_no_sessionmaker(self, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "edit_date:1"
        mock_context.bot_data["_sessionmaker"] = None

        from src.handlers.edit import edit_change_handler

        await edit_change_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_not_called()

    @patch("src.handlers.edit.load_config")
    async def test_change_no_appointment(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "edit_date:1"

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_change_handler

        await edit_change_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_not_called()


class TestEditPickEdgeCases:
    @patch("src.handlers.edit.load_config")
    async def test_svc_pick_not_found_in_config(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_svc_pick:1:99"
        mock_context.user_data["edit_changes"] = {}
        mock_load.return_value.bot.services = [MagicMock(id=1, name="Šišanje")]
        mock_load.return_value.bot.owner_id = 999

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_pick_handler

        await edit_pick_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_any_call("Usluga promenjena.")

    @patch("src.handlers.edit._get_working_hours")
    @patch("src.handlers.booking._get_overrides")
    @patch("src.handlers.booking._get_existing_slots")
    @patch("src.handlers.edit.load_config")
    async def test_date_pick_no_slots(
        self,
        mock_load,
        mock_get_slots,
        mock_get_overrides,
        mock_wh,
        mock_update_cb_owner,
        mock_context,
        mock_appointment,
    ):
        mock_update_cb_owner.callback_query.data = "edit_date_pick:1:2026-08-05"
        mock_context.user_data["edit_new_service_id"] = 1
        mock_get_slots.return_value = []
        mock_get_overrides.return_value = []
        mock_wh.return_value = []
        mock_load.return_value.bot.services = [MagicMock(id=1, duration_minutes=30)]
        mock_load.return_value.bot.schedule = []
        mock_load.return_value.bot.owner_id = 999

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_pick_handler

        await edit_pick_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_any_call(
            "Nema slobodnih termina za izabrani datum.\nProbajte drugi datum."
        )

    @patch("src.handlers.edit._get_working_hours")
    @patch("src.handlers.booking._get_overrides")
    @patch("src.handlers.booking._get_existing_slots")
    @patch("src.handlers.booking._get_active_services")
    @patch("src.handlers.edit.load_config")
    async def test_date_pick_no_slots_help_off(
        self,
        mock_load,
        mock_active,
        mock_get_slots,
        mock_get_overrides,
        mock_wh,
        mock_update_cb_owner,
        mock_context,
        mock_appointment,
    ):
        mock_update_cb_owner.callback_query.data = "edit_date_pick:1:2026-08-05"
        mock_context.user_data["edit_new_service_id"] = 1
        mock_context.user_data["help_enabled"] = False
        mock_get_slots.return_value = []
        mock_get_overrides.return_value = []
        mock_wh.return_value = []
        mock_load.return_value.bot.services = [MagicMock(id=1, duration_minutes=30)]
        mock_load.return_value.bot.schedule = []
        mock_load.return_value.bot.owner_id = 999

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_pick_handler

        await edit_pick_handler(mock_update_cb_owner, mock_context)

        msg = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Nema slobodnih termina" in msg
        assert "drugi datum" not in msg.lower()

    async def test_emp_pick_no_sessionmaker(self, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "edit_emp_pick:1:3"
        mock_context.user_data["edit_changes"] = {}
        mock_context.bot_data["_sessionmaker"] = None

        from src.handlers.edit import edit_pick_handler

        await edit_pick_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_any_call(
            "Zaposleni promenjen."
        )
        assert mock_context.user_data["edit_new_employee_id"] == 3
        assert mock_context.user_data["edit_changes"]["employee"] is True


class TestGetWorkingHours:
    def test_get_working_hours_parses_times(self):
        cfg = MagicMock()
        cfg.bot.schedule = [
            MagicMock(day_of_week=0, start_time="09:00", end_time="17:00"),
            MagicMock(day_of_week=1, start_time="10:30", end_time="18:45"),
        ]

        from src.handlers.edit import _get_working_hours

        wh = _get_working_hours(cfg)

        assert len(wh) == 2
        assert wh[0].day_of_week == 0
        assert wh[0].start == time(9, 0)
        assert wh[0].end == time(17, 0)
        assert wh[1].day_of_week == 1
        assert wh[1].start == time(10, 30)
        assert wh[1].end == time(18, 45)


class TestEditReasonText:
    async def test_reason_not_awaiting_returns_early(self, mock_context):
        update = MagicMock(spec=Update)
        update.message = AsyncMock()
        update.message.text = "some reason"
        mock_context.user_data["edit_awaiting_reason"] = False

        from src.handlers.edit import edit_reason_text_handler

        await edit_reason_text_handler(update, mock_context)

        update.message.reply_text.assert_not_called()

    async def test_reason_empty_prompts_again(self, mock_context):
        from telegram.ext import ApplicationHandlerStop

        update = MagicMock(spec=Update)
        update.message = AsyncMock()
        update.message.text = "   "
        mock_context.user_data["edit_awaiting_reason"] = True


        from src.handlers.edit import edit_reason_text_handler

        with pytest.raises(ApplicationHandlerStop):
            await edit_reason_text_handler(update, mock_context)

        update.message.reply_text.assert_called_once_with(
            "Razlog ne mo\u017ee biti prazan. Molimo unesite razlog izmene:"
        )

    async def test_reason_no_database(self, mock_context):
        from telegram.ext import ApplicationHandlerStop

        update = MagicMock(spec=Update)
        update.message = AsyncMock()
        update.message.text = "valid reason"
        mock_context.user_data["edit_awaiting_reason"] = True
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {}
        mock_context.bot_data["_sessionmaker"] = None


        from src.handlers.edit import edit_reason_text_handler

        with pytest.raises(ApplicationHandlerStop):
            await edit_reason_text_handler(update, mock_context)

        update.message.reply_text.assert_called_once_with(
            "Gre\u0161ka: baza podataka nije dostupna."
        )

    @patch("src.handlers.edit.load_config")
    async def test_reason_no_appointment(self, mock_load, mock_context):
        from telegram.ext import ApplicationHandlerStop

        update = MagicMock(spec=Update)
        update.message = AsyncMock()
        update.message.text = "valid reason"
        mock_context.user_data["edit_awaiting_reason"] = True
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {}

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm


        from src.handlers.edit import edit_reason_text_handler

        with pytest.raises(ApplicationHandlerStop):
            await edit_reason_text_handler(update, mock_context)

        update.message.reply_text.assert_called_once_with("Termin nije prona\u0111en.")

    @patch("src.handlers.edit.load_config")
    async def test_reason_with_service_change(self, mock_load, mock_context, mock_appointment):
        from telegram.ext import ApplicationHandlerStop

        update = MagicMock(spec=Update)
        update.message = AsyncMock()
        update.message.text = "Promena usluge"
        mock_context.user_data["edit_awaiting_reason"] = True
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {"service": True, "date": True, "employee": True}
        mock_context.user_data["edit_new_service_id"] = 2
        mock_context.user_data["edit_new_date"] = date(2026, 8, 5)
        mock_context.user_data["edit_new_start_time"] = time(14, 0)
        mock_context.user_data["edit_new_end_time"] = time(14, 30)
        mock_context.user_data["edit_new_employee_id"] = 3

        session = AsyncMock()
        session.__aenter__.return_value = session

        apt_result = MagicMock()
        apt_result.scalar_one_or_none.return_value = mock_appointment

        current_svc_result = MagicMock()
        current_svc_result.scalar_one_or_none.return_value = MagicMock(spec=Service, name="Šišanje")

        new_svc_result = MagicMock()
        new_svc_result.scalar_one_or_none.return_value = MagicMock(spec=Service, name="Farbanje")

        new_emp_result = MagicMock()
        new_emp_result.scalar_one_or_none.return_value = MagicMock(spec=Employee, name="Milena")

        session.execute = AsyncMock(
            side_effect=[apt_result, current_svc_result, new_svc_result, new_emp_result]
        )
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm


        from src.handlers.edit import edit_reason_text_handler

        with pytest.raises(ApplicationHandlerStop):
            await edit_reason_text_handler(update, mock_context)

        update.message.reply_text.assert_called_once()
        args = update.message.reply_text.call_args[0][0]
        assert "Pregled izmene" in args
        assert "Farbanje" in args
        assert "Milena" in args
        assert "Promena usluge" in args
        assert "Po\u0161alji predlog klijentu?" in args
        assert not mock_context.user_data.get("edit_awaiting_reason")


class TestReviewKeyboard:
    def test_review_has_back_and_cancel(self):
        from src.handlers.edit.review import _review_keyboard

        kb = _review_keyboard(1)
        data = [btn.callback_data for row in kb.inline_keyboard for btn in row]
        assert "edit_what:1" in data
        assert "edit_cancel:1" in data
        assert data.index("edit_submit:1") < data.index("edit_what:1") < data.index(
            "edit_cancel:1"
        )


class TestEditSubmitEdgeCases:
    @patch("src.handlers.edit.load_config")
    async def test_submit_no_sessionmaker(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "edit_submit:1"
        mock_context.bot_data["_sessionmaker"] = None

        from src.handlers.edit import edit_submit_handler

        await edit_submit_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Gre\u0161ka: baza podataka nije dostupna."
        )

    @patch("src.handlers.edit.load_config")
    async def test_submit_no_appointment(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "edit_submit:1"

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_submit_handler

        await edit_submit_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Termin nije prona\u0111en."
        )

    @patch("src.handlers.edit.load_config")
    async def test_submit_with_service_name_in_proposal(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_submit:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {"service": True}
        mock_context.user_data["edit_reason"] = "bolovanje"
        mock_context.user_data["edit_new_service_id"] = 2

        session = AsyncMock()
        session.__aenter__.return_value = session
        apt_result = MagicMock()
        apt_result.scalar_one_or_none.return_value = mock_appointment
        svc_result = MagicMock()
        svc_result.scalar_one_or_none.return_value = MagicMock(spec=Service, name="Farbanje")
        session.execute = AsyncMock(side_effect=[apt_result, svc_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot_data["_edit_proposals"] = {}
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_submit_handler

        await edit_submit_handler(mock_update_cb_owner, mock_context)

        proposal = mock_context.bot_data["_edit_proposals"][1]
        assert proposal["new_service_id"] == 2
        mock_context.bot.send_message.assert_called_once()
        sent_text = mock_context.bot.send_message.call_args[1]["text"]
        assert "Farbanje" in sent_text

    @patch("src.handlers.edit.load_config")
    async def test_submit_send_failure(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_submit:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {"date": True}
        mock_context.user_data["edit_reason"] = "test"
        mock_context.user_data["edit_new_date"] = date(2026, 8, 5)
        mock_context.user_data["edit_new_start_time"] = time(14, 0)
        mock_context.user_data["edit_new_end_time"] = time(14, 30)

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot_data["_edit_proposals"] = {}
        mock_load.return_value.bot.owner_id = 999
        mock_context.bot.send_message = AsyncMock(side_effect=Exception("Network error"))

        from src.handlers.edit import edit_submit_handler

        await edit_submit_handler(mock_update_cb_owner, mock_context)

        assert 1 not in mock_context.bot_data["_edit_proposals"]
        mock_update_cb_owner.callback_query.edit_message_text.assert_called_with(
            "Gre\u0161ka: nije mogu\u0107e poslati obave\u0161tenje klijentu. Izmena poni\u0161tena."
        )


class TestClientAccept:
    @patch("src.handlers.edit.load_config")
    async def test_accept_no_proposal(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "client_edit_accept:1"
        mock_context.bot_data["_edit_proposals"] = {}

        from src.handlers.edit import client_accept_handler

        await client_accept_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Ovaj predlog izmene vi\u0161e nije va\u017ee\u0107i."
        )

    @patch("src.handlers.edit.load_config")
    async def test_accept_no_sessionmaker(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "client_edit_accept:1"
        mock_context.bot_data["_edit_proposals"] = {1: {"changes": {}}}
        mock_context.bot_data["_sessionmaker"] = None

        from src.handlers.edit import client_accept_handler

        await client_accept_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Gre\u0161ka: baza podataka nije dostupna."
        )

    @patch("src.handlers.edit.load_config")
    async def test_accept_appointment_gone(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "client_edit_accept:1"
        mock_context.bot_data["_edit_proposals"] = {1: {"changes": {}}}

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_accept_handler

        await client_accept_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Termin vi\u0161e nije dostupan."
        )
        assert 1 not in mock_context.bot_data["_edit_proposals"]

    @patch("src.handlers.edit.load_config")
    async def test_accept_past_date(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "client_edit_accept:1"
        mock_context.bot_data["_edit_proposals"] = {1: {"changes": {}}}

        past_apt = MagicMock(spec=Appointment)
        past_apt.id = 1
        past_apt.status = "confirmed"
        past_apt.appointment_date = date(2020, 1, 1)

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = past_apt
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_accept_handler

        await client_accept_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Na\u017ealost, termin je ve\u0107 pro\u0161ao."
        )
        assert 1 not in mock_context.bot_data["_edit_proposals"]

    @patch("src.handlers.edit.load_config")
    async def test_accept_svc_emp_mismatch(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "client_edit_accept:1"
        mock_context.bot_data["_edit_proposals"] = {
            1: {
                "changes": {"service": True, "employee": True},
                "new_service_id": 2,
                "new_employee_id": 3,
            }
        }

        session = AsyncMock()
        session.__aenter__.return_value = session

        apt_result = MagicMock()
        apt_result.scalar_one_or_none.return_value = mock_appointment

        emp_svc_result = MagicMock()
        emp_svc_result.scalar_one_or_none.return_value = None

        all_emp_svc_result = MagicMock()
        all_emp_svc_result.scalars.return_value.all.return_value = [MagicMock(spec=EmployeeService)]

        session.execute = AsyncMock(side_effect=[apt_result, emp_svc_result, all_emp_svc_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_accept_handler

        await client_accept_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Izabrani zaposleni ne pru\u017ea izabranu uslugu. "
            "Molimo kontaktirajte salon za dogovor."
        )
        assert 1 not in mock_context.bot_data["_edit_proposals"]

    @patch("src.handlers.booking._get_existing_slots")
    @patch("src.handlers.edit.load_config")
    async def test_accept_slot_taken(
        self,
        mock_load,
        mock_get_slots,
        mock_update_cb_owner,
        mock_context,
        mock_appointment,
    ):
        from src.services.scheduler import Slot

        mock_update_cb_owner.callback_query.data = "client_edit_accept:1"
        mock_context.bot_data["_edit_proposals"] = {
            1: {
                "changes": {"date": True},
                "new_date": None,
                "new_start_time": None,
                "new_end_time": None,
            }
        }

        mock_get_slots.return_value = [
            Slot(
                mock_appointment.appointment_date,
                mock_appointment.start_time,
                mock_appointment.end_time,
            )
        ]

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value.bot.owner_id = 999
        mock_load.return_value.bot.schedule = []
        mock_load.return_value.entity_id = 1

        from src.handlers.edit import client_accept_handler

        await client_accept_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Na\u017ealost, termin je ve\u0107 zauzet. "
            "Molimo vas da kontaktirate salon za dogovor oko novog termina."
        )
        assert 1 not in mock_context.bot_data["_edit_proposals"]

    @patch("src.handlers.edit.load_config")
    async def test_accept_applies_service_id_change(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "client_edit_accept:1"
        mock_context.bot_data["_edit_proposals"] = {
            1: {
                "changes": {"service": True},
                "new_service_id": 5,
                "new_employee_id": None,
                "new_date": None,
                "new_start_time": None,
                "new_end_time": None,
                "owner_telegram_id": 999,
            }
        }

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_accept_handler

        await client_accept_handler(mock_update_cb_owner, mock_context)

        assert mock_appointment.service_id == 5
        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "\u2705 Izmena termina prihva\u0107ena. Va\u0161 termin je a\u017euriran."
        )
        assert 1 not in mock_context.bot_data["_edit_proposals"]

    @patch("src.handlers.edit.load_config")
    async def test_accept_owner_notification_failure_is_recorded(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "client_edit_accept:1"
        mock_context.bot_data["_edit_proposals"] = {
            1: {
                "changes": {"service": True},
                "new_service_id": 5,
                "new_employee_id": None,
                "new_date": None,
                "new_start_time": None,
                "new_end_time": None,
                "owner_telegram_id": 999,
            }
        }
        mock_context.bot_data["_owner_db_id"] = 42
        mock_context.bot.send_message = AsyncMock(
            side_effect=RuntimeError("owner unavailable")
        )

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_accept_handler

        with patch(
            "src.handlers.edit.client.record_undelivered",
            new=AsyncMock(),
            create=True,
        ) as mock_record:
            await client_accept_handler(mock_update_cb_owner, mock_context)

        mock_record.assert_awaited_once()
        args = mock_record.await_args.args
        assert args[0] is sm
        assert args[1] == 42
        assert args[2] == "test_bot"
        assert "prihvatio izmenu" in args[3]


class TestClientReject:
    @patch("src.handlers.edit.load_config")
    async def test_reject_no_sessionmaker(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "client_edit_reject:1"
        mock_context.bot_data["_edit_proposals"] = {1: {"changes": {}, "owner_telegram_id": 999}}
        mock_context.bot_data["_sessionmaker"] = None

        from src.handlers.edit import client_reject_handler

        await client_reject_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Gre\u0161ka: baza podataka nije dostupna."
        )

    @patch("src.handlers.edit.load_config")
    async def test_reject_owner_notification_failure_is_recorded(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "client_edit_reject:1"
        mock_context.bot_data["_edit_proposals"] = {
            1: {"changes": {}, "owner_telegram_id": 999}
        }
        mock_context.bot_data["_owner_db_id"] = 42
        mock_context.bot.send_message = AsyncMock(
            side_effect=RuntimeError("owner unavailable")
        )

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_reject_handler

        with patch(
            "src.handlers.edit.client.record_undelivered",
            new=AsyncMock(),
            create=True,
        ) as mock_record:
            await client_reject_handler(mock_update_cb_owner, mock_context)

        mock_record.assert_awaited_once()
        args = mock_record.await_args.args
        assert args[0] is sm
        assert args[1] == 42
        assert args[2] == "test_bot"
        assert "otkazao termin" in args[3]


class TestClientEditRequest:
    def _ctx(self, mock_context, mock_appointment):
        mock_context.user_data = {}
        mock_context.bot_data["_edit_proposals"] = {}
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        mock_context.bot_data["_sessionmaker"] = MagicMock(return_value=session)

    @patch("src.handlers.edit.load_config")
    async def test_client_enters_edit_flow_for_own_appointment(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "client_edit:42"
        mock_update_cb_owner.effective_user.id = 456
        mock_appointment.id = 42
        mock_appointment.client_telegram_id = 456
        self._ctx(mock_context, mock_appointment)

        from src.handlers.edit.select import handle_client_edit_request

        with patch("src.handlers.edit.select._show_what_menu", new=AsyncMock()) as mock_menu:
            await handle_client_edit_request(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.answer.assert_awaited()
        mock_menu.assert_awaited_once()
        assert mock_context.user_data["edit_appointment_id"] == 42
        assert mock_context.user_data["edit_changes"] == {}
        assert mock_context.user_data["edit_initiator"] == "client"

    @patch("src.handlers.edit.load_config")
    async def test_client_cannot_edit_other_clients_appointment(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "client_edit:42"
        mock_update_cb_owner.effective_user.id = 123
        mock_appointment.id = 42
        mock_appointment.client_telegram_id = 456
        self._ctx(mock_context, mock_appointment)

        from src.handlers.edit.select import handle_client_edit_request

        await handle_client_edit_request(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Ovo nije va\u0161 termin."
        )
        assert "edit_appointment_id" not in mock_context.user_data

    @patch("src.handlers.edit.load_config")
    async def test_client_edit_no_sessionmaker(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "client_edit:1"
        mock_context.bot_data["_sessionmaker"] = None

        from src.handlers.edit.select import handle_client_edit_request

        await handle_client_edit_request(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Gre\u0161ka: baza podataka nije dostupna."
        )

    @patch("src.handlers.edit.load_config")
    async def test_client_edit_not_confirmed(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "client_edit:42"
        mock_update_cb_owner.effective_user.id = 456
        mock_appointment.id = 42
        mock_appointment.client_telegram_id = 456
        mock_appointment.status = "cancelled"
        self._ctx(mock_context, mock_appointment)

        from src.handlers.edit.select import handle_client_edit_request

        await handle_client_edit_request(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Termin nije dostupan za izmenu."
        )

    @patch("src.handlers.edit.load_config")
    async def test_client_edit_past_date(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "client_edit:42"
        mock_update_cb_owner.effective_user.id = 456
        past = MagicMock(spec=Appointment)
        past.id = 42
        past.client_telegram_id = 456
        past.status = "confirmed"
        past.appointment_date = date(2020, 1, 1)
        self._ctx(mock_context, past)

        from src.handlers.edit.select import handle_client_edit_request

        await handle_client_edit_request(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Ne mo\u017eete menjadi pro\u0161le termine."
        )

    @patch("src.handlers.edit.load_config")
    async def test_client_edit_existing_proposal(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "client_edit:42"
        mock_update_cb_owner.effective_user.id = 456
        mock_appointment.id = 42
        mock_appointment.client_telegram_id = 456
        self._ctx(mock_context, mock_appointment)
        mock_context.bot_data["_edit_proposals"] = {42: {"existing": "proposal"}}

        from src.handlers.edit.select import handle_client_edit_request

        await handle_client_edit_request(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Ve\u0107 postoji aktivni predlog izmene za ovaj termin. "
            "Sa\u010dekajte odgovor vlasnika."
        )


class TestClientInitiatedSubmit:
    def _setup_session(self, context, mock_appointment):
        session = AsyncMock()
        session.__aenter__.return_value = session
        apt_result = MagicMock()
        apt_result.scalar_one_or_none.return_value = mock_appointment
        svc_result = MagicMock()
        svc_result.scalar_one_or_none.return_value = SimpleNamespace(id=1, name="Šišanje")
        session.execute = AsyncMock(side_effect=[apt_result, svc_result])
        sm = MagicMock(return_value=session)
        context.bot_data["_sessionmaker"] = sm
        context.bot_data["_edit_proposals"] = {}

    @patch("src.handlers.edit.load_config")
    async def test_submit_sends_request_to_owner(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_submit:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {"date": True}
        mock_context.user_data["edit_reason"] = "Promenite mi termin"
        mock_context.user_data["edit_new_date"] = date(2026, 8, 5)
        mock_context.user_data["edit_new_start_time"] = time(14, 0)
        mock_context.user_data["edit_new_end_time"] = time(14, 30)
        mock_context.user_data["edit_new_service_id"] = 1
        mock_context.user_data["edit_new_employee_id"] = 1
        mock_context.user_data["edit_initiator"] = "client"
        self._setup_session(mock_context, mock_appointment)
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_submit_handler

        await edit_submit_handler(mock_update_cb_owner, mock_context)

        send_kwargs = mock_context.bot.send_message.call_args[1]
        assert send_kwargs["chat_id"] == 999
        data = [
            btn.callback_data for row in send_kwargs["reply_markup"].inline_keyboard for btn in row
        ]
        assert "owner_edit_accept:1" in data
        assert "owner_edit_reject:1" in data
        assert mock_context.bot_data["_edit_proposals"][1]["initiator"] == "client"
        assert "Klijent tra\u017ei promenu" in send_kwargs["text"]

    @patch("src.handlers.edit.load_config")
    async def test_owner_reject_button_uses_dedicated_label(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_submit:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {"date": True}
        mock_context.user_data["edit_reason"] = "Promenite mi termin"
        mock_context.user_data["edit_new_date"] = date(2026, 8, 5)
        mock_context.user_data["edit_new_start_time"] = time(14, 0)
        mock_context.user_data["edit_new_end_time"] = time(14, 30)
        mock_context.user_data["edit_initiator"] = "client"
        self._setup_session(mock_context, mock_appointment)
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_submit_handler

        await edit_submit_handler(mock_update_cb_owner, mock_context)

        send_kwargs = mock_context.bot.send_message.call_args[1]
        labels = {
            btn.callback_data: btn.text
            for row in send_kwargs["reply_markup"].inline_keyboard
            for btn in row
        }
        assert labels["owner_edit_reject:1"] == "❌ Odbij"
        assert labels["owner_edit_accept:1"] == "✅ Prihvati"

    @patch("src.handlers.edit.load_config")
    async def test_submit_owner_message_includes_old_and_new(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "edit_submit:1"
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {"date": True}
        mock_context.user_data["edit_reason"] = "Promenite mi termin"
        mock_context.user_data["edit_new_date"] = date(2026, 8, 5)
        mock_context.user_data["edit_new_start_time"] = time(14, 0)
        mock_context.user_data["edit_new_end_time"] = time(14, 30)
        mock_context.user_data["edit_initiator"] = "client"
        self._setup_session(mock_context, mock_appointment)
        mock_load.return_value.bot.owner_id = 999

        from src.handlers.edit import edit_submit_handler

        await edit_submit_handler(mock_update_cb_owner, mock_context)

        text = mock_context.bot.send_message.call_args[1]["text"]
        assert "Staro:" in text
        assert "Novo:" in text
        assert mock_appointment.appointment_date.strftime("%d.%m.%Y") in text
        assert "10:00" in text
        assert "Šišanje" in text
        assert "05.08.2026" in text
        assert "14:00 - 14:30" in text


class TestOwnerEditDecision:
    def _proposal(self):
        return {
            "changes": {"date": True},
            "new_date": date(2026, 8, 5),
            "new_start_time": time(14, 0),
            "new_end_time": time(14, 30),
            "new_service_id": None,
            "new_employee_id": None,
            "client_telegram_id": 456,
            "owner_telegram_id": 999,
            "initiator": "client",
        }

    @patch("src.handlers.edit.load_config")
    async def test_owner_accept_applies_and_notifies_client(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "owner_edit_accept:1"
        mock_load.return_value.bot.owner_id = 999
        mock_context.bot_data["_edit_proposals"] = {1: self._proposal()}

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import owner_accept_handler

        await owner_accept_handler(mock_update_cb_owner, mock_context)

        assert mock_appointment.appointment_date == date(2026, 8, 5)
        assert mock_appointment.start_time == time(14, 0)
        assert mock_appointment.reminder_sent_24h is False
        send_kwargs = mock_context.bot.send_message.call_args[1]
        assert send_kwargs["chat_id"] == 456
        assert 1 not in mock_context.bot_data["_edit_proposals"]

    @patch("src.handlers.edit.load_config")
    async def test_owner_reject_notifies_client_and_keeps_appointment(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "owner_edit_reject:1"
        mock_load.return_value.bot.owner_id = 999
        mock_context.bot_data["_edit_proposals"] = {1: self._proposal()}

        from src.handlers.edit import owner_reject_handler

        await owner_reject_handler(mock_update_cb_owner, mock_context)

        send_kwargs = mock_context.bot.send_message.call_args[1]
        assert send_kwargs["chat_id"] == 456
        assert mock_appointment.status == "confirmed"
        assert 1 not in mock_context.bot_data["_edit_proposals"]

    @patch("src.handlers.edit.load_config")
    async def test_owner_accept_no_proposal(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "owner_edit_accept:1"
        mock_context.bot_data["_edit_proposals"] = {}

        from src.handlers.edit import owner_accept_handler

        await owner_accept_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Ovaj predlog izmene vi\u0161e nije va\u017ee\u0107i."
        )

    @patch("src.handlers.edit.load_config")
    async def test_owner_accept_no_sessionmaker(
        self, mock_load, mock_update_cb_owner, mock_context
    ):
        mock_update_cb_owner.callback_query.data = "owner_edit_accept:1"
        mock_context.bot_data["_edit_proposals"] = {1: self._proposal()}
        mock_context.bot_data["_sessionmaker"] = None

        from src.handlers.edit import owner_accept_handler

        await owner_accept_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Gre\u0161ka: baza podataka nije dostupna."
        )

    @patch("src.handlers.edit.load_config")
    async def test_owner_accept_denies_non_owner(
        self, mock_load, mock_update_cb_owner, mock_context, mock_appointment
    ):
        mock_update_cb_owner.callback_query.data = "owner_edit_accept:1"
        mock_update_cb_owner.effective_user.id = 555
        mock_load.return_value.bot.owner_id = 999
        mock_context.bot_data["_edit_proposals"] = {1: self._proposal()}
        mock_context.bot_data["_sessionmaker"] = None
        original_date = mock_appointment.appointment_date

        from src.handlers.edit import owner_accept_handler

        await owner_accept_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Nedovoljne privilegije."
        )
        assert mock_appointment.appointment_date == original_date

    @patch("src.handlers.edit.load_config")
    async def test_owner_reject_denies_non_owner(
        self, mock_load, mock_update_cb_owner, mock_context
    ):
        mock_update_cb_owner.callback_query.data = "owner_edit_reject:1"
        mock_update_cb_owner.effective_user.id = 555
        mock_load.return_value.bot.owner_id = 999
        mock_context.bot_data["_edit_proposals"] = {1: self._proposal()}

        from src.handlers.edit import owner_reject_handler

        await owner_reject_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Nedovoljne privilegije."
        )
        mock_context.bot.send_message.assert_not_awaited()

    @patch("src.handlers.edit.load_config")
    async def test_owner_reject_no_proposal(self, mock_load, mock_update_cb_owner, mock_context):
        mock_update_cb_owner.callback_query.data = "owner_edit_reject:1"
        mock_context.bot_data["_edit_proposals"] = {}

        from src.handlers.edit import owner_reject_handler

        await owner_reject_handler(mock_update_cb_owner, mock_context)

        mock_update_cb_owner.callback_query.edit_message_text.assert_called_once_with(
            "Ovaj predlog izmene vi\u0161e nije va\u017ee\u0107i."
        )


class TestClientEditReviewPrompt:
    @patch("src.handlers.edit.load_config")
    async def test_review_prompts_owner_when_client_initiated(
        self, mock_load, mock_context, mock_appointment
    ):
        from telegram.ext import ApplicationHandlerStop

        update = MagicMock(spec=Update)
        update.message = AsyncMock()
        update.message.text = "Promena termina"
        mock_context.user_data["edit_awaiting_reason"] = True
        mock_context.user_data["edit_appointment_id"] = 1
        mock_context.user_data["edit_changes"] = {"date": True}
        mock_context.user_data["edit_initiator"] = "client"
        mock_context.user_data["edit_new_date"] = date(2026, 8, 5)
        mock_context.user_data["edit_new_start_time"] = time(14, 0)
        mock_context.user_data["edit_new_end_time"] = time(14, 30)

        session = AsyncMock()
        session.__aenter__.return_value = session
        apt_result = MagicMock()
        apt_result.scalar_one_or_none.return_value = mock_appointment
        svc_result = MagicMock()
        svc_result.scalar_one_or_none.return_value = MagicMock(spec=Service, name="Šišanje")
        session.execute = AsyncMock(side_effect=[apt_result, svc_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm


        from src.handlers.edit import edit_reason_text_handler

        with pytest.raises(ApplicationHandlerStop):
            await edit_reason_text_handler(update, mock_context)

        args = update.message.reply_text.call_args[0][0]
        assert "Po\u0161alji zahtev vlasniku?" in args
        assert "Po\u0161alji predlog klijentu?" not in args


class TestEditDatePickUsesDbServices:
    @patch("src.handlers.edit._get_working_hours")
    @patch("src.handlers.booking._get_overrides")
    @patch("src.handlers.booking._get_existing_slots")
    @patch("src.handlers.booking._get_active_services")
    @patch("src.handlers.edit.load_config")
    async def test_date_pick_resolves_duration_from_db_service(
        self,
        mock_load,
        mock_active,
        mock_get_slots,
        mock_get_overrides,
        mock_wh,
        mock_update_cb_owner,
        mock_context,
        mock_appointment,
    ):
        # Config services (ServiceItem) have NO .id — this was the bug:
        # the handler used to iterate cfg.bot.services and read s.id.
        mock_load.return_value.bot.services = [
            SimpleNamespace(name="Šišanje", duration_minutes=30, price=15.0),
            SimpleNamespace(name="Farbanje", duration_minutes=60, price=30.0),
        ]
        mock_load.return_value.bot.schedule = []
        mock_load.return_value.bot.owner_id = 999

        # DB services carry the real .id used by appointments.
        mock_active.return_value = [
            SimpleNamespace(id=2, name="Farbanje", duration_minutes=60),
        ]

        mock_update_cb_owner.callback_query.data = "edit_date_pick:1:2026-08-05"
        mock_get_slots.return_value = [
            MagicMock(day=date(2026, 8, 5), start=time(10, 0), end=time(10, 30)),
            MagicMock(day=date(2026, 8, 5), start=time(11, 0), end=time(11, 30)),
        ]
        mock_get_overrides.return_value = []
        from src.services.scheduler import WorkingHours

        mock_wh.return_value = [WorkingHours(2, time(8, 0), time(20, 0))]

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_pick_handler

        await edit_pick_handler(mock_update_cb_owner, mock_context)

        args = mock_update_cb_owner.callback_query.edit_message_text.call_args[0][0]
        assert "Dostupni termini" in args

    @patch("src.handlers.edit._get_working_hours")
    @patch("src.handlers.booking._get_overrides")
    @patch("src.handlers.booking._get_existing_slots")
    @patch("src.handlers.booking._get_active_services")
    @patch("src.handlers.edit.load_config")
    async def test_slot_pick_resolves_duration_from_db_service(
        self,
        mock_load,
        mock_active,
        mock_get_slots,
        mock_get_overrides,
        mock_wh,
        mock_update_cb_owner,
        mock_context,
        mock_appointment,
    ):
        mock_load.return_value.bot.services = [
            SimpleNamespace(name="Šišanje", duration_minutes=30, price=15.0),
        ]
        mock_load.return_value.bot.owner_id = 999
        mock_active.return_value = [
            SimpleNamespace(id=1, name="Šišanje", duration_minutes=30),
        ]

        mock_update_cb_owner.callback_query.data = "edit_slot_pick:1:10:00:00"
        mock_context.user_data["edit_new_service_id"] = 1
        mock_context.user_data["edit_changes"] = {}

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = mock_appointment
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import edit_pick_handler

        await edit_pick_handler(mock_update_cb_owner, mock_context)

        assert mock_context.user_data["edit_changes"]["date"] is True
        assert mock_context.user_data["edit_new_start_time"] == time(10, 0)
        assert mock_context.user_data["edit_new_end_time"] == time(10, 30)
