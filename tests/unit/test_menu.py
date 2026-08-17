from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.bot.child import (
    MENU_HANDLERS,
    on_menu_text,
    show_owner_appointments,
    show_owner_reports,
    show_owner_services_menu,
    show_owner_settings,
)
from src.bot.child.owner_menus import (
    _owner_podesavanja_keyboard,
    _termini_keyboard,
)


async def _run_menu(update, context):
    from telegram.ext import ApplicationHandlerStop

    try:
        await on_menu_text(update, context)
    except ApplicationHandlerStop:
        pass


class TestKeyboards:
    def test_all_keyboard_buttons_in_menu_handlers(self):
        from src.commands.registry import registry

        for lang in ("sr", "en"):
            for role in ("owner", "employee", "client"):
                for row in registry.build_menu(lang, role):
                    for label in row:
                        assert label in MENU_HANDLERS, (
                            f"{label} ({lang}/{role}) missing from MENU_HANDLERS"
                        )

    def test_all_menu_handlers_have_corresponding_keyboard_button(self):
        from src.commands.registry import registry

        all_texts = {
            label
            for lang in ("sr", "en")
            for role in ("owner", "employee", "client")
            for row in registry.build_menu(lang, role)
            for label in row
        }
        for t in MENU_HANDLERS:
            assert t in all_texts, f"{t} in MENU_HANDLERS but not in any keyboard"

    def test_no_placeholder_function(self):
        import src.bot.child as child_mod

        assert not hasattr(child_mod, "placeholder")


class TestOnMenuText:
    @pytest.fixture
    def update_context(self):
        update = MagicMock()
        update.message.text = ""
        context = MagicMock()
        return update, context

    async def test_routes_zakazi_termin(self, update_context):
        update, context = update_context
        update.message.text = "📅 Zakaži termin"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("src.bot.child.show_services_for_booking") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_otkazi_termin(self, update_context):
        update, context = update_context
        update.message.text = "❌ Otkaži termin"
        with patch("src.bot.child.show_my_appointments") as mock:
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_usluge(self, update_context):
        update, context = update_context
        update.message.text = "📋 Usluge"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("src.bot.child.show_services") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_moji_termini_owner(self, update_context):
        update, context = update_context
        update.message.text = "📅 Moji termini"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")),
            patch("src.bot.child.show_owner_appointments") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_moji_termini_employee(self, update_context):
        update, context = update_context
        update.message.text = "📅 Moji termini"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")),
            patch("src.bot.child.show_employee_appointments") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_moji_termini_owner_worker_toggle_on_to_employee(self, update_context):
        update, context = update_context
        update.message.text = "📅 Moji termini"
        context.bot_data = {"_owner_is_worker": True}
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")),
            patch("src.bot.child.show_owner_appointments") as mock_owner,
            patch("src.bot.child.show_employee_appointments") as mock_emp,
        ):
            await _run_menu(update, context)
        mock_owner.assert_not_awaited()
        mock_emp.assert_awaited_once_with(update, context)

    async def test_routes_moji_termini_owner_worker_toggle_off_to_owner(self, update_context):
        update, context = update_context
        update.message.text = "📅 Moji termini"
        context.bot_data = {"_owner_is_worker": False}
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")),
            patch("src.bot.child.show_owner_appointments") as mock_owner,
            patch("src.bot.child.show_employee_appointments") as mock_emp,
        ):
            await _run_menu(update, context)
        mock_owner.assert_awaited_once_with(update, context)
        mock_emp.assert_not_awaited()

    async def test_routes_moji_termini_client_shows_own_appointments(self, update_context):
        update, context = update_context
        update.message.text = "📅 Moji termini"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("src.bot.child.show_owner_appointments") as mock_owner,
            patch("src.bot.child.show_my_appointments_view") as mock_my,
        ):
            await _run_menu(update, context)
        mock_owner.assert_not_awaited()
        mock_my.assert_awaited_once_with(update, context)

    async def test_routes_usluge_opens_owner_submenu(self, update_context):
        update, context = update_context
        update.message.text = "🛠 Usluge"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")),
            patch("src.bot.child.handlers._show_owner_section") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context, "usluge")

    async def test_routes_izvestaji_opens_owner_submenu(self, update_context):
        update, context = update_context
        update.message.text = "📊 Izveštaji"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")),
            patch("src.bot.child.handlers._show_owner_section") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context, "izvestaji")

    async def test_routes_podesavanja_opens_inline_submenu(self, update_context):
        from telegram import InlineKeyboardMarkup

        update, context = update_context
        update.message.reply_text = AsyncMock()
        update.message.text = "⚙️ Podešavanja"
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await _run_menu(update, context)
        update.message.reply_text.assert_awaited_once()
        kwargs = update.message.reply_text.call_args[1]
        assert isinstance(kwargs["reply_markup"], InlineKeyboardMarkup)

    async def test_routes_usluge_blocked_for_client(self, update_context):
        update, context = update_context
        update.message.reply_text = AsyncMock()
        update.message.text = "🛠 Usluge"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("src.bot.child.handlers._show_owner_section") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_not_awaited()
        update.message.reply_text.assert_not_called()

    async def test_routes_izvestaji_blocked_for_client(self, update_context):
        update, context = update_context
        update.message.reply_text = AsyncMock()
        update.message.text = "📊 Izveštaji"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("src.bot.child.handlers._show_owner_section") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_not_awaited()
        update.message.reply_text.assert_not_called()

    async def test_routes_podesavanja_blocked_for_client(self, update_context):
        update, context = update_context
        update.message.reply_text = AsyncMock()
        update.message.text = "⚙️ Podešavanja"
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")):
            await _run_menu(update, context)
        update.message.reply_text.assert_not_called()

    async def test_routes_termini_client_shows_own_appointments(self, update_context):
        update, context = update_context
        update.message.text = "📅 Termini"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("src.bot.child.show_owner_appointments") as mock_owner,
            patch("src.bot.child.show_my_appointments_view") as mock_my,
        ):
            await _run_menu(update, context)
        mock_owner.assert_not_awaited()
        mock_my.assert_awaited_once_with(update, context)

    async def test_routes_termini_employee_shows_own_appointments(self, update_context):
        update, context = update_context
        update.message.text = "📅 Termini"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")),
            patch("src.bot.child.show_owner_appointments") as mock_owner,
            patch("src.bot.child.show_employee_appointments") as mock_emp,
        ):
            await _run_menu(update, context)
        mock_owner.assert_not_awaited()
        mock_emp.assert_awaited_once_with(update, context)

    async def test_routes_termini_owner_opens_inline(self, update_context):
        from telegram import InlineKeyboardMarkup

        update, context = update_context
        update.message.reply_text = AsyncMock()
        update.message.text = "📅 Termini"
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await _run_menu(update, context)
        update.message.reply_text.assert_awaited_once()
        kwargs = update.message.reply_text.call_args[1]
        assert isinstance(kwargs["reply_markup"], InlineKeyboardMarkup)

    async def test_routes_moj_raspored(self, update_context):
        update, context = update_context
        update.message.text = "🗓 Moj raspored"
        with patch("src.bot.child.show_employee_schedule") as mock:
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_moje_usluge(self, update_context):
        update, context = update_context
        update.message.text = "🛠 Moje usluge"
        with patch("src.bot.child.show_employee_services") as mock:
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_moj_profil(self, update_context):
        update, context = update_context
        update.message.text = "🧑‍🔧 Moj profil"
        with patch("src.bot.child.show_employee_profile", new=AsyncMock()) as mock:
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_info(self, update_context):
        update, context = update_context
        update.message.text = "ℹ️ Info"
        with patch("src.bot.child.show_client_info", new=AsyncMock()) as mock:
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_jezik(self, update_context):
        update, context = update_context
        update.message.text = "🌐 Jezik"
        with patch(
            "src.bot.child.handlers.send_language_keyboard", new=AsyncMock()
        ) as mock:
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_unknown_menu_text_is_noop(self, update_context):
        update, context = update_context
        update.message.text = "Neprepoznat tekst"
        update.message.reply_text = AsyncMock()
        with patch("src.bot.child.show_services") as mock:
            await _run_menu(update, context)
        mock.assert_not_awaited()
        update.message.reply_text.assert_not_called()

    async def test_en_label_routes_booking(self, update_context):
        update, context = update_context
        update.message.text = "📅 Book appointment"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("src.bot.child.show_services_for_booking") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_en_label_routes_services(self, update_context):
        update, context = update_context
        update.message.text = "📋 Services"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("src.bot.child.show_services") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_employee_booking_blocked(self, update_context):
        update, context = update_context
        update.message.text = "📅 Zakaži termin"
        update.message.reply_text = AsyncMock()
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")),
            patch("src.bot.child.show_services_for_booking") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_not_awaited()
        update.message.reply_text.assert_awaited_once()
        args = update.message.reply_text.call_args[0][0]
        assert "zaposleni" in args

    async def test_employee_services_blocked(self, update_context):
        update, context = update_context
        update.message.text = "📋 Usluge"
        update.message.reply_text = AsyncMock()
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")),
            patch("src.bot.child.show_services") as mock,
        ):
            await _run_menu(update, context)
        mock.assert_not_awaited()
        update.message.reply_text.assert_awaited_once()


class TestOwnerAppointments:
    @pytest.fixture
    def update_context(self):
        update = MagicMock()
        update.effective_user.id = 123
        update.message.text = ""
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.bot_data = {"_bot_id": "config", "_owner_db_id": 1}
        return update, context

    async def test_owner_appointments_not_gated_by_user_id(self, update_context):
        update, context = update_context
        update.effective_user.id = 999
        context.bot_data.pop("_sessionmaker", None)
        with patch("src.bot.child.load_config") as mock_cfg:
            mock_cfg.return_value.bot.owner_id = 123
            await show_owner_appointments(update, context)
        update.message.reply_text.assert_awaited_once()

    async def test_owner_shows_no_appointments(self, update_context):
        update, context = update_context
        with patch("src.bot.child.load_config") as mock_cfg, patch("sqlalchemy.select"):
            mock_cfg.return_value.bot.owner_id = 123
            mock_result = MagicMock()
            mock_result.scalars.return_value.all.return_value = []
            mock_execute = AsyncMock(return_value=mock_result)
            mock_session = MagicMock()
            mock_session.execute = mock_execute
            mock_sessionmaker = MagicMock()
            mock_sessionmaker.return_value.__aenter__.return_value = mock_session
            context.bot_data["_sessionmaker"] = mock_sessionmaker
            await show_owner_appointments(update, context)
        update.message.reply_text.assert_awaited_once_with("Nema predstojećih termina.")

    async def test_owner_shows_appointments(self, update_context):
        update, context = update_context
        with patch("src.bot.child.load_config") as mock_cfg, patch("sqlalchemy.select"):
            mock_cfg.return_value.bot.owner_id = 123
            mock_apt = MagicMock()
            mock_apt.appointment_date.strftime.return_value = "22.07.2026"
            mock_apt.start_time.strftime.return_value = "10:00"
            mock_apt.client_name = "Marko"
            mock_result = MagicMock()
            mock_result.scalars.return_value.all.return_value = [mock_apt]
            mock_execute = AsyncMock(return_value=mock_result)
            mock_session = MagicMock()
            mock_session.execute = mock_execute
            mock_sessionmaker = MagicMock()
            mock_sessionmaker.return_value.__aenter__.return_value = mock_session
            context.bot_data["_sessionmaker"] = mock_sessionmaker
            await show_owner_appointments(update, context)
        update.message.reply_text.assert_awaited_once()
        text = update.message.reply_text.call_args[0][0]
        assert "22.07.2026" in text
        assert "Marko" in text


class TestOwnerMenuTexts:
    @pytest.fixture
    def update_msg(self):
        update = MagicMock()
        update.message.text = ""
        update.message.reply_text = AsyncMock()
        return update

    async def test_services_menu(self, update_msg):
        context = MagicMock()
        context.bot_data = {}
        await show_owner_services_menu(update_msg, context)
        text = update_msg.message.reply_text.call_args[0][0]
        assert "/lista_usluga" in text
        assert "/dodaj_usluga" in text
        assert "/obrisi_usluga" in text
        assert "Nema aktivnih usluga" in text

    async def test_services_menu_lists_current_services(self, update_msg):
        mock_service = MagicMock()
        mock_service.name = "Šišanje"
        mock_service.id = 1
        mock_service.duration_minutes = 30
        mock_service.price = 15.0
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [mock_service]
        mock_session = MagicMock()
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_sessionmaker = MagicMock()
        mock_sessionmaker.return_value.__aenter__.return_value = mock_session
        context = MagicMock()
        context.bot_data = {
            "_sessionmaker": mock_sessionmaker,
            "_owner_db_id": 1,
        }
        await show_owner_services_menu(update_msg, context)
        text = update_msg.message.reply_text.call_args[0][0]
        assert "Šišanje" in text
        assert "ID: 1" in text
        assert "30 min" in text

    async def test_reports_menu(self, update_msg):
        context = MagicMock()
        await show_owner_reports(update_msg, context)
        kwargs = update_msg.message.reply_text.call_args[1]
        buttons = [
            btn.callback_data for row in kwargs["reply_markup"].inline_keyboard for btn in row
        ]
        assert "cmdw:exec:daily_report" in buttons

    async def test_settings_menu(self, update_msg):
        context = MagicMock()
        await show_owner_settings(update_msg, context)
        text = update_msg.message.reply_text.call_args[0][0]
        assert "/dodaj_zaposlenog" in text
        assert "/blokiraj" in text
        assert "/neradni_dan" in text


class TestOwnerMenuLayout:
    def test_owner_menu_layout_is_clean_owner_only(self):
        from src.commands.spec_data import MENU_LAYOUT

        assert MENU_LAYOUT["owner"] == [
            ["termini", "usluge"],
            ["izvestaji", "podesavanja"],
        ]

    def test_owner_menu_includes_worker_items_when_on(self):
        from src.bot.child.handlers import build_role_keyboard

        kb = build_role_keyboard("sr", "owner", is_worker=True)
        labels = [btn.text for row in kb.keyboard for btn in row]
        assert "🗓 Moj raspored" in labels
        assert "📅 Moji termini" in labels
        assert "🛠 Moje usluge" in labels

    def test_owner_menu_default_no_worker_items(self):
        from src.bot.child.handlers import build_role_keyboard

        kb = build_role_keyboard("sr", "owner")
        labels = [btn.text for row in kb.keyboard for btn in row]
        assert "🗓 Moj raspored" not in labels
        assert "📅 Moji termini" not in labels
        assert "🛠 Moje usluge" not in labels

    def test_owner_menu_labels_have_sr_and_en(self):
        from src.commands.spec_data import MENU_LABELS

        for key in ("termini", "usluge", "izvestaji", "podesavanja"):
            assert key in MENU_LABELS["sr"], key
            assert key in MENU_LABELS["en"], key


class TestEmployeeMenuLayout:
    def test_employee_menu_layout_is_2x2(self):
        from src.commands.spec_data import MENU_LABELS, MENU_LAYOUT

        assert MENU_LAYOUT["employee"] == [
            ["my_schedule", "my_appts"],
            ["my_services", "my_profile"],
        ]
        assert "my_profile" in MENU_LABELS["sr"]
        assert "my_profile" in MENU_LABELS["en"]


def test_client_menu_layout_is_3x2():
    from src.commands.spec_data import MENU_LABELS, MENU_LAYOUT

    assert MENU_LAYOUT["client"] == [
        ["services", "book"],
        ["cancel_apt", "my_appts"],
        ["info", "language"],
    ]
    assert "info" in MENU_LABELS["sr"]
    assert "info" in MENU_LABELS["en"]
    assert "language" in MENU_LABELS["sr"]
    assert "language" in MENU_LABELS["en"]


class TestOwnerSubmenuHelpers:
    def test_owner_categories_mapping(self):
        from src.bot.child.owner_menus import _owner_categories

        assert _owner_categories("termini") == ["klijenti"]
        assert _owner_categories("usluge") == ["usluge", "promo"]
        assert _owner_categories("izvestaji") == ["izvestaji", "profil"]
        assert _owner_categories("zaposleni") == ["zaposleni", "lokacije"]
        assert _owner_categories("raspored") == ["raspored"]
        assert _owner_categories("uvoz") == ["uvoz"]
        assert _owner_categories("blokade") == ["blacklist"]
        assert _owner_categories("sistemsko") == ["sistem", "profil", "blacklist"]
        assert _owner_categories("nepoznato") == []

    def test_sistemsko_section_includes_blacklist_buttons(self):
        from src.bot.child.owner_menus import _owner_command_keyboard

        kb = _owner_command_keyboard("sistemsko")
        data = [btn.callback_data for row in kb.inline_keyboard for btn in row]
        assert "cmdw:block" in data
        assert "cmdw:unblock" in data
        assert "cmdw:exec:list_blocked" in data

    def test_owner_commands_text_lists_only_matching_owner_commands(self):
        from src.bot.child.handlers import _owner_commands_text

        text = _owner_commands_text(["usluge", "promo"])
        assert "/dodaj_uslugu" in text
        assert "/lista_usluga" in text
        assert "/promocija" in text
        assert "/pomoc" not in text
        assert "/statistika" not in text

    def test_owner_commands_text_empty_for_unknown_category(self):
        from src.bot.child.handlers import _owner_commands_text

        assert _owner_commands_text([]) == ""

    def test_command_keyboard_uses_wizard_or_exec_by_params(self):
        from src.bot.child.owner_menus import _owner_command_keyboard

        kb = _owner_command_keyboard("usluge")
        data = [btn.callback_data for row in kb.inline_keyboard for btn in row]
        assert "cmdw:add_service" in data
        assert "cmdw:remove_service" in data
        assert "cmdw:exec:list_services" in data

    def test_command_keyboard_has_back_and_close(self):
        from src.bot.child.owner_menus import _owner_command_keyboard

        kb = _owner_command_keyboard("zaposleni")
        data = [btn.callback_data for row in kb.inline_keyboard for btn in row]
        assert "sub:back:zaposleni" in data
        assert "sub:close" in data

    def test_command_keyboard_none_for_unknown_section(self):
        from src.bot.child.owner_menus import _owner_command_keyboard

        assert _owner_command_keyboard("nepoznato") is None

    def test_raspored_modify_day_uses_wizard(self):
        from src.bot.child.owner_menus import _owner_command_keyboard

        kb = _owner_command_keyboard("raspored")
        data = [btn.callback_data for row in kb.inline_keyboard for btn in row]
        assert "cmdw:modify_day" in data
        assert "cmdw:exec:modify_day" not in data


class TestOwnerSubmenuCallback:
    @pytest.fixture
    def query(self):
        q = MagicMock()
        q.answer = AsyncMock()
        q.edit_message_text = AsyncMock()
        return q

    async def test_renders_section_commands(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:zaposleni"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_owner_submenu_callback(update, context)
        query.answer.assert_awaited_once()
        kwargs = query.edit_message_text.call_args[1]
        buttons = [
            btn.callback_data for row in kwargs["reply_markup"].inline_keyboard for btn in row
        ]
        assert "cmdw:add_employee" in buttons
        assert "cmdw:exec:list_employees" in buttons

    async def test_empty_section_shows_fallback(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:nepostoji"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_owner_submenu_callback(update, context)
        text = query.edit_message_text.call_args[0][0]
        assert "Nema komandi" in text

    async def test_non_owner_callback_does_not_edit_message(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:zaposleni"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")):
            await handle_owner_submenu_callback(update, context)
        query.answer.assert_awaited_once_with("Nedovoljne privilegije.")
        query.edit_message_text.assert_not_awaited()

    async def test_section_edit_includes_back_button(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:zaposleni"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_owner_submenu_callback(update, context)
        kwargs = query.edit_message_text.call_args[1]
        buttons = [
            btn.callback_data for row in kwargs["reply_markup"].inline_keyboard for btn in row
        ]
        assert "sub:back:zaposleni" in buttons

    async def test_sub_back_renders_podesavanja_menu(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:back:zaposleni"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_owner_submenu_callback(update, context)
        query.edit_message_text.assert_awaited_once()

    async def test_back_from_usluge_renders_glavni(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:back:usluge"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_owner_submenu_callback(update, context)
        args = query.edit_message_text.call_args
        assert "🏠 Glavni meni:" in args[0][0]
        buttons = [
            btn.callback_data for row in args[1]["reply_markup"].inline_keyboard for btn in row
        ]
        assert "sub:glavni:usluge" in buttons
        assert "sub:glavni:termini" in buttons

    async def test_back_from_izvestaji_renders_glavni(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:back:izvestaji"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_owner_submenu_callback(update, context)
        args = query.edit_message_text.call_args
        assert "🏠 Glavni meni:" in args[0][0]

    async def test_back_from_zaposleni_still_renders_podesavanja(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:back:zaposleni"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_owner_submenu_callback(update, context)
        args = query.edit_message_text.call_args
        assert "⚙️ Podešavanja:" in args[0][0]

    async def test_glavni_podesavanja_opens_podesavanja(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:glavni:podesavanja"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_owner_submenu_callback(update, context)
        args = query.edit_message_text.call_args
        buttons = [
            btn.callback_data for row in args[1]["reply_markup"].inline_keyboard for btn in row
        ]
        assert "sub:zaposleni" in buttons

    async def test_glavni_usluge_opens_usluge(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:glavni:usluge"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_owner_submenu_callback(update, context)
        args = query.edit_message_text.call_args
        buttons = [
            btn.callback_data for row in args[1]["reply_markup"].inline_keyboard for btn in row
        ]
        assert any(b.startswith("cmdw:add_service") for b in buttons)

    async def test_sub_back_from_termini_renders_termini_menu(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:back:termini"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_owner_submenu_callback(update, context)
        query.edit_message_text.assert_awaited_once()
        args = query.edit_message_text.call_args
        assert "📅 Termini:" in args[0][0]
        buttons = [
            btn.callback_data for row in args[1]["reply_markup"].inline_keyboard for btn in row
        ]
        assert "sub:termini" in buttons
        assert "calv_appt:open" in buttons

    async def test_sub_close_edits_closed_message(self, query):
        from src.bot.child.handlers import handle_owner_submenu_callback

        update = MagicMock()
        update.callback_query = query
        update.callback_query.data = "sub:close"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
            await handle_owner_submenu_callback(update, context)
        text = query.edit_message_text.call_args[0][0]
        assert "Meni zatvoren" in text

    async def test_sub_close_works_for_employee(self):
        from src.bot.child.handlers import handle_owner_submenu_callback

        q = MagicMock()
        q.answer = AsyncMock()
        q.edit_message_text = AsyncMock()
        update = MagicMock()
        update.callback_query = q
        update.callback_query.data = "sub:close"
        context = MagicMock()
        with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")):
            await handle_owner_submenu_callback(update, context)
        text = q.edit_message_text.call_args[0][0]
        assert "Meni zatvoren" in text

    async def test_podesavanja_keyboard_has_close_button(self):
        from src.bot.child.owner_menus import _owner_podesavanja_keyboard

        kb = _owner_podesavanja_keyboard()
        data = [
            btn.callback_data for row in kb.inline_keyboard for btn in row
        ]
        assert "sub:close" in data


class TestShowOwnerSection:
    @pytest.fixture
    def update_msg(self):
        update = MagicMock()
        update.message.text = ""
        update.message.reply_text = AsyncMock()
        return update

    async def test_show_owner_section_lists_commands(self, update_msg):
        from src.bot.child.handlers import _show_owner_section

        context = MagicMock()
        await _show_owner_section(update_msg, context, "usluge")
        kwargs = update_msg.message.reply_text.call_args[1]
        buttons = [
            btn.callback_data for row in kwargs["reply_markup"].inline_keyboard for btn in row
        ]
        assert "cmdw:add_service" in buttons
        assert "cmdw:exec:list_services" in buttons

    async def test_show_owner_section_empty_fallback(self, update_msg):
        from src.bot.child.handlers import _show_owner_section

        context = MagicMock()
        await _show_owner_section(update_msg, context, "nepoznato")
        text = update_msg.message.reply_text.call_args[0][0]
        assert "Nema komandi" in text


async def test_owner_menu_text_opens_submenu_inline():
    from telegram import InlineKeyboardMarkup

    from src.commands.spec_data import MENU_LABELS

    update = MagicMock()
    update.message.text = MENU_LABELS["sr"]["termini"]
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}

    with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
        await _run_menu(update, context)

    args, kwargs = update.message.reply_text.call_args
    assert isinstance(kwargs["reply_markup"], InlineKeyboardMarkup)


def _data(kb):
    return [btn.callback_data for row in kb.inline_keyboard for btn in row]


def test_podesavanja_uses_consistent_labels():
    kb = _owner_podesavanja_keyboard()
    labels = [btn.text for row in kb.inline_keyboard for btn in row]
    assert any("Zaposleni" in t for t in labels)
    assert any("Raspored" in t for t in labels)
    assert any("Uvoz/Izvoz" in t for t in labels)
    assert any("Sistemsko" in t for t in labels)
    assert "❌ Zatvori" in labels


def test_podesavanja_is_2x2_plus_close():
    kb = _owner_podesavanja_keyboard()
    rows = kb.inline_keyboard
    assert len(rows) == 3
    assert len(rows[0]) == 2 and len(rows[1]) == 2
    assert len(rows[2]) == 1
    assert rows[2][0].callback_data == "sub:close"


def test_termini_has_close():
    kb = _termini_keyboard()
    assert "sub:close" in _data(kb)


def test_termini_keyboard_has_clients_and_list_buttons():
    kb = _termini_keyboard()
    data = _data(kb)
    assert "sub:list_termini" in data
    assert "sub:termini" in data


async def test_sub_list_termini_db_unavailable():
    from src.bot.child.handlers import handle_owner_submenu_callback

    q = MagicMock()
    q.answer = AsyncMock()
    q.edit_message_text = AsyncMock()
    update = MagicMock()
    update.callback_query = q
    update.callback_query.data = "sub:list_termini"
    context = MagicMock()
    context.bot_data = {"_sessionmaker": None}
    with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
        await handle_owner_submenu_callback(update, context)
    text = q.edit_message_text.call_args[0][0]
    assert "Baza nije dostupna." in text


async def test_sub_list_termini_no_appointments():
    from src.bot.child.handlers import handle_owner_submenu_callback

    q = MagicMock()
    q.answer = AsyncMock()
    q.edit_message_text = AsyncMock()
    update = MagicMock()
    update.callback_query = q
    update.callback_query.data = "sub:list_termini"
    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": 1}
    with (
        patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")),
        patch(
            "src.bot.child.owner_appointments._owner_appointments_text",
            new=AsyncMock(return_value=None),
        ),
    ):
        await handle_owner_submenu_callback(update, context)
    text = q.edit_message_text.call_args[0][0]
    assert "Nema predstojećih termina." in text


async def test_sub_list_termini_renders_appointments():
    from src.bot.child.handlers import handle_owner_submenu_callback

    q = MagicMock()
    q.answer = AsyncMock()
    q.edit_message_text = AsyncMock()
    update = MagicMock()
    update.callback_query = q
    update.callback_query.data = "sub:list_termini"
    context = MagicMock()
    context.bot_data = {"_sessionmaker": MagicMock(), "_owner_db_id": 1}
    with (
        patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")),
        patch(
            "src.bot.child.owner_appointments._owner_appointments_text",
            new=AsyncMock(return_value="📋 Predstojeći termini:\n• 15.08.2026 10:00 — Marko"),
        ),
    ):
        await handle_owner_submenu_callback(update, context)
    args = q.edit_message_text.call_args
    assert "📋 Predstojeći termini:" in args[0][0]
    assert args[1]["reply_markup"] is not None


async def test_submenu_shows_command_buttons():
    from src.bot.child.handlers import handle_owner_submenu_callback

    q = MagicMock()
    q.answer = AsyncMock()
    q.edit_message_text = AsyncMock()
    update = MagicMock()
    update.callback_query = q
    update.callback_query.data = "sub:usluge"
    context = MagicMock()
    context.user_data = {}

    with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
        await handle_owner_submenu_callback(update, context)

    kwargs = q.edit_message_text.call_args[1]
    kb = kwargs["reply_markup"]
    data = [btn.callback_data for row in kb.inline_keyboard for btn in row]
    assert any(d.startswith("cmdw:add_service") for d in data)
    assert any(d.startswith("cmdw:remove_service") for d in data)
