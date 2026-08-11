from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from src.commands.languages import SUPPORTED_LANGUAGES


@dataclass
class CommandSpec:
    id: str
    bot: str
    handler: Callable
    names: dict[str, str]
    aliases: list[str] = field(default_factory=list)
    owner_only: bool = False
    category: str = "sistem"
    help: dict[str, str] = field(default_factory=dict)
    hidden: bool = False
    conversation: bool = False
    params: list[dict] = field(default_factory=list)


class CommandRegistry:
    def __init__(self, specs: list[CommandSpec]) -> None:
        self._specs = specs
        self._by_id = {s.id: s for s in specs}
        self._inverse: dict[str, str] = {}
        for s in specs:
            for lang in SUPPORTED_LANGUAGES:
                self._inverse.setdefault(s.names[lang], s.id)
            for alias in s.aliases:
                self._inverse.setdefault(alias, s.id)

    def get(self, cid: str) -> CommandSpec | None:
        return self._by_id.get(cid)

    def for_bot(self, bot: str) -> list[CommandSpec]:
        return [s for s in self._specs if s.bot in (bot, "both")]

    def names(self, cid: str) -> list[str]:
        s = self._by_id[cid]
        return [s.names[lang] for lang in SUPPORTED_LANGUAGES] + s.aliases

    def lookup(self, command: str) -> CommandSpec | None:
        cid = self._inverse.get(command)
        return self._by_id.get(cid) if cid else None

    def help_text(self, lang: str, is_owner: bool) -> str:
        header = {"sr": "Dostupne komande:", "en": "Available commands:"}.get(
            lang, "Dostupne komande:"
        )
        lines = [header]
        for s in self._specs:
            if s.hidden:
                continue
            if s.owner_only and not is_owner:
                continue
            desc = (s.help.get(lang) or "").split("\n")[0]
            lines.append(f"/{s.names.get(lang, s.names['sr'])} — {desc}")
        return "\n".join(lines)

    def build_menu(self, lang: str, role: str) -> list[list[str]]:
        from src.commands.spec_data import MENU_LABELS, MENU_LAYOUT

        layout = MENU_LAYOUT.get(role, [])
        return [
            [MENU_LABELS[lang].get(a, a) for a in row]
            for row in layout
        ]

    def menu_inverse(self) -> dict[str, str]:
        from src.commands.spec_data import MENU_LABELS

        inv: dict[str, str] = {}
        for labels in MENU_LABELS.values():
            for action, label in labels.items():
                inv.setdefault(label, action)
        return inv


def __getattr__(name: str):
    if name == "registry":
        from src.commands.spec_data import registry

        return registry
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
