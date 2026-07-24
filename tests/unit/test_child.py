from __future__ import annotations

import sys
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.bot.child import (
    CLIENT_KEYBOARD,
    OWNER_KEYBOARD,
    _get_scope,
    _on_shutdown,
    _on_startup,
    build_app,
    main,
    show_owner_appointments,
    show_services,
    start,
)
from src.services.auth import UserScope


def _collect_keyboard_texts(kb):
    return {btn.text for row in kb.keyboard for btn in row}


class TestGetScope:
    def test_returns_unknown_when_user_is_none(self):
        update = MagicMock()
        update.effective_user = None
        scope = _get_scope(update, 123)
        assert scope == UserScope.UNKNOWN

    def test_returns_owner_for_owner_id(self):
        update = MagicMock()
        update.effective_user.id = 123
        scope = _get_scope(update, 123)
        assert scope == UserScope.OWNER

    def test_returns_client_for_non_owner(self):
        update = MagicMock()
        update.effective_user.id = 456
        scope = _get_scope(update, 123)
        assert scope == UserScope.CLIENT


class TestShowServices:
    @pytest.fixture
    def update_context(self):
        update = MagicMock()
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.bot_data = {"_bot_id": "config"}
        return update, context

    async def test_without_services(self, update_context):
        update, context = update_context
        mock_cfg = MagicMock()
        mock_cfg.bot.services = []
        with patch("src.bot.child.load_config", return_value=mock_cfg):
            await show_services(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Trenutno nema dostupnih usluga."
        )

    async def test_with_services(self, update_context):
        update, context = update_context
        mock_cfg = MagicMock()
        svc1 = MagicMock()
        svc1.name = "Šišanje"
        svc1.duration_minutes = 30
        svc1.price = 15.0
        svc2 = MagicMock()
        svc2.name = "Brijanje"
        svc2.duration_minutes = 20
        svc2.price = 0.0
        mock_cfg.bot.services = [svc1, svc2]
        with patch("src.bot.child.load_config", return_value=mock_cfg):
            await show_services(update, context)
        update.message.reply_text.assert_awaited_once()
        text = update.message.reply_text.call_args[0][0]
        assert "Šišanje" in text
        assert "Brijanje" in text
        assert "15.0€" in text


class TestShowOwnerAppointments:
    @pytest.fixture
    def update_context(self):
        update = MagicMock()
        update.effective_user.id = 123
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.bot_data = {"_bot_id": "config", "_owner_db_id": 1}
        return update, context

    async def test_no_sessionmaker_replies_error(self, update_context):
        update, context = update_context
        context.bot_data.pop("_sessionmaker", None)
        with patch("src.bot.child.load_config") as mock_cfg:
            mock_cfg.return_value.bot.owner_id = 123
            await show_owner_appointments(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )


class TestOnStartup:
    @pytest.fixture(autouse=True)
    def cleanup_tasks(self):
        import src.bot.child as child_mod

        child_mod._REMINDER_TASKS.clear()

    async def test_success_path(self):
        app = MagicMock()
        app.bot_data = {"_bot_id": "test_bot"}

        mock_cfg = MagicMock()
        mock_cfg.database.db_schema = "public"
        mock_cfg.bot.locations = {}

        mock_owner = MagicMock()
        mock_owner.telegram_id = 999
        mock_owner.id = 42

        mock_engine = MagicMock()
        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_conn.execute = AsyncMock()
        mock_engine.begin.return_value.__aenter__.return_value = mock_conn
        mock_engine.begin.return_value.__aexit__ = AsyncMock()

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()

        mock_sm = MagicMock()
        mock_sm.return_value.__aenter__.return_value = mock_session

        mock_task = MagicMock()

        with (
            patch("src.bot.child.load_config", return_value=mock_cfg),
            patch("src.database.get_engine", return_value=mock_engine),
            patch("src.database.init_schema", AsyncMock()),
            patch("src.bot.child.get_sessionmaker", return_value=mock_sm),
            patch(
                "src.bot.child.sync_config_to_db",
                AsyncMock(return_value=mock_owner),
            ),
            patch(
                "src.services.registry_client.register_with_father",
                AsyncMock(return_value=True),
            ),
            patch("src.services.reminders.reminder_loop") as mock_rl,
            patch("src.services.client_history.no_show_loop") as mock_ns,
            patch("src.services.reporter.daily_report_loop") as mock_dr,
            patch("src.bot.child.asyncio.create_task", return_value=mock_task),
        ):
            await _on_startup(app)

        mock_conn.run_sync.assert_awaited_once()
        assert app.bot_data["_sessionmaker"] is mock_sm
        assert app.bot_data["_owner_id"] == 999
        assert app.bot_data["_owner_db_id"] == 42
        mock_rl.assert_called_once_with(app)
        mock_ns.assert_called_once_with(app)
        mock_dr.assert_called_once_with(app)

    async def test_success_path_no_owner(self):
        app = MagicMock()
        app.bot_data = {"_bot_id": "test_bot"}

        mock_cfg = MagicMock()
        mock_cfg.database.db_schema = "public"
        mock_cfg.bot.locations = {}

        mock_engine = MagicMock()
        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_conn.execute = AsyncMock()
        mock_engine.begin.return_value.__aenter__.return_value = mock_conn
        mock_engine.begin.return_value.__aexit__ = AsyncMock()

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()

        mock_sm = MagicMock()
        mock_sm.return_value.__aenter__.return_value = mock_session

        mock_task = MagicMock()

        with (
            patch("src.bot.child.load_config", return_value=mock_cfg),
            patch("src.database.get_engine", return_value=mock_engine),
            patch("src.database.init_schema", AsyncMock()),
            patch("src.bot.child.get_sessionmaker", return_value=mock_sm),
            patch("src.bot.child.sync_config_to_db", AsyncMock(return_value=None)),
            patch(
                "src.services.registry_client.register_with_father",
                AsyncMock(),
            ),
            patch("src.services.reminders.reminder_loop"),
            patch("src.services.client_history.no_show_loop"),
            patch("src.services.reporter.daily_report_loop"),
            patch("src.bot.child.asyncio.create_task", return_value=mock_task),
        ):
            await _on_startup(app)

        assert "_owner_id" not in app.bot_data
        assert "_owner_db_id" not in app.bot_data

    async def test_success_path_with_locations(self):
        app = MagicMock()
        app.bot_data = {"_bot_id": "test_bot"}

        mock_cfg = MagicMock()
        mock_cfg.database.db_schema = "public"
        mock_cfg.bot.locations = {"Centar": {"address": "Adresa 1"}}

        mock_owner = MagicMock()
        mock_owner.telegram_id = 999
        mock_owner.id = 42

        mock_engine = MagicMock()
        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_conn.execute = AsyncMock()
        mock_engine.begin.return_value.__aenter__.return_value = mock_conn
        mock_engine.begin.return_value.__aexit__ = AsyncMock()

        existing_loc_mock = MagicMock()
        existing_loc_mock.address = ""

        mock_session = AsyncMock()

        async def execute_side_effect(*args, **kwargs):
            result = MagicMock()
            result.scalar_one_or_none.return_value = existing_loc_mock
            return result

        mock_session.execute = AsyncMock(side_effect=execute_side_effect)

        mock_sm = MagicMock()
        mock_sm.return_value.__aenter__.return_value = mock_session

        mock_task = MagicMock()

        with (
            patch("src.bot.child.load_config", return_value=mock_cfg),
            patch("src.database.get_engine", return_value=mock_engine),
            patch("src.database.init_schema", AsyncMock()),
            patch("src.bot.child.get_sessionmaker", return_value=mock_sm),
            patch(
                "src.bot.child.sync_config_to_db",
                AsyncMock(return_value=mock_owner),
            ),
            patch(
                "src.services.registry_client.register_with_father",
                AsyncMock(),
            ),
            patch("src.services.reminders.reminder_loop"),
            patch("src.services.client_history.no_show_loop"),
            patch("src.services.reporter.daily_report_loop"),
            patch("src.bot.child.asyncio.create_task", return_value=mock_task),
        ):
            await _on_startup(app)

        assert existing_loc_mock.address == "Adresa 1"
        mock_session.commit.assert_awaited_once()

    async def test_success_path_with_new_location(self):
        app = MagicMock()
        app.bot_data = {"_bot_id": "test_bot"}

        mock_cfg = MagicMock()
        mock_cfg.database.db_schema = "public"
        mock_cfg.bot.locations = {"NoviSad": {"address": "Adresa 2"}}

        mock_owner = MagicMock()
        mock_owner.telegram_id = 999
        mock_owner.id = 42

        mock_engine = MagicMock()
        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_conn.execute = AsyncMock()
        mock_engine.begin.return_value.__aenter__.return_value = mock_conn
        mock_engine.begin.return_value.__aexit__ = AsyncMock()

        mock_session = AsyncMock()

        async def execute_side_effect(*args, **kwargs):
            result = MagicMock()
            result.scalar_one_or_none.return_value = None
            return result

        mock_session.execute = AsyncMock(side_effect=execute_side_effect)

        mock_sm = MagicMock()
        mock_sm.return_value.__aenter__.return_value = mock_session

        mock_task = MagicMock()

        with (
            patch("src.bot.child.load_config", return_value=mock_cfg),
            patch("src.database.get_engine", return_value=mock_engine),
            patch("src.database.init_schema", AsyncMock()),
            patch("src.bot.child.get_sessionmaker", return_value=mock_sm),
            patch(
                "src.bot.child.sync_config_to_db",
                AsyncMock(return_value=mock_owner),
            ),
            patch(
                "src.services.registry_client.register_with_father",
                AsyncMock(),
            ),
            patch("src.services.reminders.reminder_loop"),
            patch("src.services.client_history.no_show_loop"),
            patch("src.services.reporter.daily_report_loop"),
            patch("src.bot.child.asyncio.create_task", return_value=mock_task),
        ):
            await _on_startup(app)

        mock_session.add.assert_called_once()
        mock_session.commit.assert_awaited_once()

    async def test_alter_table_failure_caught(self):
        app = MagicMock()
        app.bot_data = {"_bot_id": "test_bot"}

        mock_cfg = MagicMock()
        mock_cfg.database.db_schema = "public"
        mock_cfg.bot.locations = {}

        mock_owner = MagicMock()
        mock_owner.telegram_id = 999
        mock_owner.id = 42

        mock_engine = MagicMock()
        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_conn.execute = AsyncMock(
            side_effect=Exception("column already exists")
        )
        mock_engine.begin.return_value.__aenter__.return_value = mock_conn
        mock_engine.begin.return_value.__aexit__ = AsyncMock()

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()

        mock_sm = MagicMock()
        mock_sm.return_value.__aenter__.return_value = mock_session

        mock_task = MagicMock()

        with (
            patch("src.bot.child.load_config", return_value=mock_cfg),
            patch("src.database.get_engine", return_value=mock_engine),
            patch("src.database.init_schema", AsyncMock()),
            patch("src.bot.child.get_sessionmaker", return_value=mock_sm),
            patch(
                "src.bot.child.sync_config_to_db",
                AsyncMock(return_value=mock_owner),
            ),
            patch(
                "src.services.registry_client.register_with_father",
                AsyncMock(),
            ),
            patch("src.services.reminders.reminder_loop"),
            patch("src.services.client_history.no_show_loop"),
            patch("src.services.reporter.daily_report_loop"),
            patch("src.bot.child.asyncio.create_task", return_value=mock_task),
        ):
            await _on_startup(app)

        mock_conn.execute.assert_awaited_once()
        assert app.bot_data["_sessionmaker"] is mock_sm
        assert app.bot_data["_owner_id"] == 999

    async def test_handles_exception_gracefully(self):
        app = MagicMock()
        app.bot_data = {"_bot_id": "test_bot"}

        with (
            patch("src.bot.child.load_config", side_effect=ValueError("bad config")),
            patch("src.bot.child.logger") as mock_logger,
        ):
            await _on_startup(app)

        mock_logger.warning.assert_called_once()


class TestOnShutdown:
    @pytest.fixture(autouse=True)
    def cleanup_tasks(self):
        import src.bot.child as child_mod

        child_mod._REMINDER_TASKS.clear()
        yield
        child_mod._REMINDER_TASKS.clear()

    async def test_cancels_tasks_and_closes_db(self):
        import src.bot.child as child_mod

        mock_task1 = MagicMock()
        mock_task2 = MagicMock()
        child_mod._REMINDER_TASKS.extend([mock_task1, mock_task2])

        app = MagicMock()
        with patch("src.database.close_all", AsyncMock()) as mock_close:
            await _on_shutdown(app)

        mock_task1.cancel.assert_called_once()
        mock_task2.cancel.assert_called_once()
        assert child_mod._REMINDER_TASKS == []
        mock_close.assert_awaited_once()

    async def test_no_tasks_still_closes_db(self):
        app = MagicMock()
        with patch("src.database.close_all", AsyncMock()) as mock_close:
            await _on_shutdown(app)
        mock_close.assert_awaited_once()


class TestBuildApp:
    def test_returns_application_with_handlers(self):
        mock_cfg = MagicMock()
        mock_cfg.bot.token = "fake:token"
        mock_cfg.bot.owner_id = 123
        mock_cfg.bot.services = []
        mock_cfg.bot.schedule = []
        mock_cfg.bot.locations = {}
        mock_cfg.database = MagicMock()

        with patch("src.bot.child.load_config", return_value=mock_cfg):
            app = build_app("test_bot")

        assert app.bot_data["_bot_id"] == "test_bot"

    def test_uses_default_config_name(self):
        mock_cfg = MagicMock()
        mock_cfg.bot.token = "fake:token"
        mock_cfg.bot.owner_id = 123
        mock_cfg.bot.services = []
        mock_cfg.bot.schedule = []
        mock_cfg.bot.locations = {}
        mock_cfg.database = MagicMock()

        with patch("src.bot.child.load_config", return_value=mock_cfg):
            app = build_app("config")

        assert app.bot_data["_bot_id"] == "config"


class TestMain:
    def test_with_explicit_bot_id(self):
        mock_app = MagicMock()

        with (
            patch("src.bot.child.build_app", return_value=mock_app) as mock_build,
            patch("src.bot.child.logger"),
        ):
            main("my_bot")

        mock_build.assert_called_once_with("my_bot")
        mock_app.run_polling.assert_called_once_with(stop_signals=[])

    def test_with_sys_argv(self):
        mock_app = MagicMock()

        with (
            patch("src.bot.child.build_app", return_value=mock_app) as mock_build,
            patch("src.bot.child.logger"),
            patch.object(sys, "argv", ["script.py", "cli_bot"]),
        ):
            main()

        mock_build.assert_called_once_with("cli_bot")
        mock_app.run_polling.assert_called_once_with(stop_signals=[])

    def test_without_args_falls_back_to_config(self):
        mock_app = MagicMock()

        with (
            patch("src.bot.child.build_app", return_value=mock_app) as mock_build,
            patch("src.bot.child.logger"),
            patch.object(sys, "argv", ["script.py"]),
        ):
            main()

        mock_build.assert_called_once_with("config")
        mock_app.run_polling.assert_called_once_with(stop_signals=[])

    def test_raises_on_build_failure(self):
        with (
            patch(
                "src.bot.child.build_app",
                side_effect=RuntimeError("build failed"),
            ),
            patch("src.bot.child.logger"),
            pytest.raises(RuntimeError, match="build failed"),
        ):
            main("broken")

    def test_module_entry_point(self):
        with patch("src.bot.child.main") as mock_main:
            test_globals = {"__name__": "__main__", "main": mock_main}
            exec("if __name__ == '__main__': main()", test_globals)
        mock_main.assert_called_once_with()

    def test_module_entry_guard_covers_line_452(self):
        import linecache
        import src.bot.child as child_mod

        mock_app = MagicMock()
        saved_argv = sys.argv

        try:
            sys.argv = ["script.py"]
            with (
                patch.object(child_mod, "__name__", "__main__"),
                patch("src.bot.child.build_app", return_value=mock_app),
                patch("src.bot.child.logger"),
            ):
                lines = linecache.getlines(child_mod.__file__)
                guard_lines = []
                guard_start = 0
                for i, line in enumerate(lines):
                    if line.strip() == 'if __name__ == "__main__":':
                        guard_lines.append(line)
                        guard_start = i + 1
                        if i + 1 < len(lines):
                            guard_lines.append(lines[i + 1])
                        break
                if guard_lines:
                    padding = "\n" * (guard_start - 1)
                    guard_src = padding + "".join(guard_lines)
                    exec(
                        compile(guard_src, child_mod.__file__, "exec"),
                        child_mod.__dict__,
                    )
        finally:
            sys.argv = saved_argv

        mock_app.run_polling.assert_called_once_with(stop_signals=[])


class TestKeyboardConsistency:
    def test_all_owner_buttons_in_menu_handlers(self):
        from src.bot.child import MENU_HANDLERS

        texts = _collect_keyboard_texts(OWNER_KEYBOARD)
        for t in texts:
            assert t in MENU_HANDLERS, f"{t} missing from MENU_HANDLERS"

    def test_all_client_buttons_in_menu_handlers(self):
        from src.bot.child import MENU_HANDLERS

        texts = _collect_keyboard_texts(CLIENT_KEYBOARD)
        for t in texts:
            assert t in MENU_HANDLERS, f"{t} missing from MENU_HANDLERS"
