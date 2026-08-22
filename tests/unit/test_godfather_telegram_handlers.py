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

    def _rows(self, count: int) -> list:
        rows = []
        for i in range(count):
            row = MagicMock()
            row.report_date = f"2026-08-{i % 28 + 1:02d} 10:00"
            row.father_id = f"father-{i}"
            row.total_bots = 3
            row.active_bots = 2
            row.total_revenue = 15000
            row.total_clients = 8
            rows.append(row)
        return rows

    def _session_with_rows(self, rows):
        result = MagicMock()
        result.scalars.return_value.all.return_value = rows
        return _session_fixture(execute_return=result)

    async def test_csv_flag_sends_document(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_reports

        sm = self._session_with_rows([])

        with (
            patch(
                "src.godfather.telegram.handlers.send_reports_csv", AsyncMock()
            ) as mock_send,
            patch(
                "src.godfather.telegram.handlers.get_sessionmaker",
                return_value=MagicMock(return_value=sm),
            ),
        ):
            mock_context.args = ["csv"]
            await cmd_reports(mock_update, mock_context)

        mock_send.assert_awaited_once()
        assert mock_send.await_args.args[2] == 30

    async def test_csv_flag_passes_days_and_update(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_reports

        mock_context.args = ["14", "csv"]
        sm = self._session_with_rows([])

        with (
            patch(
                "src.godfather.telegram.handlers.send_reports_csv", AsyncMock()
            ) as mock_send,
            patch(
                "src.godfather.telegram.handlers.get_sessionmaker",
                return_value=MagicMock(return_value=sm),
            ),
        ):
            await cmd_reports(mock_update, mock_context)

        assert mock_send.await_args.args[2] == 14

    async def test_extra_args_show_error(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_reports

        mock_context.args = ["7", "30"]
        await cmd_reports(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once_with(
            "Neispravan broj dana. Koristi: /reports <broj>"
        )

    async def test_over_20_rows_adds_csv_button(self, mock_update, mock_context):
        from telegram import InlineKeyboardButton

        from src.godfather.telegram.handlers import cmd_reports

        sm = self._session_with_rows(self._rows(25))

        with patch(
            "src.godfather.telegram.handlers.get_sessionmaker",
            return_value=MagicMock(return_value=sm),
        ):
            await cmd_reports(mock_update, mock_context)

        kwargs = mock_update.message.reply_text.call_args[1]
        markup = kwargs.get("reply_markup")
        assert markup is not None
        btn = markup.inline_keyboard[0][0]
        assert isinstance(btn, InlineKeyboardButton)
        assert btn.callback_data == "rep_csv:30"
        assert btn.text == "\U0001f4c4 Preuzmi CSV"

    async def test_under_20_rows_no_button(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cmd_reports

        sm = self._session_with_rows(self._rows(5))

        with patch(
            "src.godfather.telegram.handlers.get_sessionmaker",
            return_value=MagicMock(return_value=sm),
        ):
            await cmd_reports(mock_update, mock_context)

        kwargs = mock_update.message.reply_text.call_args[1]
        assert kwargs.get("reply_markup") is None

    async def test_cb_reports_csv_sends_document(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cb_reports_csv

        mock_update.callback_query = MagicMock()
        mock_update.callback_query.data = "rep_csv:7"
        mock_update.callback_query.answer = AsyncMock()

        with patch(
            "src.godfather.telegram.handlers.send_reports_csv", AsyncMock()
        ) as mock_send:
            await cb_reports_csv(mock_update, mock_context)

        mock_update.callback_query.answer.assert_awaited_once()
        mock_send.assert_awaited_once()
        assert mock_send.await_args.args[2] == 7

    async def test_cb_reports_csv_bad_data_ignored(self, mock_update, mock_context):
        from src.godfather.telegram.handlers import cb_reports_csv

        mock_update.callback_query = MagicMock()
        mock_update.callback_query.data = "rep_csv:abc"
        mock_update.callback_query.answer = AsyncMock()

        with patch(
            "src.godfather.telegram.handlers.send_reports_csv", AsyncMock()
        ) as mock_send:
            await cb_reports_csv(mock_update, mock_context)

        mock_send.assert_not_awaited()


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
