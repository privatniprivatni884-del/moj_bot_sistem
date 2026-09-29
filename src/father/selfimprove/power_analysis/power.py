"""Achieved power and confidence intervals for power analysis."""

from __future__ import annotations

import math
from typing import Literal

from src.father.selfimprove.power_analysis.stats import _norm_cdf, _norm_ppf
from src.father.selfimprove.power_analysis.validation import (
    _validate_alpha_power,
    _validate_baseline_mde,
)

__all__ = [
    "achieved_power_two_proportion",
    "confidence_interval_two_proportion",
]


def achieved_power_two_proportion(
    n_control: int,
    n_treatment: int,
    baseline_rate: float,
    mde: float,
    alpha: float = 0.05,
    two_sided: bool = True,
) -> float:
    """Achieved (post-hoc) power for two-proportion test given sample sizes.

    Uses the same standard formula as sample_size_two_proportion:
        power = Phi( (|p1-p2|*sqrt(n) - z_alpha*sqrt(2*p_bar*(1-p_bar))) / sqrt(p1*(1-p1) + p2*(1-p2)) )
    where p1 = baseline_rate, p2 = baseline_rate + mde, and n is the harmonic mean of n_control and n_treatment.

    Parameters
    ----------
    n_control : int
        Sample size in control group.
    n_treatment : int
        Sample size in treatment group.
    baseline_rate : float
        Proportion in control group (baseline rate). Must be in [0, 1].
    mde : float
        Minimum detectable effect (absolute difference). Must be > 0.
    alpha : float
        Significance level.
    two_sided : bool
        Two-sided test if True (default).

    Returns
    -------
    float
        Achieved power (0 to 1).

    Raises
    ------
    ValueError
        If baseline_rate + mde > 1, mde <= 0, or sample sizes <= 0.
    """
    _validate_baseline_mde(baseline_rate, mde)
    _validate_alpha_power(alpha, 0.5)  # just validates alpha range

    if n_control <= 0 or n_treatment <= 0:
        raise ValueError("Sample sizes must be > 0")

    p1 = baseline_rate
    p2 = baseline_rate + mde
    diff = mde
    p_bar = (p1 + p2) / 2.0

    # Use harmonic mean of sample sizes for power calculation
    n = 2.0 * n_control * n_treatment / (n_control + n_treatment)

    if two_sided:
        z_alpha = _norm_ppf(1.0 - alpha / 2.0)
    else:
        z_alpha = _norm_ppf(1.0 - alpha)

    numerator = diff * math.sqrt(n) - z_alpha * math.sqrt(2.0 * p_bar * (1.0 - p_bar))
    denominator = math.sqrt(p1 * (1.0 - p1) + p2 * (1.0 - p2))
    z_power = numerator / denominator
    power = _norm_cdf(z_power)

    return max(0.0, min(1.0, power))


def confidence_interval_two_proportion(
    n_control: int,
    n_treatment: int,
    baseline_rate: float,
    mde: float,
    alpha: float = 0.05,
    method: Literal["wald", "agresti_caffo"] = "wald",
) -> tuple[float, float]:
    """Confidence interval for risk difference (p2 - p1) given expected proportions.

    This function computes the expected confidence interval width for planning purposes,
    using the expected proportions p1 = baseline_rate and p2 = baseline_rate + mde.

    Parameters
    ----------
    n_control : int
        Sample size for control group.
    n_treatment : int
        Sample size for treatment group.
    baseline_rate : float
        Expected proportion in control group. Must be in [0, 1].
    mde : float
        Expected absolute difference. Must be > 0.
    alpha : float
        Significance level (default 0.05 for 95% CI).
    method : str
        "wald" (standard normal approximation) or "agresti_caffo" (adjusted).

    Returns
    -------
    tuple[float, float]
        (lower_bound, upper_bound) for p2 - p1 = mde.

    Raises
    ------
    ValueError
        For invalid inputs or unknown method.
    """
    _validate_baseline_mde(baseline_rate, mde)

    if n_control <= 0 or n_treatment <= 0:
        raise ValueError("Sample sizes must be > 0")
    if not 0.0 < alpha < 1.0:
        raise ValueError(f"alpha must be in (0, 1), got {alpha!r}")

    p1 = baseline_rate
    p2 = baseline_rate + mde
    rd = mde  # p2 - p1

    z = _norm_ppf(1.0 - alpha / 2.0)

    if method == "wald":
        se = math.sqrt(p1 * (1.0 - p1) / n_control + p2 * (1.0 - p2) / n_treatment)
        margin = z * se
        return (rd - margin, rd + margin)

    if method == "agresti_caffo":
        # Agresti-Caffo adjustment: add z^2/2 to each cell
        z2 = z * z
        p1_adj = (p1 * n_control + z2 / 2.0) / (n_control + z2)
        p2_adj = (p2 * n_treatment + z2 / 2.0) / (n_treatment + z2)
        rd_adj = p2_adj - p1_adj
        se_adj = math.sqrt(
            p1_adj * (1.0 - p1_adj) / (n_control + z2)
            + p2_adj * (1.0 - p2_adj) / (n_treatment + z2)
        )
        margin = z * se_adj
        return (rd_adj - margin, rd_adj + margin)

    raise ValueError(f"Unknown method: {method!r}")
