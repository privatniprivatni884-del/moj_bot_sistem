#!/usr/bin/env python3
"""Provera usaglasenosti dokumentacije komandi i registra.

Izvlači sva imena komandi iz centralnog registra (src/commands/registry.py,
child + godfather, sr + en + aliasi) i poredi ih sa dokumentom
docs/vlasnik-komande.md:

  - komanda u registru a ne u dokumentu  -> Greska (dokument je zaostao)
  - komanda u dokumentu a ne u registru  -> Greska (dokumentovano nesto sto ne postoji)

Izlazni kod: 0 ako su usaglaseni, 1 inace.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
DOC_PATH = ROOT / "docs" / "vlasnik-komande.md"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

_DOC_CMD_RE = re.compile(r"`/([a-z][a-z0-9_]*)`")


def extract_code_commands() -> set[str]:
    from src.commands.registry import registry

    return {
        name
        for spec in registry.for_bot("child") + registry.for_bot("godfather")
        for name in registry.names(spec.id)
    }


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
