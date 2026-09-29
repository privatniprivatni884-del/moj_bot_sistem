"""Sequential testing (alpha-spending) boundaries for A/B experiment early stopping."""

from __future__ import annotations

from .boundary import _compute_boundary, _observed_stat, _validate_config, compute_inflation_factor
from .errors import SequentialConfigError
from .result import SequentialResult
from .state import _ExperimentState
from .stats import _norm_cdf, _norm_ppf, _norm_ppf_erf
from .update import (
    reset_sequential_state,
    should_stop_early,
    should_stop_early_for_cohort,
    update_cohort_sequential_test,
    update_sequential_test,
)

# Alias for backward compatibility with tests
_reset_state = reset_sequential_state

__all__ = [
    "SequentialResult",
    "SequentialConfigError",
    "update_sequential_test",
    "should_stop_early",
    "update_cohort_sequential_test",
    "should_stop_early_for_cohort",
    "_norm_ppf",
    "_norm_cdf",
    "_norm_ppf_erf",
    "_ExperimentState",
    "_validate_config",
    "_compute_boundary",
    "_observed_stat",
    "reset_sequential_state",
    "_reset_state",
    "compute_inflation_factor",
]
