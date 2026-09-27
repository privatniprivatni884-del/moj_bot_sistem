"""Achieved power and confidence intervals for power analysis."""

from __future__ import annotations

import math

from src.father.selfimprove.power_analysis.stats import _norm_cdf, _norm_ppf
from src.father.selfimprove.power_analysis.validation import (
    _validate_alpha_power,
    _validate_baseline_mde,
    _validate_proportion,
)

__all__ = [
    "achieved_power_two_proportion",
    "confidence_interval_two_proportion",
]


def achieved_power_two_proportion(
    baseline_rate: float,
    mde: float,
    n_per_variant: int,
    alpha: float = 0.05,
    ratio: float = 1.0,
    two_sided: bool = True,
) -> float:
    """Compute achieved (post-hoc) power for a two-proportion test.

    Parameters
    ----------
    baseline_rate: Observed control rate.
    mde: Observed absolute difference.
    n_per_variant: Sample size per variant.
    alpha: Type I error rate used.
    ratio: Sample size ratio (treatment / control).
    two_sided: Whether test was two-sided.

    Returns
    -------
    Achieved power (0, 1).
    """
    _validate_proportion(baseline_rate, "baseline_rate")
    _validate_baseline_mde(baseline_rate, mde)
    _validate_alpha_power(alpha, 0.5)  # power not validated here

    p1 = baseline_rate
    p2 = baseline_rate + mde
    p_pool = (p1 + ratio * p2) / (1.0 + ratio)

    z_alpha = _norm_ppf(1.0 - alpha / 2.0) if two_sided else _norm_ppf(1.0 - alpha)

    se_pool = math.sqrt(p_pool * (1.0 - p_pool) * (1.0 + 1.0 / ratio) / n_per_variant)
    se_actual = math.sqrt(p1 * (1.0 - p1) / n_per_variant + p2 * (1.0 - p2) / (ratio * n_per_variant))

    z_power = (abs(mde) - z_alpha * se_pool) / se_actual
    return _norm_cdf(z_power)


def confidence_interval_two_proportion(
    rate_a: float,
    n_a: int,
    rate_b: float,
    n_b: int,
    confidence: float = 0.95,
) -> tuple[float, float]:
    """Wald confidence interval for difference of two proportions.

    Returns (lower, upper) for rate_b - rate_a.
    """
    _validate_proportion(rate_a, "rate_a")
    _validate_proportion(rate_b, "rate_b")
    if not 0.0 < confidence < 1.0:
        raise ValueError("confidence must be in (0, 1)")

    diff = rate_b - rate_a
    se = math.sqrt(rate_a * (1.0 - rate_a) / n_a + rate_b * (1.0 - rate_b) / n_b)
    z = _norm_ppf(1.0 - (1.0 - confidence) / 2.0)
    margin = z * se
    return (diff - margin, diff + margin)
