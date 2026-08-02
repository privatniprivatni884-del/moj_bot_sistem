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


def _session_fixture(execute_return=None, scalar_return=None):
    session = AsyncMock()
    if execute_return is not None:
        session.execute.return_value = execute_return
    if scalar_return is not None:
        session.scalar.return_value = scalar_return
    sm = AsyncMock()
    sm.__aenter__.return_value = session
    return sm


class TestCmdStart:
    async def test_sends_welcome_message(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_start

        await cmd_start(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()
        text = mock_update.message.reply_text.call_args[0][0]
        assert "/dashboard" in text


class TestCmdDashboard:
    async def test_sends_dashboard_stats(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_dashboard

        summary = {
            "total_fathers": 5,
            "active_fathers": 3,
            "total_appointments": 100,
            "total_revenue": 500000.0,
            "total_clients": 200,
            "total_reports": 10,
        }
        sm = _session_fixture(scalar_return=0)

        with (
            patch(
                "src.godfather.telegram.handlers.get_system_report_summary",
                AsyncMock(return_value=summary),
            ),
            patch(
                "src.godfather.telegram.handlers.get_pending_feature_requests",
                AsyncMock(return_value=[]),
            ),
            patch(
                "src.godfather.telegram.handlers.get_sessionmaker",
                return_value=MagicMock(return_value=sm),
            ),
        ):
            await cmd_dashboard(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()


class TestCmdFather:
    async def test_shows_error_when_no_args(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_father

        await cmd_father(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once_with("Koristi: /father <id>")

    async def test_shows_not_found(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_father

        mock_context.args = ["Father-99"]
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        sm = _session_fixture(execute_return=result)

        with patch(
            "src.godfather.telegram.handlers.get_sessionmaker",
            return_value=MagicMock(return_value=sm),
        ):
            await cmd_father(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()
        text = mock_update.message.reply_text.call_args[0][0]
        assert "nije pronadjen" in text


class TestCmdReports:
    async def test_sends_reports_with_default_days(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_reports

        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        sm = _session_fixture(execute_return=result)

        with patch(
            "src.godfather.telegram.handlers.get_sessionmaker",
            return_value=MagicMock(return_value=sm),
        ):
            await cmd_reports(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()

    async def test_shows_error_on_invalid_days(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_reports

        mock_context.args = ["abc"]
        await cmd_reports(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once_with(
            "Neispravan broj dana. Koristi: /reports <broj>"
        )


class TestCmdAnalytics:
    async def test_sends_analytics_with_default_days(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_analytics

        with patch(
            "src.godfather.telegram.handlers.get_system_report_summary",
            AsyncMock(
                return_value={
                    "period_days": 30,
                    "total_reports": 0,
                    "total_appointments": 0,
                    "total_revenue": 0.0,
                    "total_clients": 0,
                    "active_fathers": 0,
                    "total_fathers": 0,
                }
            ),
        ):
            await cmd_analytics(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()

    async def test_shows_error_on_invalid_days(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_analytics

        mock_context.args = ["abc"]
        await cmd_analytics(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once_with(
            "Neispravan broj dana. Koristi: /analytics <broj>"
        )


class TestCmdTemplates:
    async def test_sends_template_list(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_templates

        with patch("src.godfather.telegram.handlers.get_template_list", AsyncMock(return_value=[])):
            await cmd_templates(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()


class TestCmdTemplate:
    async def test_shows_error_when_no_name(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_template

        await cmd_template(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once_with("Koristi: /template <ime>")

    async def test_shows_not_found(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_template

        mock_context.args = ["nonexistent"]

        with patch(
            "src.godfather.telegram.handlers.get_template_detail", AsyncMock(return_value=None)
        ):
            await cmd_template(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()
        text = mock_update.message.reply_text.call_args[0][0]
        assert "nije pronadjen" in text


class TestCmdAlert:
    async def test_says_no_silent_fathers(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_alert

        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        sm = _session_fixture(execute_return=result)

        with patch(
            "src.godfather.telegram.handlers.get_sessionmaker",
            return_value=MagicMock(return_value=sm),
        ):
            await cmd_alert(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()
        text = mock_update.message.reply_text.call_args[0][0]
        assert "Nema silent" in text


class TestRegisterHandlers:
    async def test_registers_all_command_handlers(self):
        from src.godfather.telegram import register_handlers

        app = MagicMock()
        app.add_handler = MagicMock()
        register_handlers(app)

        assert app.add_handler.call_count >= 10
