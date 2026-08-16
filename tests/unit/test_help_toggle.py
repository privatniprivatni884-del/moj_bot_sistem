from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.commands.help_toggle import cmd_help_toggle
from src.services.help import is_help_enabled


@pytest.mark.asyncio
async def test_toggle_turns_off():
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    ctx = MagicMock()
    ctx.user_data = {}
    await cmd_help_toggle(update, ctx)
    assert is_help_enabled(ctx) is False
    update.message.reply_text.assert_awaited_once()
    assert "isključena" in update.message.reply_text.call_args[0][0]


@pytest.mark.asyncio
async def test_toggle_turns_on():
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    ctx = MagicMock()
    ctx.user_data = {"help_enabled": False}
    await cmd_help_toggle(update, ctx)
    assert is_help_enabled(ctx) is True
    update.message.reply_text.assert_awaited_once()
    assert "uključena" in update.message.reply_text.call_args[0][0]
