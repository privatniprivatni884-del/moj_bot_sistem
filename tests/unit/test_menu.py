from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import ReplyKeyboardMarkup

from src.bot.child import (
    CLIENT_KEYBOARD,
    MENU_HANDLERS,
    OWNER_KEYBOARD,
    on_menu_text,
    show_owner_appointments,
    show_owner_reports,
    show_owner_services_menu,
    show_owner_settings,
)


def _collect_keyboard_texts(kb: ReplyKeyboardMarkup) -> set[str]:
    return {btn.text for row in kb.keyboard for btn in row}


OWNER_BUTTONS = {
    "📅 Zakaži termin",
    "❌ Otkaži termin",
    "📋 Termini",
    "🛠 Usluge",
    "📊 Izveštaji",
    "⚙️ Podešavanja",
}
CLIENT_BUTTONS = {"📋 Usluge", "📅 Zakaži termin", "❌ Otkaži termin"}


class TestKeyboards:
    def test_owner_keyboard_has_expected_buttons(self):
        texts = _collect_keyboard_texts(OWNER_KEYBOARD)
        assert texts == OWNER_BUTTONS

    def test_client_keyboard_has_expected_buttons(self):
        texts = _collect_keyboard_texts(CLIENT_KEYBOARD)
        assert texts == CLIENT_BUTTONS

    def test_employee_keyboard_has_expected_buttons(self):
        from src.bot.child import EMPLOYEE_KEYBOARD

        texts = _collect_keyboard_texts(EMPLOYEE_KEYBOARD)
        assert texts == {"🗓 Moj raspored", "📅 Moji termini", "🛠 Moje usluge"}

    def test_employee_buttons_in_menu_handlers(self):
        from src.bot.child import EMPLOYEE_KEYBOARD

        for t in _collect_keyboard_texts(EMPLOYEE_KEYBOARD):
            assert t in MENU_HANDLERS, f"{t} missing from MENU_HANDLERS"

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

    def test_owner_has_more_buttons_than_client(self):
        owner = _collect_keyboard_texts(OWNER_KEYBOARD)
        client = _collect_keyboard_texts(CLIENT_KEYBOARD)
        assert len(owner) > len(client)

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
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_otkazi_termin(self, update_context):
        update, context = update_context
        update.message.text = "❌ Otkaži termin"
        with patch("src.bot.child.show_my_appointments") as mock:
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_usluge(self, update_context):
        update, context = update_context
        update.message.text = "📋 Usluge"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("src.bot.child.show_services") as mock,
        ):
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_moji_termini_owner(self, update_context):
        update, context = update_context
        update.message.text = "📅 Moji termini"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")),
            patch("src.bot.child.show_owner_appointments") as mock,
        ):
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_moji_termini_employee(self, update_context):
        update, context = update_context
        update.message.text = "📅 Moji termini"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")),
            patch("src.bot.child.show_employee_appointments") as mock,
        ):
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_usluge_menu(self, update_context):
        update, context = update_context
        update.message.text = "🛠 Usluge"
        with patch("src.bot.child.show_owner_services_menu") as mock:
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_izvestaji(self, update_context):
        update, context = update_context
        update.message.text = "📊 Izveštaji"
        with patch("src.bot.child.show_owner_reports") as mock:
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_podesavanja(self, update_context):
        update, context = update_context
        update.message.text = "⚙️ Podešavanja"
        with patch("src.bot.child.show_owner_settings") as mock:
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_moj_raspored(self, update_context):
        update, context = update_context
        update.message.text = "🗓 Moj raspored"
        with patch("src.bot.child.show_employee_schedule") as mock:
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_routes_moje_usluge(self, update_context):
        update, context = update_context
        update.message.text = "🛠 Moje usluge"
        with patch("src.bot.child.show_employee_services") as mock:
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_unknown_menu_text_is_noop(self, update_context):
        update, context = update_context
        update.message.text = "Neprepoznat tekst"
        update.message.reply_text = AsyncMock()
        with patch("src.bot.child.show_services") as mock:
            await on_menu_text(update, context)
        mock.assert_not_awaited()
        update.message.reply_text.assert_not_called()

    async def test_en_label_routes_booking(self, update_context):
        update, context = update_context
        update.message.text = "📅 Book appointment"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("src.bot.child.show_services_for_booking") as mock,
        ):
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_en_label_routes_services(self, update_context):
        update, context = update_context
        update.message.text = "📋 Services"
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="client")),
            patch("src.bot.child.show_services") as mock,
        ):
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)

    async def test_employee_booking_blocked(self, update_context):
        update, context = update_context
        update.message.text = "📅 Zakaži termin"
        update.message.reply_text = AsyncMock()
        with (
            patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="employee")),
            patch("src.bot.child.show_services_for_booking") as mock,
        ):
            await on_menu_text(update, context)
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
            await on_menu_text(update, context)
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

    async def test_owner_requires_auth(self, update_context):
        update, context = update_context
        update.effective_user.id = 999
        with patch("src.bot.child.load_config") as mock_cfg:
            mock_cfg.return_value.bot.owner_id = 123
            await show_owner_appointments(update, context)
        update.message.reply_text.assert_not_called()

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
        text = update_msg.message.reply_text.call_args[0][0]
        assert "/dnevni_izvestaj" in text
        assert "/backup" in text

    async def test_settings_menu(self, update_msg):
        context = MagicMock()
        await show_owner_settings(update_msg, context)
        text = update_msg.message.reply_text.call_args[0][0]
        assert "/dodaj_zaposlenog" in text
        assert "/blokiraj" in text
        assert "/neradni_dan" in text
