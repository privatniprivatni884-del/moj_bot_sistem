"""Statistical power analysis for A/B experiments (SI-5 v2-2).

This module re-exports from the power_analysis subpackage for backward compatibility.
"""

from __future__ import annotations

from src.father.selfimprove.power_analysis import (
    _norm_cdf,
    _norm_ppf,
    _norm_ppf_erf,
    _validate_alpha_power,
    _validate_baseline_mde,
    _validate_proportion,
    achieved_power_two_proportion,
    compute_inflation_factor,
    confidence_interval_two_proportion,
    interpret_experiment_result,
    sample_size_continuous,
    sample_size_two_proportion,
    sequential_sample_size,
    suggest_experiment_design,
)

__all__ = [
    "_norm_ppf",
    "_norm_ppf_erf",
    "_norm_cdf",
    "_validate_proportion",
    "_validate_alpha_power",
    "_validate_baseline_mde",
    "sample_size_two_proportion",
    "sample_size_continuous",
    "achieved_power_two_proportion",
    "confidence_interval_two_proportion",
    "compute_inflation_factor",
    "sequential_sample_size",
    "suggest_experiment_design",
    "interpret_experiment_result",
]
