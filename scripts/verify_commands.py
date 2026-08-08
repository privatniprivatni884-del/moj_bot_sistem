#!/usr/bin/env python3
"""Provera usaglasenosti dokumentacije komandi i koda.

Izvlači sve registrovane Telegram komande iz src/ (CommandHandler + regex
MessageHandler tipa ^/komanda) i poredi ih sa dokumentom docs/vlasnik-komande.md:

  - komanda u kodu a ne u dokumentu  -> Greska (dokument je zaostao)
  - komanda u dokumentu a ne u kodu  -> Greska (dokumentovano nesto sto ne postoji)

Izlazni kod: 0 ako su usaglaseni, 1 inace.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
DOC_PATH = ROOT / "docs" / "vlasnik-komande.md"

_CMD_RE = re.compile(r"CommandHandler\(\s*[\"']([a-z][a-z0-9_]*)[\"']")
_REGEX_CMD_RE = re.compile(r"filters\.Regex\(\s*[rf]?[\"']\^/([a-z][a-z0-9_]*)")
_DOC_CMD_RE = re.compile(r"`/([a-z][a-z0-9_]*)`")


def extract_code_commands() -> set[str]:
    commands: set[str] = set()
    for path in SRC_DIR.rglob("*.py"):
        text = path.read_text(encoding="utf-8")
        commands.update(_CMD_RE.findall(text))
        commands.update(_REGEX_CMD_RE.findall(text))
    return commands


def extract_doc_commands() -> set[str]:
    if not DOC_PATH.exists():
        return set()
    text = DOC_PATH.read_text(encoding="utf-8")
    return set(_DOC_CMD_RE.findall(text))


def main() -> int:
    if not SRC_DIR.exists():
        print(f"Greska: nije pronadjen src/ ({SRC_DIR})")
        return 1

    code = extract_code_commands()
    doc = extract_doc_commands()

    missing_in_doc = sorted(code - doc)
    missing_in_code = sorted(doc - code)

    failed = False
    if missing_in_doc:
        failed = True
        print("Komande koje postoje u kodu, a NISU dokumentovane:")
        for cmd in missing_in_doc:
            print(f"  - /{cmd}")
    if missing_in_code:
        failed = True
        print("Komande dokumentovane, a NE postoje u kodu:")
        for cmd in missing_in_code:
            print(f"  - /{cmd}")
    if not failed:
        print(f"OK: svih {len(code)} komandi dokumentovano; dokument nema vise komandi nego kod.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
