"""Sample size calculations for power analysis."""

from __future__ import annotations

import math

from src.father.selfimprove.power_analysis.stats import _norm_ppf
from src.father.selfimprove.power_analysis.validation import (
    _validate_alpha_power,
    _validate_baseline_mde,
    _validate_proportion,
)

__all__ = [
    "sample_size_two_proportion",
    "sample_size_continuous",
]


def sample_size_two_proportion(
    baseline_rate: float,
    mde: float,
    alpha: float = 0.05,
    power: float = 0.8,
    ratio: float = 1.0,
    two_sided: bool = True,
) -> int:
    """Calculate required sample size per variant for two-proportion z-test.

    Parameters
    ----------
    baseline_rate: Expected conversion rate in control (0, 1).
    mde: Minimum detectable effect (absolute difference).
    alpha: Type I error rate (two-sided unless ``two_sided=False``).
    power: Desired statistical power (1 - beta).
    ratio: Sample size ratio (treatment / control).
    two_sided: Whether to use two-sided test.

    Returns
    -------
    Minimum sample size per variant (rounded up).
    """
    _validate_proportion(baseline_rate, "baseline_rate")
    _validate_baseline_mde(baseline_rate, mde)
    _validate_alpha_power(alpha, power)

    p1 = baseline_rate
    p2 = baseline_rate + mde
    p_pool = (p1 + ratio * p2) / (1.0 + ratio)

    z_alpha = _norm_ppf(1.0 - alpha / 2.0) if two_sided else _norm_ppf(1.0 - alpha)
    z_beta = _norm_ppf(power)

    n1 = (z_alpha * math.sqrt(p_pool * (1.0 - p_pool) * (1.0 + 1.0 / ratio)) + z_beta * math.sqrt(p1 * (1.0 - p1) + p2 * (1.0 - p2) / ratio)) ** 2 / (mde ** 2)

    return math.ceil(n1)


def sample_size_continuous(
    baseline_mean: float,
    mde: float,
    std_dev: float,
    alpha: float = 0.05,
    power: float = 0.8,
    ratio: float = 1.0,
    two_sided: bool = True,
) -> int:
    """Calculate required sample size per variant for continuous outcome (t-test approximation).

    Parameters
    ----------
    baseline_mean: Expected mean in control.
    mde: Minimum detectable effect (absolute difference in means).
    std_dev: Common standard deviation.
    alpha: Type I error rate.
    power: Desired statistical power.
    ratio: Sample size ratio (treatment / control).
    two_sided: Whether to use two-sided test.

    Returns
    -------
    Minimum sample size per variant (rounded up).
    """
    _validate_alpha_power(alpha, power)
    if mde <= 0.0:
        raise ValueError(f"mde must be > 0, got {mde!r}")
    if std_dev <= 0:
        raise ValueError("std_dev must be positive")

    z_alpha = _norm_ppf(1.0 - alpha / 2.0) if two_sided else _norm_ppf(1.0 - alpha)
    z_beta = _norm_ppf(power)

    n1 = 2.0 * (z_alpha + z_beta) ** 2 * (std_dev ** 2) / (mde ** 2) * (1.0 + 1.0 / ratio) / 2.0

    return math.ceil(n1)
