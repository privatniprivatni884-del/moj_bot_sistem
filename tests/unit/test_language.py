from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from src.commands.languages import (
    DEFAULT_LANGUAGE,
    SUPPORTED_LANGUAGES,
    cmd_language,
    get_user_language,
)


def test_default_language_is_sr():
    assert DEFAULT_LANGUAGE == "sr"
    assert SUPPORTED_LANGUAGES == ["sr", "en"]


def test_get_user_language_returns_sr_when_no_lang():
    context = MagicMock()
    context.user_data = {}
    assert get_user_language(context) == "sr"


def test_get_user_language_returns_set_lang():
    context = MagicMock()
    context.user_data = {"lang": "en"}
    assert get_user_language(context) == "en"


def test_get_user_language_falls_back_on_unknown_lang():
    context = MagicMock()
    context.user_data = {"lang": "fr"}
    assert get_user_language(context) == "sr"


async def test_cmd_language_no_args_lists_available():
    update = MagicMock()
    update.message = AsyncMock()
    context = MagicMock()
    context.args = []
    await cmd_language(update, context)
    text = update.message.reply_text.await_args.args[0]
    assert "srpski" in text
    assert "engleski" in text


async def test_cmd_language_sets_english():
    update = MagicMock()
    update.message = AsyncMock()
    context = MagicMock()
    context.args = ["en"]
    context.user_data = {}
    await cmd_language(update, context)
    assert context.user_data["lang"] == "en"
    text = update.message.reply_text.await_args.args[0]
    assert "engleski" in text


async def test_cmd_language_unknown_lang_reports_error():
    update = MagicMock()
    update.message = AsyncMock()
    context = MagicMock()
    context.args = ["fr"]
    context.user_data = {}
    await cmd_language(update, context)
    text = update.message.reply_text.await_args.args[0]
    assert "Nepoznat jezik" in text
    assert "lang" not in context.user_data
