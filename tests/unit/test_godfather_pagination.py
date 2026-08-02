from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Chat, Message, Update, User
from telegram.ext import ContextTypes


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


@pytest.fixture
def callback_update():
    update = MagicMock(spec=Update)
    update.effective_user = MagicMock(spec=User)
    update.effective_user.id = 5718409587
    update.callback_query = MagicMock()
    update.callback_query.answer = AsyncMock()
    update.callback_query.edit_message_text = AsyncMock()
    update.callback_query.data = None
    return update


def _session_fixture(execute_return=None, scalar_return=None):
    session = AsyncMock()
    if execute_return is not None:
        session.execute.return_value = execute_return
    if scalar_return is not None:
        session.scalar.return_value = scalar_return
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    cm.__aexit__.return_value = None
    sm = MagicMock(return_value=cm)
    return sm


class TestBuildPaginationKeyboard:
    async def test_single_page_returns_none(self):
        from src.godfather.telegram.pagination import _build_pagination_keyboard

        result = await _build_pagination_keyboard("fathers", 1, 1)
        assert result is None

    async def test_multiple_pages_returns_keyboard_with_buttons(self):
        from src.godfather.telegram.pagination import _build_pagination_keyboard

        result = await _build_pagination_keyboard("fathers", 2, 5)
        assert result is not None
        buttons = result.inline_keyboard[0]
        assert len(buttons) == 2
        assert buttons[0].callback_data == "fathers:1"
        assert buttons[1].callback_data == "fathers:3"

    async def test_first_page_has_only_next(self):
        from src.godfather.telegram.pagination import _build_pagination_keyboard

        result = await _build_pagination_keyboard("features", 1, 3)
        assert result is not None
        buttons = result.inline_keyboard[0]
        assert len(buttons) == 1
        assert buttons[0].callback_data == "features:2"

    async def test_last_page_has_only_prev(self):
        from src.godfather.telegram.pagination import _build_pagination_keyboard

        result = await _build_pagination_keyboard("features", 3, 3)
        assert result is not None
        buttons = result.inline_keyboard[0]
        assert len(buttons) == 1
        assert buttons[0].callback_data == "features:2"


class TestCmdFathers:
    async def test_default_page(self, mock_update, mock_context):
        from src.godfather.telegram.pagination import cmd_fathers

        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        sm = _session_fixture(execute_return=result, scalar_return=0)

        with (
            patch("src.godfather.telegram.pagination.require_owner"),
            patch("src.godfather.telegram.pagination.get_sessionmaker", return_value=sm),
            patch(
                "src.godfather.telegram.pagination.format_fathers_list", return_value="formatted"
            ),
        ):
            await cmd_fathers(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()
        call_kwargs = mock_update.message.reply_text.call_args
        assert call_kwargs[0][0] == "formatted"

    async def test_invalid_page_shows_error(self, mock_update, mock_context):
        from src.godfather.telegram.pagination import cmd_fathers

        mock_context.args = ["abc"]

        with patch("src.godfather.telegram.pagination.require_owner"):
            await cmd_fathers(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once_with("Neispravan broj stranice.")


class TestCmdFeatures:
    async def test_default_page(self, mock_update, mock_context):
        from src.godfather.telegram.pagination import cmd_features

        with (
            patch("src.godfather.telegram.pagination.require_owner"),
            patch(
                "src.godfather.telegram.pagination.get_pending_feature_requests",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.godfather.telegram.pagination.format_features",
                return_value="features formatted",
            ),
        ):
            await cmd_features(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()
        call_kwargs = mock_update.message.reply_text.call_args
        assert call_kwargs[0][0] == "features formatted"

    async def test_invalid_page_shows_error(self, mock_update, mock_context):
        from src.godfather.telegram.pagination import cmd_features

        mock_context.args = ["xyz"]

        with patch("src.godfather.telegram.pagination.require_owner"):
            await cmd_features(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once_with("Neispravan broj stranice.")


class TestPaginationCallback:
    async def test_fathers_page_2(self, callback_update, mock_context):
        from src.godfather.telegram.pagination import pagination_callback

        callback_update.callback_query.data = "fathers:2"

        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        sm = _session_fixture(execute_return=result, scalar_return=25)

        with (
            patch("src.godfather.telegram.pagination.require_owner"),
            patch("src.godfather.telegram.pagination.get_sessionmaker", return_value=sm),
            patch(
                "src.godfather.telegram.pagination.format_fathers_list",
                return_value="fathers page 2",
            ),
        ):
            await pagination_callback(callback_update, mock_context)

        callback_update.callback_query.answer.assert_awaited_once()
        callback_update.callback_query.edit_message_text.assert_awaited_once()
        call_kwargs = callback_update.callback_query.edit_message_text.call_args
        assert call_kwargs[0][0] == "fathers page 2"

    async def test_features_page_3(self, callback_update, mock_context):
        from src.godfather.telegram.pagination import pagination_callback

        callback_update.callback_query.data = "features:3"

        with (
            patch("src.godfather.telegram.pagination.require_owner"),
            patch(
                "src.godfather.telegram.pagination.get_pending_feature_requests",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.godfather.telegram.pagination.format_features", return_value="features page 3"
            ),
        ):
            await pagination_callback(callback_update, mock_context)

        callback_update.callback_query.answer.assert_awaited_once()
        callback_update.callback_query.edit_message_text.assert_awaited_once()
        call_kwargs = callback_update.callback_query.edit_message_text.call_args
        assert call_kwargs[0][0] == "features page 3"

    async def test_invalid_format_no_update(self, callback_update, mock_context):
        from src.godfather.telegram.pagination import pagination_callback

        callback_update.callback_query.data = "invalid_no_colon"

        with patch("src.godfather.telegram.pagination.require_owner"):
            await pagination_callback(callback_update, mock_context)

        callback_update.callback_query.answer.assert_awaited_once()
        callback_update.callback_query.edit_message_text.assert_not_awaited()

    async def test_none_data_no_update(self, callback_update, mock_context):
        from src.godfather.telegram.pagination import pagination_callback

        callback_update.callback_query.data = None

        with patch("src.godfather.telegram.pagination.require_owner"):
            await pagination_callback(callback_update, mock_context)

        callback_update.callback_query.answer.assert_awaited_once()
        callback_update.callback_query.edit_message_text.assert_not_awaited()

    async def test_non_numeric_page_no_update(self, callback_update, mock_context):
        from src.godfather.telegram.pagination import pagination_callback

        callback_update.callback_query.data = "fathers:abc"

        with patch("src.godfather.telegram.pagination.require_owner"):
            await pagination_callback(callback_update, mock_context)

        callback_update.callback_query.answer.assert_awaited_once()
        callback_update.callback_query.edit_message_text.assert_not_awaited()
