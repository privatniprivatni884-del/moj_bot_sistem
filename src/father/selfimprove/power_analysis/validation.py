"""Validation helpers for power analysis."""

from __future__ import annotations

__all__ = [
    "_validate_proportion",
    "_validate_alpha_power",
    "_validate_baseline_mde",
]


def _validate_proportion(p: float, name: str) -> None:
    if not 0.0 < p < 1.0:
        raise ValueError(f"{name} must be in (0, 1), got {p}")


def _validate_alpha_power(alpha: float, power: float) -> None:
    if not 0.0 < alpha < 1.0:
        raise ValueError(f"alpha must be in (0, 1), got {alpha}")
    if not 0.0 < power < 1.0:
        raise ValueError(f"power must be in (0, 1), got {power}")


def _validate_baseline_mde(baseline_rate: float, mde: float) -> None:
    _validate_proportion(baseline_rate, "baseline_rate")
    if not 0.0 < mde < 1.0 - baseline_rate:
        raise ValueError(f"mde must be in (0, {1.0 - baseline_rate}), got {mde}")
