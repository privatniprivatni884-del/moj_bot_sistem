from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch


def _intro_spec(help_sr: str, params: list) -> SimpleNamespace:
    return SimpleNamespace(help={"sr": help_sr}, params=params)


async def _run_wizard(update, context, command_id):
    """FRESH import (B1 module-trap, debt-sweep Task 3): collection-time
    `start_command_wizard` pripada staroj generaciji modula (conftest
    clear_module_cache briše src.* pre svakog testa) — patch-ovi
    ("src.handlers.command_wizard.resolve_role"/"_spec_for") ciljaju novu
    generaciju i na staru NE DELUJÍ → realan resolve_role dobija MagicMock
    bot_data → FNF. Helper uvek dobija tekuću generaciju."""
    from src.handlers.command_wizard import start_command_wizard

    await start_command_wizard(update, context, command_id)


def test_command_intro_full():
    from src.handlers.command_wizard import _command_intro

    spec = _intro_spec(
        "Dodaje novu uslugu u ponudu.\nUzima: <naziv> <trajanje_min> <cena> [opis]\nPrimer: /dodaj_uslugu Šišanje 30 1500",
        [1, 2, 3, 4],
    )
    assert _command_intro(spec) == (
        "📌 Dodaje novu uslugu u ponudu.\n"
        "Sledeći korak: <naziv> <trajanje_min> <cena> [opis]\n"
        "Primer: /dodaj_uslugu Šišanje 30 1500"
    )


def test_command_intro_description_only():
    from src.handlers.command_wizard import _command_intro

    spec = _intro_spec("Prikazuje listu klijenata.", [])
    assert _command_intro(spec) == "📌 Prikazuje listu klijenata."


def test_command_intro_empty_help_returns_empty():
    from src.handlers.command_wizard import _command_intro

    assert _command_intro(_intro_spec("", [1])) == ""


def test_command_intro_skips_uzima_without_params_keeps_primer():
    from src.handlers.command_wizard import _command_intro

    spec = _intro_spec(
        "Postavlja period neradnih dana.\nUzima: <od> <do>\nPrimer: /neradni_period 2026-08-15 2026-08-20",
        [],
    )
    assert _command_intro(spec) == (
        "📌 Postavlja period neradnih dana.\n"
        "Primer: /neradni_period 2026-08-15 2026-08-20"
    )


async def test_wizard_first_field_includes_intro():
    update = MagicMock()
    update.effective_message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    spec = MagicMock(
        params=[
            {"name": "ime", "label": {"sr": "Ime", "en": "Name"}, "required": True, "type": "text"},
            {"name": "tg", "label": {"sr": "Telegram", "en": "Telegram"}, "required": False, "type": "telegram_id"},
        ],
        help={"sr": "Dodaje zaposlenog.\nUzima: <ime> <tg>\nPrimer: /dodaj_zaposlenog Marko 123"},
    )
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch("src.handlers.command_wizard._spec_for", return_value=spec),
    ):
        await _run_wizard(update, context, "add_employee")
    text = update.effective_message.reply_text.call_args[0][0]
    assert "📌 Dodaje zaposlenog." in text
    assert "Sledeći korak: <ime> <tg>" in text
    assert text.endswith("Ime:")
    assert "\n\n" in text


async def test_wizard_1arg_asks_directly():
    update = MagicMock()
    update.effective_message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch(
            "src.handlers.command_wizard._spec_for",
            return_value=MagicMock(params=[{"name": "id", "label": {"sr": "ID", "en": "ID"}, "required": True, "type": "int"}], help={"sr": "Opis."}),
        ),
    ):
        await _run_wizard(update, context, "remove_service")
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
            ], help={"sr": "Opis."}),
        ),
    ):
        await _run_wizard(update, context, "add_employee")
    args = update.effective_message.reply_text.call_args[0][0]
    assert "Ime" in args
    assert context.user_data["cmdw"]["step"] == 0


async def test_start_wizard_all_inline_args_runs_handler_directly():
    update = MagicMock()
    update.effective_message.reply_text = AsyncMock()
    update.callback_query = None
    context = MagicMock()
    context.user_data = {}
    context.args = ["Šišanje", "30", "1500", "opis"]
    spec = MagicMock(
        params=[
            {"name": "naziv", "label": {"sr": "Naziv", "en": "Name"}, "required": True, "type": "text"},
            {"name": "trajanje_min", "label": {"sr": "Trajanje", "en": "Duration"}, "required": True, "type": "int"},
            {"name": "cena", "label": {"sr": "Cena", "en": "Price"}, "required": True, "type": "int"},
            {"name": "opis", "label": {"sr": "Opis", "en": "Description"}, "required": False, "type": "text"},
        ],
        help={"sr": "Dodaje uslugu.\nUzima: <naziv> <trajanje_min> <cena> [opis]\nPrimer: /dodaj_uslugu Šišanje 30 1500"},
    )
    spec.handler = AsyncMock()
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch("src.handlers.command_wizard._spec_for", return_value=spec),
    ):
        await _run_wizard(update, context, "add_service")
    spec.handler.assert_awaited_once()
    assert context.args == ["Šišanje", "30", "1500", "opis"]
    assert context.user_data == {}
    update.effective_message.reply_text.assert_not_awaited()


async def test_start_wizard_partial_inline_args_seeds_and_asks_missing():
    update = MagicMock()
    update.effective_message.reply_text = AsyncMock()
    update.callback_query = None
    context = MagicMock()
    context.user_data = {}
    context.args = ["Šišanje"]
    spec = MagicMock(
        params=[
            {"name": "naziv", "label": {"sr": "Naziv", "en": "Name"}, "required": True, "type": "text"},
            {"name": "trajanje_min", "label": {"sr": "Trajanje", "en": "Duration"}, "required": True, "type": "int"},
        ],
        help={"sr": "Dodaje uslugu.\nUzima: <naziv> <trajanje_min>\nPrimer: /dodaj_uslugu Šišanje 30"},
    )
    spec.handler = AsyncMock()
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch("src.handlers.command_wizard._spec_for", return_value=spec),
    ):
        await _run_wizard(update, context, "add_service")
    state = context.user_data["cmdw"]
    assert state["values"] == {"naziv": "Šišanje"}
    assert state["step"] == 1
    reply = update.effective_message.reply_text.call_args[0][0]
    assert "Trajanje" in reply
    spec.handler.assert_not_awaited()


async def test_start_wizard_callback_non_owner_denied():
    update = MagicMock()
    update.callback_query = MagicMock()
    update.callback_query.answer = AsyncMock()
    context = MagicMock()
    context.user_data = {}
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="client")),
        patch("src.handlers.command_wizard._spec_for") as mock_spec,
    ):
        await _run_wizard(update, context, "remove_service")
    update.callback_query.answer.assert_awaited_once_with("Nedovoljne privilegije.")
    mock_spec.assert_not_called()


_PARAMS_BLOCK = [
    {"name": "telegram_id", "label": {"sr": "Telegram ID korisnika", "en": "User Telegram ID"}, "required": True, "type": "telegram_id"},
    {"name": "razlog", "label": {"sr": "Razlog (opciono)", "en": "Reason (optional)"}, "required": False, "type": "text"},
]


async def test_wizard_last_field_shows_confirm_instead_of_executing():
    import pytest
    from telegram.ext import ApplicationHandlerStop

    from src.handlers.command_wizard import handle_wizard_text

    update = MagicMock()
    update.message.text = "12345"
    update.effective_message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {
        "cmdw": {
            "command_id": "block",
            "values": {"telegram_id": "12345"},
            "step": 1,
            "params": _PARAMS_BLOCK,
        }
    }
    with pytest.raises(ApplicationHandlerStop):
        await handle_wizard_text(update, context)
    assert context.user_data["cmdw"]["step"] == 2
    reply = update.effective_message.reply_text.call_args[0][0]
    assert "Potvrdi" in reply
    assert "Nazad" in reply
    assert "Odustani" in reply


async def test_wizard_exec_sends_intro_before_handler():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    query.message = MagicMock()
    query.message.reply_text = AsyncMock()
    query.from_user = MagicMock()
    update = MagicMock()
    update.update_id = 1
    update.callback_query = query
    update.callback_query.data = "cmdw:exec:list_services"
    context = MagicMock()
    context.user_data = {}
    spec = MagicMock(
        params=[],
        handler=AsyncMock(),
        help={"sr": "Prikazuje listu aktivnih usluga."},
    )
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch("src.handlers.command_wizard._spec_for", return_value=spec),
    ):
        await handle_wizard_callback(update, context)
    query.message.reply_text.assert_awaited_once_with("📌 Prikazuje listu aktivnih usluga.")
    spec.handler.assert_awaited_once()
    assert context.args == []


async def test_wizard_confirm_runs_handler_with_collected_args():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    # B2 (debt-sweep Task 3): command_wizard.py:192 await-uje
    # edit_message_reply_markup pre exec-a (uklanjanje inline tastera) —
    # async seam MORA biti AsyncMock (MagicMock → "can't be awaited").
    query.edit_message_reply_markup = AsyncMock()
    query.message = MagicMock()
    query.from_user = MagicMock()
    query.data = "cmdw:confirm"
    update = MagicMock()
    update.update_id = 1
    update.callback_query = query
    context = MagicMock()
    context.user_data = {
        "cmdw": {
            "command_id": "block",
            "values": {"telegram_id": "12345", "razlog": "spam"},
            "step": 2,
            "params": _PARAMS_BLOCK,
        }
    }
    spec = MagicMock()
    spec.handler = AsyncMock()
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")),
        patch("src.handlers.command_wizard._spec_for", return_value=spec),
    ):
        await handle_wizard_callback(update, context)
    spec.handler.assert_awaited_once()
    assert context.args == ["12345", "spam"]
    assert context.user_data == {}


async def test_wizard_backstep_returns_to_last_field_keeping_values():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    query.data = "cmdw:backstep"
    update = MagicMock()
    update.callback_query = query
    update.effective_message.reply_text = AsyncMock()
    context = MagicMock()
    context.user_data = {
        "cmdw": {
            "command_id": "block",
            "values": {"telegram_id": "12345", "razlog": "spam"},
            "step": 2,
            "params": _PARAMS_BLOCK,
        }
    }
    with patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="owner")):
        await handle_wizard_callback(update, context)
    state = context.user_data["cmdw"]
    assert state["step"] == 1
    assert state["values"] == {"telegram_id": "12345", "razlog": "spam"}
    reply = update.effective_message.reply_text.call_args[0][0]
    assert "Razlog" in reply


async def test_wizard_confirm_non_owner_denied():
    from src.handlers.command_wizard import handle_wizard_callback

    query = MagicMock()
    query.answer = AsyncMock()
    query.data = "cmdw:confirm"
    update = MagicMock()
    update.callback_query = query
    context = MagicMock()
    context.user_data = {"cmdw": {"step": 2}}
    spec = MagicMock()
    spec.handler = AsyncMock()
    with (
        patch("src.handlers.command_wizard.resolve_role", new=AsyncMock(return_value="client")),
        patch("src.handlers.command_wizard._spec_for", return_value=spec),
    ):
        await handle_wizard_callback(update, context)
    spec.handler.assert_not_awaited()
    query.answer.assert_awaited_once_with("Nedovoljne privilegije.")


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
    query.message.reply_text = AsyncMock()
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
    spec.help = {"sr": "Opis"}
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


async def test_modify_day_spec_has_params():
    from src.commands.spec_data_child import CHILD_COMMANDS

    spec = next(s for s in CHILD_COMMANDS if s.id == "modify_day")
    assert [p["name"] for p in spec.params] == ["datum", "od", "do"]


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


async def test_wizard_callback_query_answer_timeout_does_not_raise():
    """B3: query.answer network greška NE sme da sruši handler (inkident 11:03:
    TimedOut u handle_wizard_callback → wizard sesija izgubljena → usluga upisana
    samo u memoriji → korisnik video 'Dodato' ali DB red nikad nije committ-ovan)."""
    from telegram.error import TimedOut

    from src.handlers.command_wizard import handle_wizard_callback

    update = MagicMock()
    query = MagicMock()
    query.answer = AsyncMock(side_effect=TimedOut("timeout"))
    query.data = "cmdw:cancel"
    query.edit_message_text = AsyncMock()
    update.callback_query = query
    context = MagicMock()
    context.user_data = {}
    with patch(
        "src.handlers.command_wizard.resolve_role",
        new=AsyncMock(return_value="owner"),
    ):
        await handle_wizard_callback(update, context)
    query.edit_message_text.assert_awaited_once()
