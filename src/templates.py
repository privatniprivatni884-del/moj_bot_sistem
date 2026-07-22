from __future__ import annotations

import tomllib
from pathlib import Path

TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "templates"


def list_templates() -> list[str]:
    names: list[str] = []
    for f in TEMPLATES_DIR.glob("*.toml"):
        name = f.stem
        if name:
            names.append(name)
    return sorted(names)


def load_template(name: str) -> dict:
    path = TEMPLATES_DIR / f"{name}.toml"
    if not path.exists():
        msg = f"Template '{name}' not found"
        raise FileNotFoundError(msg)
    with path.open("rb") as f:
        return tomllib.load(f)
