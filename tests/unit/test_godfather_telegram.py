from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CommandHandler, ConversationHandler

from src.commands.registry import registry
from src.godfather.telegram import register_handlers


class FakeApp:
    def __init__(self):
        self.handlers = []

    def add_handler(self, h, group=0):
        self.handlers.append(h)


def _mk_update(text=""):
    update = MagicMock()
    update.effective_user.id = 42
    update.message.text = text
    update.message.reply_text = AsyncMock()
    return update


def _mk_context():
    app = MagicMock()
    app.bot_data = {"owner_id": 42, "db_cfg": MagicMock()}
    context = MagicMock()
    context.application = app
    context.user_data = {}
    return context


def test_godfather_commands_registered():
    app = FakeApp()
    register_handlers(app)
    names = set()
    for h in app.handlers:
        if hasattr(h, "commands"):
            names.update(h.commands)
    assert "pregled" in names and "dashboard" in names
    assert "lista_botova" in names
    fallback_names = set()
    for h in app.handlers:
        if isinstance(h, ConversationHandler):
            for f in h.fallbacks:
                fallback_names.update(f.commands)
    assert "otkazi" in fallback_names and "cancel" in fallback_names


def test_conversation_entry_points_use_registry_names():
    assert "promeni_rezim" in registry.names("toggle_father")
    assert "propagiraj" in registry.names("propagate")


def test_conversation_commands_not_plain_commandhandlers():
    app = FakeApp()
    register_handlers(app)
    plain: set[str] = set()
    for h in app.handlers:
        if isinstance(h, CommandHandler):
            plain.update(h.commands)
    for cid in ("toggle_father", "propagate", "cancel"):
        for name in registry.names(cid):
            assert name not in plain, name


def test_conversation_entry_points_are_conversationhandlers():
    app = FakeApp()
    register_handlers(app)
    for cid in ("toggle_father", "propagate"):
        first_name = registry.names(cid)[0]
        conv = [
            h
            for h in app.handlers
            if isinstance(h, ConversationHandler)
            and any(first_name in ep.commands for ep in h.entry_points)
        ]
        assert conv, f"nema ConversationHandler za {first_name}"


def test_bot_commands_registered():
    app = FakeApp()
    register_handlers(app)
    names = set()
    for h in app.handlers:
        if hasattr(h, "commands"):
            names.update(h.commands)
        if isinstance(h, ConversationHandler):
            for ep in h.entry_points:
                names.update(ep.commands)
    assert "kreiraj_bot" in names
    assert "publikuj_profil" in names
    assert "profil" in names and "profile" in names


def test_bot_commands_registry_names():
    assert "kreiraj_bot" in registry.names("create_bot")
    assert "publikuj_profil" in registry.names("publish_profile")
    assert "profil" in registry.names("bot_profile")


def test_bot_conversation_commands_not_plain():
    app = FakeApp()
    register_handlers(app)
    plain: set[str] = set()
    for h in app.handlers:
        if isinstance(h, CommandHandler):
            plain.update(h.commands)
    for cid in ("create_bot", "publish_profile"):
        for name in registry.names(cid):
            assert name not in plain, name


def test_profile_is_plain_command_handler():
    app = FakeApp()
    register_handlers(app)
    plain: set[str] = set()
    for h in app.handlers:
        if isinstance(h, CommandHandler):
            plain.update(h.commands)
    assert "profil" in plain
    assert "profile" in plain


def test_bot_conversation_entry_points_are_conversationhandlers():
    app = FakeApp()
    register_handlers(app)
    for cid in ("create_bot", "publish_profile"):
        first_name = registry.names(cid)[0]
        conv = [
            h
            for h in app.handlers
            if isinstance(h, ConversationHandler)
            and any(first_name in ep.commands for ep in h.entry_points)
        ]
        assert conv, f"nema ConversationHandler za {first_name}"


async def test_cmd_kreiraj_bot_start_asks_template():
    from src.godfather.telegram.confirm import ASK_CREATE_TEMPLATE, cmd_kreiraj_bot_start

    update = _mk_update()
    context = _mk_context()
    state = await cmd_kreiraj_bot_start(update, context)
    assert state == ASK_CREATE_TEMPLATE
    text = update.message.reply_text.await_args.args[0]
    assert "template" in text.lower()


async def test_cmd_kreiraj_bot_start_requires_owner():
    from src.godfather.telegram.confirm import cmd_kreiraj_bot_start

    update = _mk_update()
    update.effective_user.id = 999
    context = _mk_context()
    with pytest.raises(Exception):
        await cmd_kreiraj_bot_start(update, context)
    update.message.reply_text.assert_not_awaited()


async def test_cmd_kreiraj_bot_full_wizard_flow():
    from src.godfather.telegram.confirm import (
        ASK_CREATE_BOT_ID,
        ASK_CREATE_HOSTING,
        ASK_CREATE_OWNER,
        ASK_CREATE_TEMPLATE,
        ASK_CREATE_TOKEN,
        CONFIRM_CREATE,
        ConversationHandler,
        cmd_kreiraj_bot_bot_id,
        cmd_kreiraj_bot_confirm,
        cmd_kreiraj_bot_hosting,
        cmd_kreiraj_bot_owner,
        cmd_kreiraj_bot_start,
        cmd_kreiraj_bot_template,
        cmd_kreiraj_bot_token,
    )

    context = _mk_context()
    assert await cmd_kreiraj_bot_start(_mk_update(), context) == ASK_CREATE_TEMPLATE
    assert await cmd_kreiraj_bot_template(_mk_update("frizer"), context) == ASK_CREATE_BOT_ID
    assert await cmd_kreiraj_bot_bot_id(_mk_update("frizer-1"), context) == ASK_CREATE_OWNER
    assert await cmd_kreiraj_bot_owner(_mk_update("42"), context) == ASK_CREATE_TOKEN
    assert await cmd_kreiraj_bot_token(_mk_update("tok123"), context) == ASK_CREATE_HOSTING
    assert await cmd_kreiraj_bot_hosting(_mk_update(""), context) == CONFIRM_CREATE
    with patch(
        "src.services.bot_publisher.create_bot",
        AsyncMock(return_value={"success": True, "bot_id": "frizer-1"}),
    ) as mock_create:
        assert await cmd_kreiraj_bot_confirm(_mk_update("da"), context) == ConversationHandler.END
    assert context.user_data == {}
    mock_create.assert_awaited_once()


async def test_cmd_kreiraj_bot_template_rejects_empty():
    from src.godfather.telegram.confirm import ASK_CREATE_TEMPLATE, cmd_kreiraj_bot_template

    update = _mk_update("   ")
    context = _mk_context()
    state = await cmd_kreiraj_bot_template(update, context)
    assert state == ASK_CREATE_TEMPLATE


async def test_cmd_kreiraj_bot_owner_rejects_non_int():
    from src.godfather.telegram.confirm import ASK_CREATE_OWNER, cmd_kreiraj_bot_owner

    update = _mk_update("abc")
    context = _mk_context()
    state = await cmd_kreiraj_bot_owner(update, context)
    assert state == ASK_CREATE_OWNER


async def test_cmd_kreiraj_bot_confirm_generates_bot_id_when_empty():
    from src.godfather.telegram.confirm import cmd_kreiraj_bot_confirm

    update = _mk_update("da")
    context = _mk_context()
    context.user_data = {
        "kreiraj_template": "frizer",
        "kreiraj_bot_id": "",
        "kreiraj_owner_id": 42,
        "kreiraj_token": "tok123",
        "kreiraj_hosting": "client",
    }
    with (
        patch("src.services.bot_publisher.generate_bot_id", return_value="gen-123"),
        patch(
            "src.services.bot_publisher.create_bot",
            AsyncMock(return_value={"success": True, "bot_id": "gen-123"}),
        ) as mock_create,
    ):
        state = await cmd_kreiraj_bot_confirm(update, context)
    assert state == ConversationHandler.END
    assert mock_create.await_args.args[0] == "gen-123"


async def test_cmd_kreiraj_bot_confirm_aborts_on_non_da():
    from src.godfather.telegram.confirm import cmd_kreiraj_bot_confirm

    update = _mk_update("ne")
    context = _mk_context()
    context.user_data = {"kreiraj_template": "frizer", "kreiraj_owner_id": 42, "kreiraj_token": "t"}
    state = await cmd_kreiraj_bot_confirm(update, context)
    assert state == ConversationHandler.END
    text = update.message.reply_text.await_args.args[0]
    assert "Otkazano" in text


async def test_cmd_kreiraj_bot_confirm_missing_data_error():
    from src.godfather.telegram.confirm import cmd_kreiraj_bot_confirm

    update = _mk_update("da")
    context = _mk_context()
    context.user_data = {}
    state = await cmd_kreiraj_bot_confirm(update, context)
    assert state == ConversationHandler.END
    text = update.message.reply_text.await_args.args[0]
    assert "nedostaju" in text


async def test_cmd_kreiraj_bot_confirm_template_not_found():
    from src.godfather.telegram.confirm import cmd_kreiraj_bot_confirm

    update = _mk_update("da")
    context = _mk_context()
    context.user_data = {
        "kreiraj_template": "nepostojeci",
        "kreiraj_bot_id": "b1",
        "kreiraj_owner_id": 42,
        "kreiraj_token": "tok123",
        "kreiraj_hosting": "client",
    }
    with patch(
        "src.services.bot_publisher.create_bot",
        AsyncMock(side_effect=FileNotFoundError("Template 'nepostojeci' not found")),
    ):
        state = await cmd_kreiraj_bot_confirm(update, context)
    assert state == ConversationHandler.END
    text = update.message.reply_text.await_args.args[0]
    assert "Greška pri kreiranju bota" in text
    assert "nepostojeci" in text
    assert context.user_data == {}


async def test_cmd_kreiraj_bot_confirm_generic_error():
    from src.godfather.telegram.confirm import cmd_kreiraj_bot_confirm

    update = _mk_update("da")
    context = _mk_context()
    context.user_data = {
        "kreiraj_template": "frizer",
        "kreiraj_bot_id": "b1",
        "kreiraj_owner_id": 42,
        "kreiraj_token": "tok123",
        "kreiraj_hosting": "client",
    }
    with patch(
        "src.services.bot_publisher.create_bot",
        AsyncMock(side_effect=RuntimeError("boom")),
    ):
        state = await cmd_kreiraj_bot_confirm(update, context)
    assert state == ConversationHandler.END
    text = update.message.reply_text.await_args.args[0]
    assert "Greška pri kreiranju bota" in text
    assert "boom" not in text
    assert context.user_data == {}


async def test_cmd_kreiraj_bot_confirm_shows_409_error():
    from src.godfather.telegram.confirm import cmd_kreiraj_bot_confirm

    update = _mk_update("da")
    context = _mk_context()
    context.user_data = {
        "kreiraj_template": "frizer",
        "kreiraj_bot_id": "dup",
        "kreiraj_owner_id": 42,
        "kreiraj_token": "tok123",
        "kreiraj_hosting": "client",
    }
    with patch(
        "src.services.bot_publisher.create_bot",
        AsyncMock(return_value={"success": False, "error": "bot_id već postoji", "code": 409}),
    ):
        state = await cmd_kreiraj_bot_confirm(update, context)
    assert state == ConversationHandler.END
    text = update.message.reply_text.await_args.args[0]
    assert "bot_id već postoji" in text


async def test_cmd_publikuj_profil_full_wizard_flow():
    from src.godfather.telegram.confirm import (
        ASK_PUBLISH_BOT_ID,
        ASK_PUBLISH_EMPLOYEES,
        ASK_PUBLISH_OWNER,
        ASK_PUBLISH_TEMPLATE,
        CONFIRM_PUBLISH,
        ConversationHandler,
        cmd_publikuj_profil_bot_id,
        cmd_publikuj_profil_confirm,
        cmd_publikuj_profil_employees,
        cmd_publikuj_profil_owner,
        cmd_publikuj_profil_start,
        cmd_publikuj_profil_template,
    )

    context = _mk_context()
    assert await cmd_publikuj_profil_start(_mk_update(), context) == ASK_PUBLISH_BOT_ID
    assert await cmd_publikuj_profil_bot_id(_mk_update("frizer-1"), context) == ASK_PUBLISH_TEMPLATE
    assert await cmd_publikuj_profil_template(_mk_update("frizer"), context) == ASK_PUBLISH_OWNER
    assert await cmd_publikuj_profil_owner(_mk_update("42"), context) == ASK_PUBLISH_EMPLOYEES
    assert (
        await cmd_publikuj_profil_employees(_mk_update("Ana:11\nMarko"), context)
        == CONFIRM_PUBLISH
    )
    with patch(
        "src.services.bot_publisher.publish_profile",
        AsyncMock(return_value={"services_created": 3, "owner": 42, "employees": ["Ana", "Marko"]}),
    ) as mock_publish:
        assert (
            await cmd_publikuj_profil_confirm(_mk_update("da"), context)
            == ConversationHandler.END
        )
    assert context.user_data == {}
    mock_publish.assert_awaited_once()
    args = mock_publish.await_args.args
    assert args[0] == "frizer-1"
    assert args[1] == 42
    assert args[2] == "frizer"


async def test_cmd_publikuj_profil_employees_skip_sets_none():
    from src.godfather.telegram.confirm import (
        CONFIRM_PUBLISH,
        cmd_publikuj_profil_employees,
    )

    update = _mk_update("preskoci")
    context = _mk_context()
    context.user_data = {"publish_bot_id": "x", "publish_template": "f", "publish_owner_id": 1}
    state = await cmd_publikuj_profil_employees(update, context)
    assert state == CONFIRM_PUBLISH
    assert context.user_data["publish_employees"] is None


async def test_cmd_publikuj_profil_bot_id_rejects_empty():
    from src.godfather.telegram.confirm import ASK_PUBLISH_BOT_ID, cmd_publikuj_profil_bot_id

    update = _mk_update("")
    context = _mk_context()
    state = await cmd_publikuj_profil_bot_id(update, context)
    assert state == ASK_PUBLISH_BOT_ID


async def test_cmd_publikuj_profil_confirm_template_not_found():
    from src.godfather.telegram.confirm import cmd_publikuj_profil_confirm

    update = _mk_update("da")
    context = _mk_context()
    context.user_data = {
        "publish_bot_id": "frizer-1",
        "publish_template": "nepostojeci",
        "publish_owner_id": 42,
        "publish_employees": None,
    }
    with patch(
        "src.services.bot_publisher.publish_profile",
        AsyncMock(side_effect=FileNotFoundError("Template 'nepostojeci' not found")),
    ):
        state = await cmd_publikuj_profil_confirm(update, context)
    assert state == ConversationHandler.END
    text = update.message.reply_text.await_args.args[0]
    assert "Greška pri publikovanju profila" in text
    assert "nepostojeci" in text
    assert context.user_data == {}


async def test_cmd_publikuj_profil_confirm_unknown_bot_id():
    from src.godfather.telegram.confirm import cmd_publikuj_profil_confirm

    update = _mk_update("da")
    context = _mk_context()
    context.user_data = {
        "publish_bot_id": "los-bot",
        "publish_template": "frizer",
        "publish_owner_id": 42,
        "publish_employees": None,
    }
    with patch(
        "src.services.bot_publisher.publish_profile",
        AsyncMock(side_effect=RuntimeError('schema "los_bot" does not exist')),
    ):
        state = await cmd_publikuj_profil_confirm(update, context)
    assert state == ConversationHandler.END
    text = update.message.reply_text.await_args.args[0]
    assert "Greška pri publikovanju profila" in text
    assert "ne postoji" in text
    assert "los-bot" in text
    assert context.user_data == {}


async def test_cmd_publikuj_profil_confirm_generic_error():
    from src.godfather.telegram.confirm import cmd_publikuj_profil_confirm

    update = _mk_update("da")
    context = _mk_context()
    context.user_data = {
        "publish_bot_id": "frizer-1",
        "publish_template": "frizer",
        "publish_owner_id": 42,
        "publish_employees": None,
    }
    with patch(
        "src.services.bot_publisher.publish_profile",
        AsyncMock(side_effect=RuntimeError("boom")),
    ):
        state = await cmd_publikuj_profil_confirm(update, context)
    assert state == ConversationHandler.END
    text = update.message.reply_text.await_args.args[0]
    assert "Greška pri publikovanju profila" in text
    assert "boom" not in text
    assert context.user_data == {}


async def test_cmd_profil_displays_profile():
    from src.godfather.telegram.handlers import cmd_profil

    update = _mk_update()
    context = _mk_context()
    context.args = ["frizer-1"]
    profile = {
        "owner": {"telegram_id": 42, "name": "Owner 42"},
        "employees": ["Ana", "Marko"],
        "services": [{"name": "Brada", "duration_minutes": 15, "price": 10.0}],
    }
    with patch(
        "src.services.bot_publisher.get_profile",
        AsyncMock(return_value=profile),
    ) as mock_get:
        await cmd_profil(update, context)
    mock_get.assert_awaited_once()
    assert mock_get.await_args.args[0] == "frizer-1"
    text = update.message.reply_text.await_args.args[0]
    assert "Owner 42" in text
    assert "Ana" in text
    assert "Brada" in text


async def test_cmd_profil_requires_arg():
    from src.godfather.telegram.handlers import cmd_profil

    update = _mk_update()
    context = _mk_context()
    context.args = []
    await cmd_profil(update, context)
    text = update.message.reply_text.await_args.args[0]
    assert "Koristi: /profil" in text


async def test_cmd_profil_error_when_get_profile_raises():
    from src.godfather.telegram.handlers import cmd_profil

    update = _mk_update()
    context = _mk_context()
    context.args = ["los-bot"]
    with patch(
        "src.services.bot_publisher.get_profile",
        AsyncMock(side_effect=RuntimeError("schema ne postoji")),
    ):
        await cmd_profil(update, context)
    text = update.message.reply_text.await_args.args[0]
    assert "schema ne postoji" in text
