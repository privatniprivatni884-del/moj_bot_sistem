"""Statistical power analysis for A/B experiments.

Provides:
- Sample size calculation for two proportions and continuous outcomes
- Achieved power (post-hoc) computation
- Confidence intervals for risk difference
- Sequential sample size inflation factors (Pocock, O'Brien-Fleming)
"""

from __future__ import annotations

from .design import interpret_experiment_result, suggest_experiment_design
from .power import achieved_power_two_proportion, confidence_interval_two_proportion
from .sample import sample_size_continuous, sample_size_two_proportion
from .sequential import compute_inflation_factor, sequential_sample_size
from .stats import _norm_cdf, _norm_ppf, _norm_ppf_erf
from .validation import _validate_alpha_power, _validate_baseline_mde, _validate_proportion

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
