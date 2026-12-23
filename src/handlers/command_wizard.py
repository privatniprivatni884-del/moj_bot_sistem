from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.error import TelegramError

from src.services.guidance import resolve_role

logger = logging.getLogger(__name__)

STATE_KEY = "cmdw"


def _spec_for(command_id: str):
    from src.commands.registry import CommandRegistry
    from src.commands.spec_data_child import CHILD_COMMANDS

    return CommandRegistry(CHILD_COMMANDS).get(command_id)


def _wizard_keyboard() -> InlineKeyboardMarkup:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(BUTTON_LABELS["cancel_action"]["sr"], callback_data="cmdw:cancel")],
        ]
    )


def _confirm_keyboard() -> InlineKeyboardMarkup:
    from src.bot.child.ui_labels import BUTTON_LABELS

    return InlineKeyboardMarkup(
        [
            [InlineKeyboardButton(BUTTON_LABELS["confirm"]["sr"], callback_data="cmdw:confirm")],
            [
                InlineKeyboardButton(BUTTON_LABELS["back"]["sr"], callback_data="cmdw:backstep"),
                InlineKeyboardButton(BUTTON_LABELS["cancel_action"]["sr"], callback_data="cmdw:cancel"),
            ],
        ]
    )


def _command_intro(spec) -> str:
    help_text = (spec.help.get("sr") or "").strip()
    if not help_text:
        return ""
    lines = help_text.splitlines()
    out = [f"📌 {lines[0].strip()}"]
    for line in lines[1:]:
        line = line.strip()
        if line.startswith("Uzima:") and spec.params:
            out.append(f"Sledeći korak: {line[len('Uzima:'):].strip()}")
        elif line.startswith("Primer:"):
            out.append(f"Primer: {line[len('Primer:'):].strip()}")
    return "\n".join(out)


async def start_command_wizard(update, context, command_id: str) -> None:
    if update.callback_query is not None and await resolve_role(update, context) != "owner":
        await update.callback_query.answer("Nedovoljne privilegije.")
        return
    spec = _spec_for(command_id)
    if not spec or not spec.params:
        handler = spec.handler if spec else None
        if handler:
            intro = _command_intro(spec) if spec else ""
            if intro:
                await update.effective_message.reply_text(intro)
            context.args = []
            await handler(_message_update(update) if update.callback_query is not None else update, context)
        return
    inline_args = []
    if update.callback_query is None and isinstance(getattr(context, "args", None), list):
        inline_args = context.args
    required = [p for p in spec.params if p.get("required", True)]
    if len(inline_args) >= len(required):
        context.user_data.pop(STATE_KEY, None)
        await spec.handler(_message_update(update) if update.callback_query is not None else update, context)
        return

    values = {}
    for i, param in enumerate(spec.params):
        if i < len(inline_args):
            values[param["name"]] = inline_args[i]
    step = len(values)
    context.user_data[STATE_KEY] = {
        "command_id": command_id,
        "values": values,
        "step": step,
        "params": spec.params,
    }
    await _ask_field(update, context, spec.params[step], _command_intro(spec))


async def _ask_field(update, context, param: dict, intro: str = "") -> None:
    label = param["label"].get("sr", param["name"])
    optional = "" if param.get("required", True) else " (opciono)"
    text = f"{label}{optional}:"
    if intro:
        text = f"{intro}\n\n{text}"
    await update.effective_message.reply_text(
        text,
        reply_markup=_wizard_keyboard(),
    )


async def _ask_confirm(update, context) -> None:
    await update.effective_message.reply_text(
        "✅ Potvrdi / ◀️ Nazad (promeni poslednje polje) / ❌ Odustani",
        reply_markup=_confirm_keyboard(),
    )


async def handle_wizard_text(update, context) -> None:
    state = context.user_data.get(STATE_KEY)
    if not state:
        return
    from telegram.ext import ApplicationHandlerStop

    params = state["params"]
    step = state["step"]
    if step >= len(params):
        return
    param = params[step]
    value = update.message.text.strip()
    state["values"][param["name"]] = value
    state["step"] = step + 1
    if state["step"] >= len(params):
        await _ask_confirm(update, context)
    else:
        await _ask_field(update, context, params[state["step"]])
    raise ApplicationHandlerStop


async def _run_command(update, context, state: dict) -> None:
    spec = _spec_for(state["command_id"])
    context.user_data.pop(STATE_KEY, None)
    if not spec:
        return
    values = state["values"]
    args = [values[p["name"]] for p in state["params"]]
    context.args = args
    await spec.handler(update, context)


def _message_update(update) -> Update:
    query = update.callback_query
    runner = Update(update_id=update.update_id, message=query.message)
    runner._effective_user = query.from_user
    return runner


async def _exec_command(update, context, command_id: str) -> None:
    spec = _spec_for(command_id)
    if not spec:
        return
    intro = _command_intro(spec)
    if intro:
        await update.callback_query.message.reply_text(intro)
    context.args = []
    await spec.handler(_message_update(update), context)


async def handle_wizard_callback(update, context) -> None:
    query = update.callback_query
    if await resolve_role(update, context) != "owner":
        await query.answer("Nedovoljne privilegije.")
        return
    if query.data.startswith("cmdw:exec:") and query.message is None:
        await query.answer("Komanda nije dostupna ovde.")
        return
    try:
        await query.answer()
    except TelegramError as exc:
        # B3 (inkident 23.12): network/timeout na ack NE sme da sruši handler —
        # callback je mrtav za korisnika, ali akcija nastavlja (sesija se čuva).
        logger.warning(
            "query.answer failed (%s) — nastavljam bez ack-a", type(exc).__name__
        )
    if query.data == "cmdw:cancel":
        context.user_data.pop(STATE_KEY, None)
        await query.edit_message_text("Odustano.")
        return
    if query.data == "cmdw:confirm":
        state = context.user_data.get(STATE_KEY)
        if not state:
            return
        # Remove inline keyboard from confirmation message before executing
        await query.edit_message_reply_markup(reply_markup=None)
        await _run_command(_message_update(update), context, state)
        return
    if query.data == "cmdw:backstep":
        state = context.user_data.get(STATE_KEY)
        if not state:
            return
        params = state["params"]
        state["step"] = len(params) - 1
        await _ask_field(update, context, params[state["step"]])
        return
    if query.data.startswith("cmdw:exec:"):
        command_id = query.data[len("cmdw:exec:") :]
        await _exec_command(update, context, command_id)
        return
    command_id = query.data[len("cmdw:") :]
    await start_command_wizard(update, context, command_id)
