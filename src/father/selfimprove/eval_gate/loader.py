"""Golden-set loading with fallback chain."""

from __future__ import annotations

import json
from pathlib import Path

from src.father.selfimprove.optimizer_config import get_optimizer_config

from .schema import _validate_golden_set

__all__ = [
    "load_golden_set",
    "load_golden_set_with_fallback",
    "_get_fallback_chain",
]

_GOLDEN_SETS_DIR = Path(__file__).parent.parent.parent.parent / "tests" / "fixtures" / "golden_sets"


def load_golden_set(name: str) -> dict:
    """Load a golden set JSON fixture by name (exact match, no fallback)."""
    path = _GOLDEN_SETS_DIR / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"Golden set not found: {path}")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    _validate_golden_set(data)
    return data


async def _get_fallback_chain(db_cfg, template: str | None, intent: str | None) -> list[str]:
    """Build fallback chain from optimizer config."""
    config = await get_optimizer_config(db_cfg, "fallback_chain", default=[])
    return config


async def load_golden_set_with_fallback(
    db_cfg,
    name: str,
    template: str | None = None,
    intent: str | None = None,
) -> dict:
    """Load golden set with fallback to default if not found."""
    try:
        return load_golden_set(name)
    except FileNotFoundError:
        chain = await _get_fallback_chain(db_cfg, template, intent)
        for fallback_name in chain:
            try:
                return load_golden_set(fallback_name)
            except FileNotFoundError:
                continue
        raise
