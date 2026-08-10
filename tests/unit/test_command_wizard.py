from unittest.mock import AsyncMock, MagicMock, patch

from src.handlers.command_wizard import start_command_wizard


async def test_wizard_1arg_asks_directly():
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    with patch(
        "src.handlers.command_wizard._spec_for",
        return_value=MagicMock(params=[{"name": "id", "label": {"sr": "ID", "en": "ID"}, "required": True, "type": "int"}]),
    ):
        await start_command_wizard(update, context, "remove_service")
    args = update.message.reply_text.call_args[0][0]
    assert "ID" in args


async def test_wizard_2args_asks_first_field():
    update = MagicMock()
    update.message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    with patch(
        "src.handlers.command_wizard._spec_for",
        return_value=MagicMock(params=[
            {"name": "ime", "label": {"sr": "Ime", "en": "Name"}, "required": True, "type": "text"},
            {"name": "tg", "label": {"sr": "Telegram", "en": "Telegram"}, "required": False, "type": "telegram_id"},
        ]),
    ):
        await start_command_wizard(update, context, "add_employee")
    args = update.message.reply_text.call_args[0][0]
    assert "Ime" in args
    assert context.user_data["cmdw"]["step"] == 0
