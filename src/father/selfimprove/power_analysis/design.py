"""High-level experiment design helpers."""

from __future__ import annotations

import math
from typing import Literal

from src.father.selfimprove.power_analysis.power import achieved_power_two_proportion
from src.father.selfimprove.power_analysis.sample import (
    sample_size_two_proportion,
)
from src.father.selfimprove.power_analysis.sequential import sequential_sample_size

__all__ = [
    "suggest_experiment_design",
    "interpret_experiment_result",
]


async def suggest_experiment_design(
    baseline_rate: float,
    expected_mde: float,
    max_sample_per_variant: int | None = None,
    alpha: float = 0.05,
    power: float = 0.8,
    sequential: bool = False,
    max_looks: int = 1,
    method: Literal["pocock", "obrien_fleming"] = "obrien_fleming",
) -> dict:
    """Suggest experiment design parameters.

    Returns a dict with recommended sample size, duration estimate, and warnings.
    """
    from src.father.selfimprove.power_analysis.validation import (
        _validate_baseline_mde,
        _validate_proportion,
    )

    _validate_proportion(baseline_rate, "baseline_rate")
    _validate_baseline_mde(baseline_rate, expected_mde)

    if sequential:
        n = sequential_sample_size(
            baseline_rate=baseline_rate,
            mde=expected_mde,
            alpha=alpha,
            power=power,
            max_looks=max_looks,
            method=method,
        )
        design_type = f"sequential_{method}"
    else:
        n = sample_size_two_proportion(
            baseline_rate=baseline_rate,
            mde=expected_mde,
            alpha=alpha,
            power=power,
        )
        design_type = "fixed"

    result = {
        "design_type": design_type,
        "sample_size_per_variant": n,
        "total_sample_size": n * 2,
        "baseline_rate": baseline_rate,
        "expected_mde": expected_mde,
        "alpha": alpha,
        "power": power,
    }

    if max_sample_per_variant and n > max_sample_per_variant:
        result["warning"] = f"Required sample ({n}) exceeds maximum ({max_sample_per_variant})"
        # Compute achievable power with max sample
        achievable_power = achieved_power_two_proportion(
            max_sample_per_variant,
            max_sample_per_variant,
            baseline_rate,
            expected_mde,
            alpha=alpha,
        )
        result["achievable_power_with_max"] = achievable_power
        result["recommended_mde_for_max"] = expected_mde * math.sqrt(n / max_sample_per_variant)

    if sequential:
        result["max_looks"] = max_looks
        result["method"] = method

    return result


async def interpret_experiment_result(
    baseline_rate: float,
    observed_rate: float,
    n_per_variant: int,
    alpha: float = 0.05,
    sequential: bool = False,
    max_looks: int = 1,
    method: Literal["pocock", "obrien_fleming"] = "obrien_fleming",
) -> dict:
    """Interpret experiment result with power analysis context."""
    from src.father.selfimprove.power_analysis.power import confidence_interval_two_proportion

    mde_observed = observed_rate - baseline_rate
    ci = confidence_interval_two_proportion(
        n_per_variant, n_per_variant, baseline_rate, mde_observed, 1 - alpha
    )

    achieved_power = achieved_power_two_proportion(
        n_per_variant,
        n_per_variant,
        baseline_rate,
        mde_observed,
        alpha=alpha,
    )

    result = {
        "baseline_rate": baseline_rate,
        "observed_rate": observed_rate,
        "observed_mde": mde_observed,
        "confidence_interval": ci,
        "achieved_power": achieved_power,
        "statistically_significant": ci[0] > 0 if mde_observed > 0 else ci[1] < 0,
    }

    if sequential:
        result["note"] = "Sequential design: boundaries were checked at each look; final interpretation uses fixed-sample CI."

    return result
