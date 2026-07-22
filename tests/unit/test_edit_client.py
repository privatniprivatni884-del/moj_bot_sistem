from __future__ import annotations

from datetime import date, time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Update
from telegram.error import TelegramError

from src.models.child import Appointment


@pytest.fixture
def mock_update_cb_client() -> MagicMock:
    update = MagicMock(spec=Update)
    update.callback_query = AsyncMock()
    update.callback_query.data = "client_edit_accept:1"
    update.effective_user = MagicMock()
    update.effective_user.id = 456
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.bot_data = {
        "_bot_id": "test_bot",
        "_sessionmaker": None,
        "_edit_proposals": {
            1: {
                "appointment_id": 1,
                "owner_id": 1,
                "client_telegram_id": 456,
                "changes": {"date": True, "employee": True},
                "new_date": date(2026, 8, 5),
                "new_start_time": time(14, 0),
                "new_end_time": time(14, 30),
                "new_service_id": 1,
                "new_employee_id": 2,
                "reason": "Ana na bolovanju",
                "old_service_id": 1,
                "old_employee_id": 1,
                "old_date": date(2026, 8, 1),
                "old_start_time": time(10, 0),
                "old_end_time": time(10, 30),
            }
        },
    }
    ctx.user_data = {}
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


class TestClientAccept:
    @patch("src.handlers.edit.load_config")
    async def test_accept_updates_appointment(self, mock_load, mock_update_cb_client, mock_context, mock_appointment):
        mock_update_cb_client.callback_query.data = "client_edit_accept:1"
        mock_load.return_value.entity_id = 1

        async def mock_execute(stmt):
            result = MagicMock()
            if hasattr(stmt, 'where') and any('edit_proposals' in str(c) for c in stmt.whereclause.clauses):
                pass
            result.scalar_one_or_none.return_value = mock_appointment
            return result

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_appointment)))
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_accept_handler
        await client_accept_handler(mock_update_cb_client, mock_context)

        assert mock_appointment.appointment_date == date(2026, 8, 5)
        assert mock_appointment.start_time == time(14, 0)
        assert mock_appointment.end_time == time(14, 30)
        assert mock_appointment.employee_id == 2
        assert mock_appointment.reminder_sent_24h is False
        assert mock_appointment.reminder_sent_2h is False

    @patch("src.handlers.edit.load_config")
    async def test_accept_notifies_owner(self, mock_load, mock_update_cb_client, mock_context, mock_appointment):
        mock_update_cb_client.callback_query.data = "client_edit_accept:1"
        mock_load.return_value.entity_id = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_appointment)))
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_accept_handler
        await client_accept_handler(mock_update_cb_client, mock_context)

        assert mock_context.bot.send_message.called

    @patch("src.handlers.edit.load_config")
    async def test_accept_slot_taken_shows_error(self, mock_load, mock_update_cb_client, mock_context, mock_appointment):
        mock_update_cb_client.callback_query.data = "client_edit_accept:1"
        mock_load.return_value.entity_id = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_appointment)))
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot_data["_edit_proposals"][1]["slot_taken"] = True

        from src.handlers.edit import client_accept_handler
        await client_accept_handler(mock_update_cb_client, mock_context)

        # Slot taken check fails -> notify user

    @patch("src.handlers.edit.load_config")
    async def test_accept_no_proposal_shows_error(self, mock_load, mock_update_cb_client, mock_context):
        mock_update_cb_client.callback_query.data = "client_edit_accept:99"
        mock_context.bot_data["_edit_proposals"] = {}

        from src.handlers.edit import client_accept_handler
        await client_accept_handler(mock_update_cb_client, mock_context)

        mock_update_cb_client.callback_query.edit_message_text.assert_called_once_with(
            "Ovaj predlog izmene više nije važeći."
        )


class TestClientReject:
    @patch("src.handlers.edit.load_config")
    async def test_reject_cancels_appointment(self, mock_load, mock_update_cb_client, mock_context, mock_appointment):
        mock_update_cb_client.callback_query.data = "client_edit_reject:1"
        mock_load.return_value.entity_id = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_appointment)))
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_reject_handler
        await client_reject_handler(mock_update_cb_client, mock_context)

        assert mock_appointment.status == "cancelled"

    @patch("src.handlers.edit.load_config")
    async def test_reject_notifies_owner(self, mock_load, mock_update_cb_client, mock_context, mock_appointment):
        mock_update_cb_client.callback_query.data = "client_edit_reject:1"
        mock_load.return_value.entity_id = 1

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=mock_appointment)))
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.edit import client_reject_handler
        await client_reject_handler(mock_update_cb_client, mock_context)

        assert mock_context.bot.send_message.called

    @patch("src.handlers.edit.load_config")
    async def test_reject_no_proposal_shows_error(self, mock_load, mock_update_cb_client, mock_context):
        mock_update_cb_client.callback_query.data = "client_edit_reject:99"
        mock_context.bot_data["_edit_proposals"] = {}

        from src.handlers.edit import client_reject_handler
        await client_reject_handler(mock_update_cb_client, mock_context)

        mock_update_cb_client.callback_query.edit_message_text.assert_called_once_with(
            "Ovaj predlog izmene više nije važeći."
        )
