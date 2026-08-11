from __future__ import annotations

import re
from unittest.mock import AsyncMock, MagicMock, patch

from src.commands.languages import cmd_language, get_user_language
from src.commands.registry import registry
from src.commands.spec_data import MENU_LABELS


def test_help_text_localized():
    sr = registry.help_text("sr", is_owner=True)
    en = registry.help_text("en", is_owner=True)
    assert "/dodaj_uslugu" in sr
    assert "/add_service" in en
    assert "/dodaj_uslugu" not in en


def test_help_text_header_localized():
    sr = registry.help_text("sr", is_owner=True)
    en = registry.help_text("en", is_owner=True)
    assert sr.startswith("Dostupne komande:")
    assert en.startswith("Available commands:")


def test_help_text_filters_owner_commands():
    client_help = registry.help_text("sr", is_owner=False)
    assert "/dodaj_uslugu" not in client_help
    assert "/pomoc" in client_help


def test_menu_inverse_maps_all_labels():
    inv = registry.menu_inverse()
    assert inv[MENU_LABELS["sr"]["services"]] == "services"
    assert inv[MENU_LABELS["en"]["services"]] == "services"
    assert inv[MENU_LABELS["sr"]["book"]] == "book"
    assert inv[MENU_LABELS["en"]["podesavanja"]] == "podesavanja"


def test_menu_inverse_covers_every_menu_label():
    inv = registry.menu_inverse()
    for lang_labels in MENU_LABELS.values():
        for action, label in lang_labels.items():
            assert inv[label] == action


def test_build_menu_localized_per_language():
    sr = registry.build_menu("sr", "owner")
    en = registry.build_menu("en", "owner")
    sr_labels = {label for row in sr for label in row}
    en_labels = {label for row in en for label in row}
    assert MENU_LABELS["sr"]["termini"] in sr_labels
    assert MENU_LABELS["en"]["termini"] in en_labels
    assert sr_labels != en_labels


def test_build_menu_follows_role_layout():
    owner = registry.build_menu("sr", "owner")
    client = registry.build_menu("sr", "client")
    owner_labels = {label for row in owner for label in row}
    client_labels = {label for row in client for label in row}
    assert MENU_LABELS["sr"]["izvestaji"] in owner_labels
    assert MENU_LABELS["sr"]["izvestaji"] not in client_labels


async def test_cmd_language_sets_user_lang():
    update = MagicMock()
    update.message = AsyncMock()
    context = MagicMock()
    context.args = ["en"]
    context.user_data = {}
    await cmd_language(update, context)
    assert context.user_data["lang"] == "en"
    text = update.message.reply_text.await_args.args[0]
    assert "engleski" in text


async def test_cmd_language_refreshes_keyboard_after_change():
    update = MagicMock()
    update.message = AsyncMock()
    context = MagicMock()
    context.args = ["en"]
    context.user_data = {}
    context.bot_data = {"_bot_id": "config"}
    with patch("src.bot.child.handlers.send_language_keyboard", new=AsyncMock()) as mock_send:
        await cmd_language(update, context)
    mock_send.assert_awaited_once_with(update, context)


async def test_send_language_keyboard_uses_registry_menu():
    from src.bot.child.handlers import build_role_keyboard, send_language_keyboard

    update = MagicMock()
    update.message = AsyncMock()
    context = MagicMock()
    context.user_data = {"lang": "en"}
    with patch("src.bot.child.handlers.resolve_role", new=AsyncMock(return_value="owner")):
        await send_language_keyboard(update, context)
    update.message.reply_text.assert_awaited_once()
    kwargs = update.message.reply_text.call_args
    assert "engleski" not in kwargs[0][0]
    expected = {btn.text for row in build_role_keyboard("en", "owner").keyboard for btn in row}
    actual = {btn.text for row in kwargs[1]["reply_markup"].keyboard for btn in row}
    assert actual == expected
    assert MENU_LABELS["en"]["izvestaji"] in actual


async def test_help_menu_includes_all_commands_option():
    from src.handlers.guidance import cmd_help

    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    context = MagicMock()
    context.user_data = {}
    context.bot_data = {"_sessionmaker": None}
    with patch("src.handlers.guidance.resolve_role", new=AsyncMock(return_value="owner")):
        await cmd_help(update, context)
    kwargs = update.message.reply_text.call_args
    markup = str(kwargs[1]["reply_markup"])
    assert "help_all" in markup
    assert "Sve komande" in markup


async def test_help_callback_all_commands_shows_registry_help():
    from src.handlers.guidance import handle_help_callback

    update = MagicMock()
    update.callback_query = AsyncMock()
    update.callback_query.data = "help_all"
    update.effective_user = MagicMock()
    context = MagicMock()
    context.user_data = {}
    with patch("src.handlers.guidance.resolve_role", new=AsyncMock(return_value="owner")):
        await handle_help_callback(update, context)
    update.callback_query.answer.assert_awaited_once()
    update.callback_query.edit_message_text.assert_awaited_once()
    text = update.callback_query.edit_message_text.call_args[0][0]
    assert "/dodaj_uslugu" in text


async def test_help_callback_all_commands_client_filters_owner():
    from src.handlers.guidance import handle_help_callback

    update = MagicMock()
    update.callback_query = AsyncMock()
    update.callback_query.data = "help_all"
    update.effective_user = MagicMock()
    context = MagicMock()
    context.user_data = {}
    with patch("src.handlers.guidance.resolve_role", new=AsyncMock(return_value="client")):
        await handle_help_callback(update, context)
    text = update.callback_query.edit_message_text.call_args[0][0]
    assert "/dodaj_uslugu" not in text
    assert "/pomoc" in text


async def test_get_user_language_after_change():
    context = MagicMock()
    context.user_data = {"lang": "en"}
    assert get_user_language(context) == "en"


def test_all_child_commands_have_help_sr_and_en():
    from src.commands.spec_data_child import CHILD_COMMANDS

    for spec in CHILD_COMMANDS:
        assert spec.help.get("sr"), f"{spec.id} missing sr help"
        assert spec.help.get("en"), f"{spec.id} missing en help"


def test_child_command_help_has_no_emoji():
    from src.commands.spec_data_child import CHILD_COMMANDS

    emoji_re = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]")
    for spec in CHILD_COMMANDS:
        for lang in ("sr", "en"):
            assert not emoji_re.search(spec.help.get(lang, "")), (
                f"{spec.id} {lang} help contains emoji"
            )


def test_child_help_format_consistent():
    from src.commands.spec_data_child import CHILD_COMMANDS

    emoji = set(range(0x1F300, 0x1FAFF)) | {0x2764, 0xFE0F}
    for spec in CHILD_COMMANDS:
        for lang in ("sr", "en"):
            text = spec.help[lang]
            assert not any(ord(c) in emoji for c in text), f"{spec.id} {lang} has emoji"
            primer_prefix = "Primer: /" if lang == "sr" else "Example: /"
            primer_lines = [line for line in text.splitlines() if line.startswith(primer_prefix)]
            if primer_lines:
                example = primer_lines[0][len(primer_prefix):]
                assert example.startswith(spec.names[lang]), (
                    f"{spec.id} {lang} primer uses wrong command name"
                )


def test_help_text_under_telegram_limit():
    sr = registry.help_text("sr", is_owner=True)
    en = registry.help_text("en", is_owner=True)
    assert len(sr) <= 4096, f"sr help_text predugačka ({len(sr)})"
    assert len(en) <= 4096, f"en help_text predugačka ({len(en)})"
