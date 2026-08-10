async def test_toggle_on_and_off():
    from unittest.mock import AsyncMock, MagicMock, patch

    from src.handlers.owner_worker import cmd_toggle_owner_worker

    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    sm = MagicMock()
    context.bot_data = {"_sessionmaker": sm, "_owner_db_id": 1}

    with (
        patch("src.handlers.owner_worker.get_owner_is_worker", new=AsyncMock(return_value=False)),
        patch("src.handlers.owner_worker.set_owner_is_worker", new=AsyncMock()) as mock_set,
    ):
        await cmd_toggle_owner_worker(update, context)
    mock_set.assert_awaited_once_with(sm, 1, True)
    text = update.message.reply_text.call_args[0][0]
    assert "radnički" in text.lower()


def test_sistemsko_button_uses_owner_is_worker_label():
    from src.bot.child.owner_menus import _owner_command_keyboard
    from src.bot.child.ui_labels import BUTTON_LABELS

    kb = _owner_command_keyboard("sistemsko")
    buttons = {btn.text: btn.callback_data for row in kb.inline_keyboard for btn in row}
    assert buttons[BUTTON_LABELS["owner_is_worker"]["sr"]] == "cmdw:exec:toggle_owner_worker"

