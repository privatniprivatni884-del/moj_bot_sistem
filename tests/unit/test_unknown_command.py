from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from src.commands.wiring import cmd_unknown


async def test_unknown_localized_serbian():
    update = MagicMock()
    update.message = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    await cmd_unknown(update, context)
    text = update.message.reply_text.await_args.args[0]
    assert "Nepoznata komanda" in text
    assert "pomoc" in text


async def test_unknown_localized_english():
    update = MagicMock()
    update.message = AsyncMock()
    context = MagicMock()
    context.user_data = {"lang": "en"}
    await cmd_unknown(update, context)
    text = update.message.reply_text.await_args.args[0]
    assert "Unknown command" in text
    assert "/help" in text


async def test_unknown_replies_help_reference():
    update = MagicMock()
    update.message = AsyncMock()
    context = MagicMock()
    context.user_data = {"lang": "sr"}
    await cmd_unknown(update, context)
    text = update.message.reply_text.await_args.args[0]
    assert "/pomoc" in text
    assert "više informacija" in text
