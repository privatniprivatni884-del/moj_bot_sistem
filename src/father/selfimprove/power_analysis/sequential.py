"""Sequential sample size inflation factors."""

from __future__ import annotations

import math

from src.father.selfimprove.power_analysis.stats import _norm_ppf

__all__ = [
    "compute_inflation_factor",
    "sequential_sample_size",
]


def _pocock_inflation_factor(max_looks: int, alpha: float) -> float:
    """Pocock constant boundary inflation factor.

    For two-sided test with constant nominal alpha per look.
    Approximation based on group-sequential theory.
    """
    if max_looks <= 1:
        return 1.0
    # Approximate Pocock critical value
    # For K looks, nominal alpha per look ~ alpha / K, but correlation between looks
    # increases required critical value. Standard approximations:
    pocock_constants = {
        2: 2.178,
        3: 2.289,
        4: 2.361,
        5: 2.413,
        6: 2.453,
        7: 2.484,
        8: 2.509,
        9: 2.530,
        10: 2.549,
    }
    z_crit = pocock_constants.get(max_looks, _norm_ppf(1.0 - alpha / (2.0 * max_looks)))
    z_fixed = _norm_ppf(1.0 - alpha / 2.0)
    return (z_crit / z_fixed) ** 2


def _obf_inflation_factor(max_looks: int, alpha: float) -> float:
    """O'Brien-Fleming inflation factor.

    Boundary: z_i = z_crit * sqrt(K / i)
    The inflation factor is approximately 1.0 for large K, slightly >1 for small K.
    """
    if max_looks <= 1:
        return 1.0
    # For OBF, the final look uses z_crit, so inflation is minimal
    # Standard values:
    obf_constants = {
        2: 1.018,
        3: 1.014,
        4: 1.011,
        5: 1.009,
        6: 1.008,
        7: 1.007,
        8: 1.006,
        9: 1.006,
        10: 1.005,
    }
    return obf_constants.get(max_looks, 1.0)


def compute_inflation_factor(
    method: str,
    max_looks: int,
    alpha: float = 0.05,
) -> float:
    """Compute sample size inflation factor for sequential design.

    Parameters
    ----------
    method: "pocock" or "obrien_fleming".
    max_looks: Number of interim analyses including final (K).
    alpha: Overall Type I error rate.

    Returns
    -------
    Inflation factor to multiply fixed-sample size by.
    """
    if max_looks <= 1:
        return 1.0
    method = method.lower()
    if method == "pocock":
        return _pocock_inflation_factor(max_looks, alpha)
    if method in ("obrien_fleming", "obf"):
        return _obf_inflation_factor(max_looks, alpha)
    raise ValueError(f"Unknown sequential method: {method}")


def sequential_sample_size(
    baseline_rate: float,
    mde: float,
    alpha: float = 0.05,
    power: float = 0.8,
    max_looks: int = 1,
    method: str = "obrien_fleming",
    ratio: float = 1.0,
) -> int:
    """Calculate required sample size per variant for sequential design.

    Multiplies fixed-sample size by inflation factor.

    Parameters
    ----------
    baseline_rate: Expected control rate.
    mde: Minimum detectable effect.
    alpha: Overall Type I error.
    power: Desired power.
    max_looks: Number of analyses (K).
    method: "pocock" or "obrien_fleming".
    ratio: Sample size ratio.

    Returns
    -------
    Inflated sample size per variant.
    """
    from src.father.selfimprove.power_analysis.sample import sample_size_two_proportion

    fixed_n = sample_size_two_proportion(
        baseline_rate=baseline_rate,
        mde=mde,
        alpha=alpha,
        power=power,
        ratio=ratio,
    )
    inflation = compute_inflation_factor(method=method, max_looks=max_looks, alpha=alpha)
    return math.ceil(fixed_n * inflation)
