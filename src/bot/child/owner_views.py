from __future__ import annotations

from src.bot.child.owner_menus import _owner_command_keyboard

_OWNER_SUBMENU_TITLE = {
    "termini": "📅 Termini",
    "usluge": "🛠 Usluge",
    "izvestaji": "📊 Izveštaji",
    "podesavanja": "⚙️ Podešavanja",
}


def _owner_commands_text(categories: list[str]) -> str:
    from src.commands.spec_data_child import CHILD_COMMANDS

    lines = []
    for spec in CHILD_COMMANDS:
        if not spec.owner_only:
            continue
        if spec.category not in categories:
            continue
        name = spec.names.get("sr")
        desc = (spec.help.get("sr") or "").split("\n")[0]
        lines.append(f"/{name} — {desc}" if desc else f"/{name}")
    return "\n".join(lines)


async def _show_owner_section(update, context, section: str) -> None:
    kb = _owner_command_keyboard(section)
    if kb is None:
        await update.message.reply_text("Nema komandi u ovoj sekciji.")
        return
    title = _OWNER_SUBMENU_TITLE.get(section, section)
    await update.message.reply_text(f"{title}:", reply_markup=kb)
