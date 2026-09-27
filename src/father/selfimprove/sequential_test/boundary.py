"""Boundary computation for sequential testing."""

from __future__ import annotations

from typing import Any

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
        raise ValueError(f"method must be one of {_VALID_METHODS}, got {method}")
    if not 0.0 < alpha < 1.0:
        raise ValueError(f"alpha must be in (0, 1), got {alpha}")
    if max_looks < 1:
        raise ValueError(f"max_looks must be >= 1, got {max_looks}")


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
    """Largest absolute z-statistic across variants.

    Returns (observed_z, variant_id) where variant_id is the one with max |z|.
    """
    max_z = 0.0
    max_vid = None
    for vid, res in variant_results.items():
        z = res.get("z_statistic")
        if z is None:
            continue
        abs_z = abs(z)
        if abs_z > max_z:
            max_z = abs_z
            max_vid = vid
    return max_z, max_vid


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
