"""In-memory state for sequential testing."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class _ExperimentState:
    """Internal mutable state for one experiment's sequential test."""

    method: str
    alpha: float
    max_looks: int
    look: int = 0
    results: dict[int, dict[str, Any]] = field(default_factory=dict)
    stopped: bool = False
    stopped_variant_id: int | None = None
