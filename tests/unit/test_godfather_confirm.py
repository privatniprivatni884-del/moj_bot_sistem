from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Chat, Message, Update, User
from telegram.ext import ContextTypes, ConversationHandler

from src.godfather.telegram.confirm import (
    CONFIRM_PROPAGATE,
    CONFIRM_TOGGLE,
    cmd_cancel,
    cmd_propagiraj_confirm,
    cmd_propagiraj_start,
    cmd_toggle_father_confirm,
    cmd_toggle_father_start,
)


@pytest.fixture
def mock_update():
    update = MagicMock(spec=Update)
    update.effective_user = MagicMock(spec=User)
    update.effective_user.id = 5718409587
    update.message = MagicMock(spec=Message)
    update.message.chat = MagicMock(spec=Chat)
    update.message.chat.id = 5718409587
    update.message.reply_text = AsyncMock()
    update.callback_query = None
    return update


@pytest.fixture
def mock_context():
    context = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
    context.application = MagicMock()
    context.application.bot_data = {"owner_id": 5718409587, "db_cfg": MagicMock()}
    context.args = []
    context.user_data = {}
    return context


def _session_fixture(execute_return=None, scalar_return=None):
    session = AsyncMock()
    if execute_return is not None:
        session.execute.return_value = execute_return
    if scalar_return is not None:
        session.scalar.return_value = scalar_return
    sm = AsyncMock()
    sm.__aenter__.return_value = session
    return sm


class TestCmdCancel:
    async def test_returns_end_and_replies(self, mock_update, mock_context):
        result = await cmd_cancel(mock_update, mock_context)

        assert result == ConversationHandler.END
        mock_update.message.reply_text.assert_awaited_once_with("Otkazano.")


class TestCmdToggleFatherStart:
    async def test_no_args_replies_usage(self, mock_update, mock_context):
        mock_context.args = []

        with patch("src.godfather.telegram.auth.require_owner"):
            result = await cmd_toggle_father_start(mock_update, mock_context)

        assert result == ConversationHandler.END
        mock_update.message.reply_text.assert_awaited_once()
        text = mock_update.message.reply_text.call_args[0][0]
        assert "Koristi:" in text and "toggle_father" in text

    async def test_with_args_stores_and_returns_confirm(self, mock_update, mock_context):
        mock_context.args = ["Father-42"]

        with patch("src.godfather.telegram.auth.require_owner"):
            result = await cmd_toggle_father_start(mock_update, mock_context)

        assert result == CONFIRM_TOGGLE
        assert mock_context.user_data["toggle_father_id"] == "Father-42"
        mock_update.message.reply_text.assert_awaited_once()
        text = mock_update.message.reply_text.call_args[0][0]
        assert "Father-42" in text


class TestCmdToggleFatherConfirm:
    async def test_da_toggles_status_and_returns_end(self, mock_update, mock_context):
        mock_update.message.text = "da"
        mock_context.user_data["toggle_father_id"] = "Father-42"

        father = MagicMock()
        father.is_active = True
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = father
        sm = _session_fixture(execute_return=result_mock)

        with patch(
            "src.godfather.telegram.confirm.get_sessionmaker",
            return_value=MagicMock(return_value=sm),
        ):
            result = await cmd_toggle_father_confirm(mock_update, mock_context)

        assert result == ConversationHandler.END
        assert father.is_active is False
        assert father.status == "inactive"
        sm.__aenter__.return_value.commit.assert_awaited_once()
        reply_text = mock_update.message.reply_text.call_args[0][0]
        assert "inactive" in reply_text

    async def test_ne_replies_otkazano_and_returns_end(self, mock_update, mock_context):
        mock_update.message.text = "ne"

        result = await cmd_toggle_father_confirm(mock_update, mock_context)

        assert result == ConversationHandler.END
        mock_update.message.reply_text.assert_awaited_once_with("Otkazano.")


class TestCmdPropagirajStart:
    async def test_no_args_replies_usage(self, mock_update, mock_context):
        mock_context.args = []

        with patch("src.godfather.telegram.auth.require_owner"):
            result = await cmd_propagiraj_start(mock_update, mock_context)

        assert result == ConversationHandler.END
        mock_update.message.reply_text.assert_awaited_once()
        text = mock_update.message.reply_text.call_args[0][0]
        assert "Koristi:" in text and "propagiraj" in text

    async def test_with_args_stores_and_returns_confirm(self, mock_update, mock_context):
        mock_context.args = ["profesor"]

        with patch("src.godfather.telegram.auth.require_owner"):
            result = await cmd_propagiraj_start(mock_update, mock_context)

        assert result == CONFIRM_PROPAGATE
        assert mock_context.user_data["propagiraj_template"] == "profesor"
        mock_update.message.reply_text.assert_awaited_once()
        text = mock_update.message.reply_text.call_args[0][0]
        assert "profesor" in text


class TestCmdPropagirajConfirm:
    async def test_da_success_replies_success(self, mock_update, mock_context):
        mock_update.message.text = "da"
        mock_context.user_data["propagiraj_template"] = "profesor"

        with patch(
            "src.godfather.telegram.confirm.propagate_template",
            AsyncMock(return_value={"success": True, "propagated_to": 3}),
        ):
            result = await cmd_propagiraj_confirm(mock_update, mock_context)

        assert result == ConversationHandler.END
        mock_update.message.reply_text.assert_awaited_once()
        reply_text = mock_update.message.reply_text.call_args[0][0]
        assert "profesor" in reply_text
        assert "3" in reply_text

    async def test_ne_replies_otkazano(self, mock_update, mock_context):
        mock_update.message.text = "ne"

        result = await cmd_propagiraj_confirm(mock_update, mock_context)

        assert result == ConversationHandler.END
        mock_update.message.reply_text.assert_awaited_once_with("Otkazano.")
