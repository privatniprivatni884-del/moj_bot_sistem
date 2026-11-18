# src/father/routes/fallback_helpers.py
"""Helper functions for fallback route - extracted to keep fallback.py under 400 lines."""
from __future__ import annotations

import re

_ROLE_PROMPTS = {
    "owner": (
        "Ti si asistent za VLASNIKA malog biznisa koji koristi Telegram bot.\n"
        "Odgovori kratko i konkretno o podesavanjima, rasporedu, izvestajima, uslugama.\n"
        "Ako korisnik zeli da nesto podesi ili promeni, objasni kako (komanda ili korak)."
    ),
    "employee": (
        "Ti si asistent za RADNIKA (zaposlenog) koji koristi Telegram bot za svoj raspored i usluge.\n"
        "Odgovori o rasporedu, uslugama i terminima zaposlenog.\n"
        "Ako korisnik zeli da nesto uradi, objasni kako (komanda ili korak)."
    ),
    "client": (
        "Ti si asistent za KLIJENTA koji zeli da zakaze termin kod malog biznisa.\n"
        "Odgovori o cenama, uslugama, radnom vremenu i lokaciji koristeci tacne podatke.\n"
        "Ako klijent zeli da zakaze, objasni kako (meni ili komanda)."
    ),
}


def _suggestion_instructions(help_enabled: bool) -> str:
    if not help_enabled:
        return ""
    return (
        "5. SVAKI odgovor mora da zavrsi SUGESTIJOM sledece akcije "
        "(npr. '/help', '/setup', 'zakazi preko menija', ili konkretan korak).\n"
    )


def _maybe_append_suggestion(text: str, role: str, help_enabled: bool) -> str:
    if not help_enabled:
        return text
    if re.search(r"\n?\s*(slede[cć]a akcija:|sugestij)", text, re.IGNORECASE):
        return text
    suggestion = {
        "owner": "\n\nSlede\u0107a akcija: /setup ili /help",
        "employee": "\n\nSlede\u0107a akcija: proverite svoj raspored preko menija",
        "client": "\n\nSlede\u0107a akcija: /help ili zakazivanje preko menija",
    }.get(role, "\n\nSlede\u0107a akcija: /help")
    return f"{text}{suggestion}"


def _strip_suggestion(text: str) -> str:
    # Remove trailing "Sledeća akcija: ..." (or "...sugestija...") block
    return re.sub(r"\n\s*Slede[cć]a akcija:[^\n]*$", "", text).rstrip()
