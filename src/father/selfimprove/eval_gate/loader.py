"""Golden-set loading with fallback chain."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema

from src.father.selfimprove.optimizer_config import get_optimizer_config

from .schema import _validate_golden_set

__all__ = [
    "load_golden_set",
    "load_golden_set_with_fallback",
    "_get_fallback_chain",
]

# Five parents, not four: loader.py sits one level deeper than the pre-split
# module (eval_gate/loader.py vs eval_gate.py), so four resolved to src/ and
# every lookup missed the fixtures directory.
_GOLDEN_SETS_DIR = Path(__file__).parent.parent.parent.parent.parent / "tests" / "fixtures" / "golden_sets"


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
    require_exact = await get_optimizer_config(
        None, "eval.golden_set_require_exact_match", default=False
    )

    chain = []
    if name := f"template_{template}" if template else None:
        chain.append(name)
    if name := f"intent_{intent}" if intent else None:
        chain.append(name)
    chain.append("global_default")

    # If exact match required, only return the first (original) name
    if require_exact:
        return [c for c in chain if c != "global_default" or len(chain) == 1]
    return chain


async def load_golden_set_with_fallback(
    name: str,
    template: str | None = None,
    intent: str | None = None,
    db_cfg: Any = None,
) -> dict:
    """
    Load a golden set with fallback chain support.

    Tries exact name first, then falls back through:
    1. template_{template} (e.g., "frizer")
    2. intent_{intent} (e.g., "booking")
    3. global_default

    Controlled by optimizer config:
    - eval.golden_set_fallback_chain: list of template strings
    - eval.golden_set_require_exact_match: if True, no fallback
    """
    # Try exact match first
    try:
        return load_golden_set(name)
    except FileNotFoundError:
        pass

    # Check if exact match is required
    require_exact = await get_optimizer_config(
        None, "eval.golden_set_require_exact_match", default=False
    )
    if require_exact:
        raise FileNotFoundError(f"Golden set not found (exact match required): {name}")

    # Build fallback chain
    chain = []
    template_name = f"template_{template}" if template else None
    intent_name = f"intent_{intent}" if intent else None

    if template_name:
        chain.append(template_name)
    if intent_name:
        chain.append(intent_name)
    chain.append("global_default")

    # Try each candidate in fallback chain
    for candidate in chain:
        try:
            return load_golden_set(candidate)
        except FileNotFoundError:
            continue
        except jsonschema.ValidationError as e:
            raise ValueError(f"Golden set '{candidate}' failed schema validation: {e.message}")

    # Nothing found
    raise FileNotFoundError(f"Golden set not found: {name}. Tried fallback chain: {chain}")
