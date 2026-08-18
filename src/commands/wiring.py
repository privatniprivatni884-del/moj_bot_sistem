from __future__ import annotations

from telegram.ext import CommandHandler, MessageHandler, filters

from src.commands.languages import SUPPORTED_LANGUAGES
from src.commands.spec_data import registry
from src.decorators.owner_check import require_owner


def _wizard_handler(spec):
    async def handler(update, context):
        from src.handlers.command_wizard import start_command_wizard

        await start_command_wizard(update, context, spec.id)

    return handler


def _mk_handler(spec):
    names = [spec.names[lang] for lang in SUPPORTED_LANGUAGES] + spec.aliases
    handler = spec.handler
    if spec.params:
        handler = _wizard_handler(spec)
    if spec.owner_only:
        handler = require_owner(handler)
    return CommandHandler(names, handler)


def register_commands(application, bot: str) -> None:
    for spec in registry.for_bot(bot):
        if spec.conversation:
            continue
        application.add_handler(_mk_handler(spec))


async def cmd_unknown(update, context):
    from src.commands.languages import get_user_language

    lang = get_user_language(context)
    text = {"sr": "Nepoznata komanda. Ukoliko vam je poruka nepoznata, za više informacija pogledajte /pomoc.",
            "en": "Unknown command. If the message is unknown to you, see /help for more information."}.get(lang, "Nepoznata komanda. Ukoliko vam je poruka nepoznata, za više informacija pogledajte /pomoc.")
    await update.message.reply_text(text)


def register_unknown_command(application) -> None:
    application.add_handler(
        MessageHandler(filters.COMMAND, cmd_unknown), group=10
    )
