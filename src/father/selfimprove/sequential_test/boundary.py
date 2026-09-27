"""Boundary computation for sequential testing."""

from __future__ import annotations

from typing import Any

from src.father.selfimprove.sequential_test.errors import SequentialConfigError
from src.father.selfimprove.sequential_test.stats import _norm_ppf

__all__ = [
    "_validate_config",
    "_compute_boundary",
    "_observed_stat",
    "compute_inflation_factor",
]


_METHOD_POCOCK = "pocock"
_METHOD_OBF = "obrien_fleming"
_VALID_METHODS = (_METHOD_POCOCK, _METHOD_OBF)


def _validate_config(*, method: str, alpha: float, max_looks: int) -> None:
    if method not in _VALID_METHODS:
        raise SequentialConfigError(f"Unknown sequential method: {method!r}")
    if not 0.0 < alpha < 1.0:
        raise SequentialConfigError(f"alpha must be in (0, 1), got {alpha!r}")
    if max_looks < 1:
        raise SequentialConfigError(f"max_looks must be >= 1, got {max_looks!r}")


def _compute_boundary(*, method: str, alpha: float, look: int, max_looks: int) -> float:
    """Critical z-boundary for the given look."""
    method = method.lower()
    if method == _METHOD_POCOCK:
        # Constant boundary
        return _norm_ppf(1.0 - alpha / (2.0 * max_looks))
    if method == _METHOD_OBF:
        # O'Brien-Fleming: z_i = z_crit * sqrt(K / i)
        z_crit = _norm_ppf(1.0 - alpha / 2.0)
        return z_crit * (max_looks / look) ** 0.5
    raise ValueError(f"Unknown method: {method}")


def _observed_stat(variant_results: dict[int, dict[str, Any]]) -> tuple[float, int | None]:
    """Convert two-sided p-values into the strongest observed z and its variant id.

    Each variant entry is a dict carrying a ``p_value`` (two-sided, vs control).
    The variant with the smallest p-value drives the signal.
    """
    best_z: float | None = None
    best_variant: int | None = None
    for variant_id, data in variant_results.items():
        p_value = data.get("p_value")
        if p_value is None:
            continue
        z = -_norm_ppf(float(p_value) / 2.0)
        if best_z is None or z > best_z:
            best_z = z
            best_variant = variant_id
    if best_z is None:
        raise SequentialConfigError("No variant result provided a p_value")
    return best_z, best_variant


def compute_inflation_factor(
    method: str,
    max_looks: int,
    alpha: float = 0.05,
) -> float:
    """Compute sample size inflation factor for sequential design."""
    _validate_config(method=method, alpha=alpha, max_looks=max_looks)
    if max_looks <= 1:
        return 1.0
    method = method.lower()
    if method == _METHOD_POCOCK:
        # Pocock: approximate inflation factors
        pocock_constants = {
            2: 2.178, 3: 2.289, 4: 2.361, 5: 2.413,
            6: 2.453, 7: 2.484, 8: 2.509, 9: 2.530, 10: 2.549,
        }
        z_crit = pocock_constants.get(max_looks, _norm_ppf(1.0 - alpha / (2.0 * max_looks)))
        z_fixed = _norm_ppf(1.0 - alpha / 2.0)
        return (z_crit / z_fixed) ** 2
    if method in (_METHOD_OBF, "obf"):
        # OBF: minimal inflation
        obf_constants = {
            2: 1.018, 3: 1.014, 4: 1.011, 5: 1.009,
            6: 1.008, 7: 1.007, 8: 1.006, 9: 1.006, 10: 1.005,
        }
        return obf_constants.get(max_looks, 1.0)
    raise ValueError(f"Unknown sequential method: {method}")
