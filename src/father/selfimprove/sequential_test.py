"""Sequential testing (alpha-spending) boundaries for A/B experiment early stopping.

This module re-exports from the sequential_test subpackage for backward compatibility.
"""

from __future__ import annotations

from src.father.selfimprove.sequential_test import (
    SequentialConfigError,
    SequentialResult,
    _norm_ppf,
    compute_inflation_factor,
    reset_sequential_state,
    should_stop_early,
    should_stop_early_for_cohort,
    update_cohort_sequential_test,
    update_sequential_test,
)

__all__ = [
    "SequentialResult",
    "SequentialConfigError",
    "update_sequential_test",
    "should_stop_early",
    "update_cohort_sequential_test",
    "should_stop_early_for_cohort",
    "_norm_ppf",
    "reset_sequential_state",
    "compute_inflation_factor",
]
