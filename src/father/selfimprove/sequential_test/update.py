"""Sequential test update and stop logic."""

from __future__ import annotations

from typing import Any

from .boundary import _compute_boundary, _observed_stat, _validate_config
from .errors import SequentialConfigError
from .result import SequentialResult
from .state import _ExperimentState
from .stats import _norm_cdf

__all__ = [
    "update_sequential_test",
    "should_stop_early",
    "update_cohort_sequential_test",
    "should_stop_early_for_cohort",
    "reset_sequential_state",
]

_experiment_states: dict[int, _ExperimentState] = {}
_cohort_states: dict[tuple[int, str], _ExperimentState] = {}


def _get_state(exp_id: int) -> _ExperimentState:
    return _experiment_states[exp_id]


def _get_cohort_state(exp_id: int, cohort_name: str) -> _ExperimentState:
    return _cohort_states[(exp_id, cohort_name)]


def update_sequential_test(
    exp_id: int,
    variant_results: dict[int, dict[str, Any]],
    *,
    method: str = "obrien_fleming",
    alpha: float = 0.05,
    max_looks: int = 1,
) -> SequentialResult:
    """Process one look of sequential test for an experiment."""
    _validate_config(method=method, alpha=alpha, max_looks=max_looks)
    state = _experiment_states.get(exp_id)
    if state is None:
        state = _ExperimentState(method=method, alpha=alpha, max_looks=max_looks)
        _experiment_states[exp_id] = state
    else:
        # Verify config matches
        if (state.method != method or state.alpha != alpha or state.max_looks != max_looks):
            raise SequentialConfigError("Configuration mismatch for existing experiment")

    next_look = min(state.look + 1, max_looks)
    state.look = next_look
    state.results = variant_results

    boundary_z = _compute_boundary(method=method, alpha=alpha, look=next_look, max_looks=max_looks)
    observed_z, stopped_vid = _observed_stat(variant_results)

    stop = observed_z >= boundary_z
    if stop:
        state.stopped = True
        state.stopped_variant_id = stopped_vid

    alpha_spent = 2.0 * (1.0 - _norm_cdf(boundary_z))

    return SequentialResult(
        stop=stop,
        look=next_look,
        max_looks=max_looks,
        boundary_z=boundary_z,
        observed_z=observed_z,
        stopped_variant_id=stopped_vid if stop else None,
        alpha_spent=alpha_spent,
        method=method,
    )


def should_stop_early(exp_id: int) -> bool:
    state = _experiment_states.get(exp_id)
    return state.stopped if state else False


async def update_cohort_sequential_test(
    exp_id: int,
    cohort_name: str,
    variant_results: dict[int, dict[str, Any]],
    *,
    method: str = "obrien_fleming",
    alpha: float = 0.05,
    max_looks: int = 1,
) -> SequentialResult:
    """Process one look for a specific cohort within an experiment."""
    _validate_config(method=method, alpha=alpha, max_looks=max_looks)
    key = (exp_id, cohort_name)
    state = _cohort_states.get(key)
    if state is None:
        state = _ExperimentState(method=method, alpha=alpha, max_looks=max_looks)
        _cohort_states[key] = state
    else:
        if (state.method != method or state.alpha != alpha or state.max_looks != max_looks):
            raise SequentialConfigError("Configuration mismatch for existing cohort")

    next_look = min(state.look + 1, max_looks)
    state.look = next_look
    state.results = variant_results

    boundary_z = _compute_boundary(method=method, alpha=alpha, look=next_look, max_looks=max_looks)
    observed_z, stopped_vid = _observed_stat(variant_results)

    stop = observed_z >= boundary_z
    if stop:
        state.stopped = True
        state.stopped_variant_id = stopped_vid

    alpha_spent = 2.0 * (1.0 - _norm_cdf(boundary_z))

    return SequentialResult(
        stop=stop,
        look=next_look,
        max_looks=max_looks,
        boundary_z=boundary_z,
        observed_z=observed_z,
        stopped_variant_id=stopped_vid if stop else None,
        alpha_spent=alpha_spent,
        method=method,
    )


async def should_stop_early_for_cohort(exp_id: int, cohort_name: str) -> bool:
    state = _cohort_states.get((exp_id, cohort_name))
    return state.stopped if state else False


def reset_sequential_state() -> None:
    """Clear all in-memory sequential test state (for testing)."""
    _experiment_states.clear()
    _cohort_states.clear()
