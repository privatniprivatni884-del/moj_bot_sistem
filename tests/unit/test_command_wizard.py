from unittest.mock import AsyncMock, MagicMock, patch

from src.handlers.command_wizard import start_command_wizard


async def test_wizard_1arg_asks_directly():
    update = MagicMock()
    update.effective_message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch(
            "src.handlers.command_wizard._spec_for",
            return_value=MagicMock(params=[{"name": "id", "label": {"sr": "ID", "en": "ID"}, "required": True, "type": "int"}]),
        ),
    ):
        await start_command_wizard(update, context, "remove_service")
    args = update.effective_message.reply_text.call_args[0][0]
    assert "ID" in args


async def test_wizard_2args_asks_first_field():
    update = MagicMock()
    update.effective_message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch(
            "src.handlers.command_wizard._spec_for",
            return_value=MagicMock(params=[
                {"name": "ime", "label": {"sr": "Ime", "en": "Name"}, "required": True, "type": "text"},
                {"name": "tg", "label": {"sr": "Telegram", "en": "Telegram"}, "required": False, "type": "telegram_id"},
            ]),
        ),
    ):
        await start_command_wizard(update, context, "add_employee")
    args = update.effective_message.reply_text.call_args[0][0]
    assert "Ime" in args
    assert context.user_data["cmdw"]["step"] == 0


async def test_start_command_wizard_callback_non_owner_denied():
    update = MagicMock()
    update.callback_query = MagicMock()
    update.callback_query.answer = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="client")),
        patch("src.handlers.command_wizard._spec_for") as mock_spec,
    ):
        await start_command_wizard(update, context, "remove_service")
    update.callback_query.answer.assert_awaited_once_with("Nedovoljne privilegije.")
    mock_spec.assert_not_called()


async def test_wizard_callback_cancel_clears_state():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    query.edit_message_text = AsyncMock()
    query.data = "cmdw:cancel"
    update = MagicMock()
    update.callback_query = query
    context = MagicMock()
    context.user_data = {"cmdw": {"step": 2}}
    with patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")):
        await handle_wizard_callback(update, context)
    assert context.user_data == {}
    query.edit_message_text.assert_awaited_once()


async def test_wizard_callback_exec_runs_handler_directly():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    query.message = MagicMock()
    query.from_user = MagicMock()
    update = MagicMock()
    update.update_id = 1
    update.callback_query = query
    update.callback_query.data = "cmdw:exec:list_services"
    context = MagicMock()
    context.user_data = {}
    spec = MagicMock()
    spec.params = []
    spec.handler = AsyncMock()
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch("src.handlers.command_wizard._spec_for", return_value=spec),
    ):
        await handle_wizard_callback(update, context)
    spec.handler.assert_awaited_once()
    assert context.args == []


async def test_wizard_callback_exec_unknown_command_is_noop():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    update = MagicMock()
    update.callback_query = query
    update.callback_query.data = "cmdw:exec:nepoznato"
    context = MagicMock()
    context.user_data = {}
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch("src.handlers.command_wizard._spec_for", return_value=None),
    ):
        await handle_wizard_callback(update, context)


async def test_wizard_callback_exec_without_message_answers():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    query.message = None
    update = MagicMock()
    update.callback_query = query
    update.callback_query.data = "cmdw:exec:list_services"
    context = MagicMock()
    context.user_data = {}
    spec = MagicMock()
    spec.params = []
    spec.handler = AsyncMock()
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch("src.handlers.command_wizard._spec_for", return_value=spec),
    ):
        await handle_wizard_callback(update, context)
    spec.handler.assert_not_awaited()
    query.answer.assert_any_call("Komanda nije dostupna ovde.")


async def test_wizard_callback_params_starts_wizard():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    update = MagicMock()
    update.callback_query = query
    update.callback_query.data = "cmdw:add_service"
    context = MagicMock()
    context.user_data = {}
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch("src.handlers.command_wizard.start_command_wizard", new=AsyncMock()) as mock_start,
    ):
        await handle_wizard_callback(update, context)
    mock_start.assert_awaited_once_with(update, context, "add_service")


async def test_wizard_callback_exec_non_owner_denied():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    query.message = MagicMock()
    update = MagicMock()
    update.update_id = 1
    update.callback_query = query
    update.callback_query.data = "cmdw:exec:remove_service"
    context = MagicMock()
    context.user_data = {}
    spec = MagicMock()
    spec.params = []
    spec.handler = AsyncMock()
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="client")),
        patch("src.handlers.command_wizard._spec_for", return_value=spec),
    ):
        await handle_wizard_callback(update, context)
    spec.handler.assert_not_awaited()
    query.answer.assert_awaited_once_with("Nedovoljne privilegije.")


async def test_wizard_callback_wizard_non_owner_denied():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    update = MagicMock()
    update.callback_query = query
    update.callback_query.data = "cmdw:add_service"
    context = MagicMock()
    context.user_data = {}
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="client")),
        patch("src.handlers.command_wizard.start_command_wizard", new=AsyncMock()) as mock_start,
    ):
        await handle_wizard_callback(update, context)
    mock_start.assert_not_awaited()
    query.answer.assert_awaited_once_with("Nedovoljne privilegije.")
