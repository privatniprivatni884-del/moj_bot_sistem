from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from telegram import ReplyKeyboardMarkup

from src.bot.child import CLIENT_KEYBOARD, MENU_HANDLERS, OWNER_KEYBOARD, on_menu_text


def _collect_keyboard_texts(kb: ReplyKeyboardMarkup) -> set[str]:
    return {btn.text for row in kb.keyboard for btn in row}


class TestKeyboards:
    def test_owner_keyboard_has_only_implemented_buttons(self):
        texts = _collect_keyboard_texts(OWNER_KEYBOARD)
        assert texts == {"📅 Zakaži termin", "❌ Otkaži termin"}

    def test_client_keyboard_has_only_implemented_buttons(self):
        texts = _collect_keyboard_texts(CLIENT_KEYBOARD)
        assert texts == {"📋 Usluge", "📅 Zakaži termin", "❌ Otkaži termin"}

    def test_all_keyboard_buttons_in_menu_handlers(self):
        owner = _collect_keyboard_texts(OWNER_KEYBOARD)
        client = _collect_keyboard_texts(CLIENT_KEYBOARD)
        all_texts = owner | client
        for t in all_texts:
            assert t in MENU_HANDLERS, f"{t} missing from MENU_HANDLERS"

    def test_all_menu_handlers_have_corresponding_keyboard_button(self):
        all_texts = _collect_keyboard_texts(OWNER_KEYBOARD) | _collect_keyboard_texts(CLIENT_KEYBOARD)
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
        with patch("src.bot.child.show_services_for_booking") as mock:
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
        with patch("src.bot.child.show_services") as mock:
            await on_menu_text(update, context)
        mock.assert_awaited_once_with(update, context)
