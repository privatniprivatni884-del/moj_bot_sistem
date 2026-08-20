""":mod:`scripts.check_labels`

Proverava konzistentnost UI labela (svi profili: owner/employee/client):
  1. svaka LITERAL reference koja puca (BUTTON_LABELS["k"], _label("k"),
     ključevi iz _OWNER_SECTION_BUTTONS) mora postojati u rečniku
  2. mrtvi ključevi (u rečniku, a niko ih ne koristi) -> WARN, ne blokira
  3. glavni meni (MENU_LAYOUT -> MENU_LABELS, svi profili): svaki layout ključ
     mora imati labelu u sr i en — inače bi meni prikazao sirov ključ

Komandni ID-ovi (spec.id kroz _command_label -> BUTTON_LABELS.get(spec.id, {}))
imaju fallback i NE pucaju, pa se ne proveravaju kao greške.

Poredak ključeva u rečniku je logičan (po grupama), ne abecedni — ne proverava
se sortiranost.

Izlazni kod: 0 = čisto, 1 = ima fatalnih problema.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LABELS_PATH = ROOT / "src" / "bot" / "child" / "ui_labels.py"
SRC_GLOB = ROOT / "src"

# Ključevi koji su namerno nekorišćeni u Python kodu (npr. koristi ih JS/template)
ALLOW_UNUSED = {"start_title", "booking_hint"}

# Ime rečnika sa labelama (mora biti isti u ui_labels.py i referencama)
LABELS_NAME = "BUTTON_LABELS"

# Reference koje PUCAJU ako ključ ne postoji:
#   BUTTON_LABELS["k"]["sr"]           (direktno)
#   _label("k")                        (helper literal)
# Reference sa fallback-om se ne smatraju greškama:
#   BUTTON_LABELS.get("k", {})         (bezbedan get)
#   BUTTON_LABELS.get(spec.id, {})     (komandni ID, fallback)
# Ključevi u tuple listama kao _OWNER_SECTION_BUTTONS se čitaju posebno.

_FATAL_RE = re.compile(
    r"(?:"
    r"BUTTON_LABELS\[(['\"])([a-z_0-9]+)\1\]"
    r"|(?<!\w)_label\(\s*(['\"])([a-z_0-9]+)\3\s*\)"
    r")"
)

# Fajl u kom je _OWNER_SECTION_BUTTONS (jedina lista labela u tuple parovima)
OWNER_MENUS_PATH = ROOT / "src" / "bot" / "child" / "owner_menus.py"
_SECTION_BUTTONS_NAME = "_OWNER_SECTION_BUTTONS"
_MAPPING_NAME = "_LABEL_KEY_BY_COMMAND_ID"

# Spec-ovi child bota (CommandSpec(id="...")) — ključevi koje koristi _command_label
SPEC_DATA_PATH = ROOT / "src" / "commands" / "spec_data_child.py"
_SPECS_NAME = "CHILD_COMMANDS"
_ID_ATTR = "id"

# Glavni meni (svi profili: owner/employee/client)
MAIN_SPEC_DATA_PATH = ROOT / "src" / "commands" / "spec_data.py"
_MENU_LABELS_NAME = "MENU_LABELS"
_MENU_LAYOUT_NAME = "MENU_LAYOUT"


def load_labels() -> dict[str, dict[str, str]]:
    """Učitava BUTTON_LABELS dict iz ui_labels.py kao literal eval (bez importa)."""
    source = LABELS_PATH.read_text(encoding="utf-8")
    module = ast.parse(source)
    for node in ast.walk(module):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if node.target.id == LABELS_NAME:
                return ast.literal_eval(node.value)
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == LABELS_NAME:
                    return ast.literal_eval(node.value)
    raise SystemExit(f"Greška: {LABELS_NAME} nije pronađen u {LABELS_PATH}")


def _assign_after(
    path: Path, name: str, *, ann_assign: bool = False
) -> ast.AST | None:
    """Vraća AST node vrednosti za `name = ...` (ili `name: T = ...`)."""
    module = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(module):
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if ann_assign and node.target.id == name:
                return node.value
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return node.value
    return None


def section_button_keys() -> set[str]:
    """Ključevi iz _OWNER_SECTION_BUTTONS (prvi element svakog tuplea)."""
    node = _assign_after(OWNER_MENUS_PATH, _SECTION_BUTTONS_NAME)
    if node is None:
        return set()
    data = ast.literal_eval(node)
    keys: set[str] = set()
    for row in data:
        for pair in row:
            if isinstance(pair, (list, tuple)):
                keys.add(pair[0])
    return keys


def command_id_keys() -> set[str]:
    """Ključevi koje koristi _command_label: svi spec.id + mapping vrednosti.

    _command_label(spec) traži BUTTON_LABELS.get(spec.id) uz mapping izuzetke
    (_LABEL_KEY_BY_COMMAND_ID). Ključevi su samo indirektno korišćeni (fallback),
    pa ne pucaju — ali ne smeju biti proglašeni mrtvima.
    """
    keys: set[str] = set()

    node = _assign_after(SPEC_DATA_PATH, _SPECS_NAME, ann_assign=True)
    if node is not None:
        for el in ast.walk(node):
            if isinstance(el, ast.Call) and isinstance(el.func, ast.Name):
                if el.func.id == "CommandSpec":
                    for kw in el.keywords:
                        if kw.arg == _ID_ATTR and isinstance(kw.value, ast.Constant):
                            keys.add(kw.value.value)

    mapping = _assign_after(OWNER_MENUS_PATH, _MAPPING_NAME)
    if mapping is not None:
        data = ast.literal_eval(mapping)
        keys.update(data.values())

    return keys


def referenced_keys() -> tuple[set[str], set[str]]:
    """Vraća (fatal_keys, indirect_keys).

    fatal_keys: literal reference koje PUCAJU ako ključ ne postoji
                (BUTTON_LABELS["k"], _label("k"), _OWNER_SECTION_BUTTONS).
    indirect_keys: komandni ID-ovi + mapping vrednosti koje _command_label traži
                sa fallback-om — ne pucaju, samo se ne smatraju mrtvima.
    """
    fatal: set[str] = set()
    for path in SRC_GLOB.rglob("*.py"):
        if path.name == LABELS_PATH.name:
            continue
        text = path.read_text(encoding="utf-8")
        for m in _FATAL_RE.finditer(text):
            fatal.add(m.group(2) or m.group(4))
    fatal |= section_button_keys()
    return fatal, command_id_keys()


def menu_problems(spec_data_path: Path) -> list[str]:
    """Proverava konzistentnost MENU_LAYOUT ključeva sa MENU_LABELS.

    Svi profili (owner/employee/client) koriste isti MENU_LAYOUT -> MENU_LABELS.
    Reference koriste .get(a, a) fallback (ne puca), ali pokazuju sirov ključ
    ako se labela izgubi — zato je ovo FAIL (jasna greška u layout-u).
    """
    problems: list[str] = []

    labels_node = _assign_after(spec_data_path, _MENU_LABELS_NAME, ann_assign=True)
    layout_node = _assign_after(spec_data_path, _MENU_LAYOUT_NAME, ann_assign=True)
    if labels_node is None or layout_node is None:
        return ["MENU_LABELS ili MENU_LAYOUT nisu pronađeni u spec_data.py"]

    labels = ast.literal_eval(labels_node)
    layout = ast.literal_eval(layout_node)

    sr_keys = set(labels.get("sr", {}))
    en_keys = set(labels.get("en", {}))

    layout_keys: set[str] = set()
    for role in ("owner", "employee", "client"):
        for row in layout.get(role, []):
            layout_keys.update(row)

    for key in sorted(layout_keys - sr_keys):
        problems.append(f"MENU_LAYOUT koristi ključ bez 'sr' labele: {key}")
    for key in sorted(layout_keys - en_keys):
        problems.append(f"MENU_LAYOUT koristi ključ bez 'en' labele: {key}")

    return problems


def check(spec_data_path: Path | None = None) -> int:
    labels = load_labels()
    fatal_used, indirect_used = referenced_keys()

    missing: list[str] = []
    dead: list[str] = []

    # 1. Referencirani literal ključevi postoje (inače KeyError u runtime-u)
    for key in sorted(fatal_used - set(labels)):
        missing.append(f"Referenciran ali ne postoji: {key}")

    # 2. Mrtvi ključevi (niko ih ne koristi) — samo upozorenje.
    #    Indirektno korišćeni (komandni ID/mapping) se računaju kao korišćeni.
    all_used = fatal_used | indirect_used
    for key in sorted(set(labels) - all_used - ALLOW_UNUSED):
        dead.append(f"Nekorišćen ključ: {key}")

    # 3. Glavni meni (svi profili) — konzistentnost MENU_LAYOUT -> MENU_LABELS
    missing.extend(menu_problems(spec_data_path or MAIN_SPEC_DATA_PATH))

    for msg in missing:
        print(f"  [FAIL] {msg}")
    for msg in dead:
        print(f"  [WARN] {msg}")

    if missing:
        print("Labele: PROBLEMI (fatal)")
        return 1
    if dead:
        print("Labele: upozorenja (nekorišćeni ključevi)")
        return 0
    print("Labele: OK")
    return 0


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Provera konzistentnosti UI labela")
    parser.add_argument("--spec-data", default=None,
                        help="Putanja do spec_data.py sa MENU_LABELS/MENU_LAYOUT")
    args = parser.parse_args()

    sys.exit(check(Path(args.spec_data) if args.spec_data else None))
