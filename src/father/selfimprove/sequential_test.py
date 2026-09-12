"""Sequential testing (alpha-spending) boundaries for A/B experiment early stopping.

Implements two group-sequential boundary families:

* **Pocock**: a single constant critical z applies at every interim look. The
  nominal per-look alpha is split evenly, ``alpha_i = alpha / K``, giving a
  boundary ``z = -Phi^-1(alpha_i / 2)`` (two-sided).
* **O'Brien-Fleming (OBF)**: conservative early, aggressive late. The boundary
  at look ``i`` of ``K`` is ``z_i = z_crit * sqrt(K / i)`` where
  ``z_crit = -Phi^-1(alpha / 2)``. It starts well above the fixed-sample
  critical value and converges to ``z_crit`` at the final look.

State is tracked in memory (per experiment id) and **not persisted**. This is a
deliberate limitation of the current scope: the caller is expected to hold the
result of :func:`update_sequential_test` for reporting. If persistence is later
required, replace the in-memory store with reads/writes of
:attr:`Experiment.sequential_config` or a dedicated table.

The conversion from a two-sided p-value to a z-statistic uses the standard
normal quantile (inverse CDF) ``z = -Phi^-1(p / 2)``.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from typing import Any, Literal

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

_METHOD_POCOCK = "pocock"
_METHOD_OBF = "obrien_fleming"
_VALID_METHODS = (_METHOD_POCOCK, _METHOD_OBF)


class SequentialConfigError(ValueError):
    """Raised when the sequential-test configuration is invalid."""


@dataclass
class SequentialResult:
    """Outcome of a single sequential-test look.

    Attributes
    ----------
    stop:
        ``True`` when the observed z-statistic crossed the boundary (reject H0).
    look:
        The (1-based) look attempt that produced this result, capped at ``max_looks``.
    max_looks:
        The configured maximum number of looks (``K``).
    boundary_z:
        Critical z for this look under the configured method.
    observed_z:
        Largest absolute z-statistic observed across the supplied variant results.
    stopped_variant_id:
        Variant id producing the crossing signal, or ``None`` when not stopping.
    alpha_spent:
        Nominal alpha implied by the boundary at this look (two-sided tail mass).
    method:
        Boundary family used (``"pocock"`` or ``"obrien_fleming"``).
    """

    stop: bool
    look: int
    max_looks: int
    boundary_z: float
    observed_z: float
    stopped_variant_id: int | None
    alpha_spent: float
    method: str


@dataclass
class _ExperimentState:
    look: int = 0
    last_result: SequentialResult | None = None


# In-memory state keyed by experiment id. Not persisted (documented limitation).
_STATE: dict[int, _ExperimentState] = {}


# In-memory state keyed by (experiment_id, cohort_name). Not persisted.
_COHORT_STATE: dict[tuple[int, str], _ExperimentState] = {}


def _norm_cdf(x: float) -> float:
    """Standard normal CDF via the complementary error function."""
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def _norm_ppf(p: float) -> float:
    """Standard normal quantile (probit) using stdlib.

    Uses ``statistics.NormalDist.inv_cdf`` (Python 3.11+) as primary.
    Falls back to math.erf-based approximation (Acklam) for older versions.

    Accurate to roughly 1e-9 for all ``p`` in (0, 1).
    """
    if not 0.0 < p < 1.0:
        raise ValueError("p must be in (0, 1)")

    try:
        return statistics.NormalDist().inv_cdf(p)
    except AttributeError:
        pass

    return _norm_ppf_erf(p)


def _norm_ppf_erf(p: float) -> float:
    """Standard normal quantile via math.erf (Acklam's rational approximation).

    Accurate to roughly 1e-9 for all ``p`` in (0, 1). Independent of stdlib
    NormalDist so the module stays a pure-statistics dependency-light unit.
    """
    a = [
        -3.969683028665376e01,
        2.209460984245205e02,
        -2.759285104469687e02,
        1.383577518672690e02,
        -3.066479806614716e01,
        2.506628277459239e00,
    ]
    b = [
        -5.447609879822406e01,
        1.615858368580409e02,
        -1.556989798598866e02,
        6.680131188771972e01,
        -1.328068155288572e01,
    ]
    c = [
        -7.784894002430293e-03,
        -3.223964580411365e-01,
        -2.400758277161838e00,
        -2.549732539343734e00,
        4.374664141464968e00,
        2.938163982698783e00,
    ]
    d = [
        7.784695709041462e-03,
        3.224671290700398e-01,
        2.445134137142996e00,
        3.754408661907416e00,
    ]

    plow = 0.02425
    phigh = 1.0 - plow

    if p < plow:
        q = math.sqrt(-2.0 * math.log(p))
        x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )
    elif p <= phigh:
        q = p - 0.5
        r = q * q
        x = ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q) / (
            ((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1.0
        )
    else:
        q = math.sqrt(-2.0 * math.log(1.0 - p))
        x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / (
            (((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1.0
        )

    # One Halley refinement pass brings max relative error to ~1e-9.
    e = _norm_cdf(x) - p
    u = e * math.sqrt(2.0 * math.pi) * math.exp(x * x / 2.0)
    x = x - u / (1.0 + x * u / 2.0)
    return x


def _validate_config(*, method: str, alpha: float, max_looks: int) -> None:
    if method not in _VALID_METHODS:
        raise SequentialConfigError(f"Unknown sequential method: {method!r}")
    if not 0.0 < alpha < 1.0:
        raise SequentialConfigError(f"alpha must be in (0, 1), got {alpha!r}")
    if max_looks < 1:
        raise SequentialConfigError(f"max_looks must be >= 1, got {max_looks!r}")


def _compute_boundary(*, method: str, alpha: float, look: int, max_looks: int) -> float:
    """Return the critical z for the given look under the chosen method."""
    if method == _METHOD_POCOCK:
        per_look_alpha = alpha / max_looks
        return -_norm_ppf(per_look_alpha / 2.0)
    # O'Brien-Fleming: z_i = z_crit * sqrt(K / i)
    z_crit = -_norm_ppf(alpha / 2.0)
    return z_crit * math.sqrt(max_looks / look)


def _observed_stat(variant_results: dict[int, dict[str, Any]]) -> tuple[float, int | None]:
    """Convert two-sided p-values into the strongest observed z and its variant id.

    Each variant entry is a dict carrying a ``p_value`` (two-sided, vs control).
    The variant with the smallest p-value drives the signal.
    """
    best_z: float | None = None
    best_variant: int | None = None
    for variant_id, data in variant_results.items():
        p_value = data.get("p_value")
        if p_value is None:
            continue
        z = -_norm_ppf(float(p_value) / 2.0)
        if best_z is None or z > best_z:
            best_z = z
            best_variant = variant_id
    if best_z is None:
        raise SequentialConfigError("No variant result provided a p_value")
    return best_z, best_variant


def update_sequential_test(
    exp_id: int,
    variant_results: dict[int, dict[str, Any]],
    *,
    method: str = _METHOD_POCOCK,
    alpha: float = 0.05,
    max_looks: int = 3,
) -> SequentialResult:
    """Advance the sequential test for ``exp_id`` one look and return the result.

    Parameters
    ----------
    exp_id:
        The experiment identifier this update belongs to.
    variant_results:
        Mapping of ``variant_id -> {"p_value": <two-sided p-value>}`` for the
        current look. The smallest p-value drives the observed statistic.
    method:
        ``"pocock"`` or ``"obrien_fleming"``.
    alpha:
        Overall (family) significance level.
    max_looks:
        Maximum number of looks ``K``; the look counter never exceeds this.

    Returns
    -------
    SequentialResult
        Describes whether to stop, the boundary/observed statistics, and which
        variant (if any) crossed the boundary.
    """
    _validate_config(method=method, alpha=alpha, max_looks=max_looks)
    observed_z, stopped_variant_id = _observed_stat(variant_results)

    state = _STATE.setdefault(exp_id, _ExperimentState())
    next_look = min(state.look + 1, max_looks)
    boundary_z = _compute_boundary(method=method, alpha=alpha, look=next_look, max_looks=max_looks)
    stop = observed_z >= boundary_z
    alpha_spent = 2.0 * (1.0 - _norm_cdf(boundary_z))

    result = SequentialResult(
        stop=stop,
        look=next_look,
        max_looks=max_looks,
        boundary_z=boundary_z,
        observed_z=observed_z,
        stopped_variant_id=stopped_variant_id if stop else None,
        alpha_spent=alpha_spent,
        method=method,
    )
    state.look = next_look
    state.last_result = result
    return result


def should_stop_early(exp_id: int) -> bool:
    """Return ``True`` when the most recent sequential update crossed a boundary.

    Returns ``False`` for experiments that have never been updated (no state).
    """
    state = _STATE.get(exp_id)
    if state is None or state.last_result is None:
        return False
    return state.last_result.stop


async def update_cohort_sequential_test(
    exp_id: int,
    cohort_name: str,
    variant_results: dict[int, dict[str, Any]],
    *,
    method: str = _METHOD_POCOCK,
    alpha: float = 0.05,
    max_looks: int = 3,
) -> SequentialResult:
    """Advance the sequential test for ``exp_id`` and ``cohort_name`` one look and return the result.

    Parameters
    ----------
    exp_id:
        The experiment identifier this update belongs to.
    cohort_name:
        The cohort name this update belongs to.
    variant_results:
        Mapping of ``variant_id -> {"p_value": <two-sided p-value>}`` for the
        current look. The smallest p-value drives the observed statistic.
    method:
        ``"pocock"`` or ``"obrien_fleming"``.
    alpha:
        Overall (family) significance level.
    max_looks:
        Maximum number of looks ``K``; the look counter never exceeds this.

    Returns
    -------
    SequentialResult
        Describes whether to stop, the boundary/observed statistics, and which
        variant (if any) crossed the boundary.
    """
    _validate_config(method=method, alpha=alpha, max_looks=max_looks)
    observed_z, stopped_variant_id = _observed_stat(variant_results)

    key = (exp_id, cohort_name)
    state = _COHORT_STATE.setdefault(key, _ExperimentState())
    next_look = min(state.look + 1, max_looks)
    boundary_z = _compute_boundary(method=method, alpha=alpha, look=next_look, max_looks=max_looks)
    stop = observed_z >= boundary_z
    alpha_spent = 2.0 * (1.0 - _norm_cdf(boundary_z))

    result = SequentialResult(
        stop=stop,
        look=next_look,
        max_looks=max_looks,
        boundary_z=boundary_z,
        observed_z=observed_z,
        stopped_variant_id=stopped_variant_id if stop else None,
        alpha_spent=alpha_spent,
        method=method,
    )
    state.look = next_look
    state.last_result = result
    return result


async def should_stop_early_for_cohort(exp_id: int, cohort_name: str) -> bool:
    """Return ``True`` when the most recent sequential update for the cohort crossed a boundary.

    Returns ``False`` for experiments/cohorts that have never been updated (no state).
    """
    key = (exp_id, cohort_name)
    state = _COHORT_STATE.get(key)
    if state is None or state.last_result is None:
        return False
    return state.last_result.stop


def reset_sequential_state() -> None:
    """Clear all in-memory sequential state (mainly for tests)."""
    _STATE.clear()
    _COHORT_STATE.clear()


def compute_inflation_factor(
    method: Literal["pocock", "obrien_fleming"],
    max_looks: int,
    alpha: float = 0.05,
) -> float:
    """Inflation factor for sequential (group-sequential) sample size.

    The inflation factor is the ratio of sequential required sample size
    to fixed-sample required sample size, such that the sequential design
    achieves the same power at the same overall alpha.

    For Pocock: IF = (z_{1-alpha/2} / z_{1-alpha/(2K)})^2
    For O'Brien-Fleming: IF = 1 + (alpha/2)*(1-1/K)/(z_{1-alpha/2})^2 (approximation)

    Parameters
    ----------
    method : str
        "pocock" or "obrien_fleming".
    max_looks : int
        Maximum number of interim looks K (>= 2).
    alpha : float
        Overall type I error rate.

    Returns
    -------
    float
        Inflation factor (>= 1.0).

    Raises
    ------
    ValueError
        For invalid method, max_looks < 2, or invalid alpha.
    """
    if method not in ("pocock", "obrien_fleming"):
        raise ValueError(f"Unknown method: {method!r}. Use 'pocock' or 'obrien_fleming'")
    if max_looks < 2:
        raise ValueError(f"max_looks must be >= 2, got {max_looks}")
    if not 0.0 < alpha < 1.0:
        raise ValueError(f"alpha must be in (0, 1), got {alpha!r}")

    z_fixed = _norm_ppf(1.0 - alpha / 2.0)

    if method == "pocock":
        per_look_alpha = alpha / max_looks
        z_pocock = _norm_ppf(1.0 - per_look_alpha / 2.0)
        return (z_fixed / z_pocock) ** 2

    # O'Brien-Fleming: minimal inflation
    return 1.0 + (alpha / 2.0) * (1.0 - 1.0 / max_looks) / (z_fixed ** 2)


# Backwards-friendly alias used by tests.
_reset_state = reset_sequential_state
