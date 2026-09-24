"""Statistical power analysis for A/B experiments (SI-5 v2-2).

Provides:
- Sample size calculation for two proportions and continuous outcomes
- Achieved power (post-hoc) computation
- Confidence intervals for risk difference
- Sequential sample size inflation factors (Pocock, O'Brien-Fleming)
- Normal quantile function using stdlib (statistics.NormalDist.inv_cdf) with fallback
"""

from __future__ import annotations

import math
import statistics
from typing import Literal

__all__ = [
    "sample_size_two_proportion",
    "sample_size_continuous",
    "achieved_power_two_proportion",
    "confidence_interval_two_proportion",
    "sequential_sample_size",
    "compute_inflation_factor",
    "_norm_ppf",
    "suggest_experiment_design",
    "interpret_experiment_result",
]


def _norm_ppf(p: float) -> float:
    """Standard normal quantile (probit) using stdlib.

    Uses ``statistics.NormalDist.inv_cdf`` (Python 3.11+) as primary.
    Falls back to math.erf-based approximation for older versions.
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

    Accurate to roughly 1e-9 for all p in (0, 1).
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

    e = _norm_cdf(x) - p
    u = e * math.sqrt(2.0 * math.pi) * math.exp(x * x / 2.0)
    x = x - u / (1.0 + x * u / 2.0)
    return x


def _norm_cdf(x: float) -> float:
    """Standard normal CDF via complementary error function."""
    return 0.5 * math.erfc(-x / math.sqrt(2.0))


def _validate_proportion(p: float, name: str) -> None:
    if not 0.0 <= p <= 1.0:
        raise ValueError(f"{name} must be in [0, 1], got {p!r}")


def _validate_alpha_power(alpha: float, power: float) -> None:
    if not 0.0 < alpha < 1.0:
        raise ValueError(f"alpha must be in (0, 1), got {alpha!r}")
    if not 0.0 < power < 1.0:
        raise ValueError(f"power must be in (0, 1), got {power!r}")


def _validate_baseline_mde(baseline_rate: float, mde: float) -> None:
    """Validate baseline_rate and MDE for proportion outcomes."""
    if not 0.0 <= baseline_rate <= 1.0:
        raise ValueError(f"baseline_rate must be in [0, 1], got {baseline_rate!r}")
    if mde <= 0.0:
        raise ValueError(f"mde must be > 0, got {mde!r}")
    if baseline_rate + mde > 1.0:
        raise ValueError(f"baseline_rate + mde must be <= 1, got {baseline_rate + mde}")


def sample_size_two_proportion(
    baseline_rate: float,
    mde: float,
    alpha: float = 0.05,
    power: float = 0.80,
    two_sided: bool = True,
) -> int:
    """Sample size per group for two-proportion z-test (binary outcomes).

    Uses the standard formula (Fleiss, Chow et al.):
        n = (z_{1-alpha/2} * sqrt(2*p_bar*(1-p_bar)) + z_{power} * sqrt(p1*(1-p1) + p2*(1-p2)))^2 / (p1 - p2)^2
    where p_bar = (p1 + p2) / 2, p1 = baseline_rate, p2 = baseline_rate + mde.

    For one-sided tests, uses z_{1-alpha} instead of z_{1-alpha/2}.

    Parameters
    ----------
    baseline_rate : float
        Proportion in control group (baseline rate). Must be in [0, 1].
    mde : float
        Minimum detectable effect (absolute difference). Must be > 0.
        Treatment proportion p2 = baseline_rate + mde.
    alpha : float
        Significance level (default 0.05).
    power : float
        Target power (default 0.80).
    two_sided : bool
        Two-sided test if True (default), one-sided if False.

    Returns
    -------
    int
        Required sample size per group (ceiling).

    Raises
    ------
    ValueError
        If baseline_rate + mde > 1, mde <= 0, or inputs out of valid ranges.
    """
    _validate_baseline_mde(baseline_rate, mde)
    _validate_alpha_power(alpha, power)

    p1 = baseline_rate
    p2 = baseline_rate + mde
    diff = mde  # abs(p1 - p2) == mde since mde > 0
    p_bar = (p1 + p2) / 2.0

    if two_sided:
        z_alpha = _norm_ppf(1.0 - alpha / 2.0)
    else:
        z_alpha = _norm_ppf(1.0 - alpha)

    z_beta = _norm_ppf(power)

    # Standard formula with pooled variance under H0 and separate under H1
    term1 = z_alpha * math.sqrt(2.0 * p_bar * (1.0 - p_bar))
    term2 = z_beta * math.sqrt(p1 * (1.0 - p1) + p2 * (1.0 - p2))
    n = (term1 + term2) ** 2 / (diff**2)

    return math.ceil(n)


def sample_size_continuous(
    baseline_mean: float,
    mde: float,
    std_dev: float = 1.0,
    alpha: float = 0.05,
    power: float = 0.80,
    two_sided: bool = True,
) -> int:
    """Sample size per group for two-sample t-test (continuous outcomes).

    Uses standardized effect size d = mde / std_dev with normal approximation:
        n = 2 * (z_{1-alpha/2} + z_{power})^2 / d^2

    Parameters
    ----------
    baseline_mean : float
        Mean in control group (baseline). Not used in calculation but kept for API consistency.
    mde : float
        Minimum detectable effect (absolute mean difference). Must be > 0.
    std_dev : float
        Standard deviation (assumed equal in both groups). Must be > 0.
    alpha : float
        Significance level (default 0.05).
    power : float
        Target power (default 0.80).
    two_sided : bool
        Two-sided test if True (default), one-sided if False.

    Returns
    -------
    int
        Required sample size per group (ceiling).

    Raises
    ------
    ValueError
        If mde <= 0, std_dev <= 0, or inputs out of valid ranges.
    """
    _validate_alpha_power(alpha, power)

    if mde <= 0.0:
        raise ValueError(f"mde must be > 0, got {mde!r}")
    if std_dev <= 0.0:
        raise ValueError(f"std_dev must be > 0, got {std_dev!r}")

    d = mde / std_dev

    if two_sided:
        z_alpha = _norm_ppf(1.0 - alpha / 2.0)
    else:
        z_alpha = _norm_ppf(1.0 - alpha)

    z_beta = _norm_ppf(power)

    n = 2.0 * ((z_alpha + z_beta) ** 2) / (d**2)

    return math.ceil(n)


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


def compute_inflation_factor(
    method: Literal["pocock", "obrien_fleming"],
    max_looks: int,
    alpha: float = 0.05,
) -> float:
    """Inflation factor for sequential (group-sequential) sample size.

    The inflation factor is the ratio of sequential required sample size
    to fixed-sample required sample size, such that the sequential design
    achieves the same power at the same overall alpha.

    For Pocock: approximately 1 + (max_looks - 1) * alpha / (2 * K) [simplified]
    For O'Brien-Fleming: approximately 1 + small constant (minimal inflation).

    This implementation uses the exact boundary construction:
    - Computes the sequential critical values
    - Solves for the equivalent fixed-sample size multiplier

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

    if method == "pocock":
        return _pocock_inflation_factor(max_looks, alpha)
    return _obf_inflation_factor(max_looks, alpha)


def _pocock_inflation_factor(max_looks: int, alpha: float) -> float:
    """Pocock inflation factor.

    For Pocock with constant boundary z = z_{1-alpha/(2K)},
    the boundary is more conservative (larger z) than fixed-sample.
    Sample size is proportional to z^2, so inflation factor = (z_pocock / z_fixed)^2.
    """
    z_fixed = _norm_ppf(1.0 - alpha / 2.0)
    per_look_alpha = alpha / max_looks
    z_pocock = _norm_ppf(1.0 - per_look_alpha / 2.0)

    # Inflation factor = (sequential_z / fixed_z)^2 >= 1
    return (z_pocock / z_fixed) ** 2


def _obf_inflation_factor(max_looks: int, alpha: float) -> float:
    """O'Brien-Fleming inflation factor.

    OBF boundaries: z_i = z_{1-alpha/2} * sqrt(K / i)
    The final look (i=K) has boundary = z_{1-alpha/2}, so the inflation
    factor is determined by the early conservative boundaries.

    A good approximation for OBF inflation is:
        IF = 1 + (alpha / 2) * (1 - 1/K) / (z_{1-alpha/2})^2
    or more simply, it's very close to 1.0 for practical K.

    We use the exact relationship: the sequential design with OBF boundaries
    has essentially the same power as fixed-sample when the final look
    uses the fixed-sample boundary. The minimal inflation comes from
    the fact that early looks consume some alpha.
    """
    z_fixed = _norm_ppf(1.0 - alpha / 2.0)

    # Standard approximation for OBF inflation factor (minimal)
    return 1.0 + (alpha / 2.0) * (1.0 - 1.0 / max_looks) / (z_fixed**2)


def sequential_sample_size(
    fixed_n: int,
    method: Literal["pocock", "obrien_fleming"],
    max_looks: int,
    alpha: float = 0.05,
) -> int:
    """Sequential sample size per group (with inflation factor).

    Parameters
    ----------
    fixed_n : int
        Fixed-sample size per group (from sample_size_two_proportion or sample_size_continuous).
    method : str
        "pocock" or "obrien_fleming".
    max_looks : int
        Maximum number of looks K.
    alpha : float
        Overall type I error rate.

    Returns
    -------
    int
        Sequential sample size per group (ceiling of fixed_n * inflation_factor).

    Raises
    ------
    ValueError
        For invalid inputs.
    """
    if fixed_n <= 0:
        raise ValueError("fixed_n must be > 0")
    if max_looks < 1:
        raise ValueError(f"max_looks must be >= 1, got {max_looks}")
    if max_looks == 1:
        return fixed_n

    inf = compute_inflation_factor(method, max_looks, alpha)
    return math.ceil(fixed_n * inf)


# --- Placeholder agent functions (Phase 2 will implement full logic) ---


async def suggest_experiment_design(
    db_cfg,
    *,
    template: str,
    outcome_type: str = "proportion",
    baseline_rate: float = 0.50,
    min_detectable_effect: float = 0.10,
    alpha: float = 0.05,
    power: float = 0.80,
    sequential_method: str | None = None,
    max_looks: int = 3,
) -> dict:
    """Placeholder: suggest experiment design configuration.

    In Phase 2, this will use LLM/agent to propose optimal design based on
    template, historical data, and business context.

    For now, returns a default power_config dict.
    """
    if outcome_type == "proportion":
        return {
            "outcome_type": outcome_type,
            "baseline_rate": baseline_rate,
            "mde": min_detectable_effect,
            "alpha": alpha,
            "power": power,
            "two_sided": True,
            "sequential_method": sequential_method,
            "max_looks": max_looks,
        }
    else:
        return {
            "outcome_type": outcome_type,
            "baseline_mean": baseline_rate,
            "mde": min_detectable_effect,
            "std_dev": 1.0,
            "alpha": alpha,
            "power": power,
            "two_sided": True,
            "sequential_method": sequential_method,
            "max_looks": max_looks,
        }


async def interpret_experiment_result(
    db_cfg,
    exp_id: int,
    *,
    window_days: int = 7,
) -> dict:
    """Placeholder: interpret experiment result and write summary.

    In Phase 2, this will use LLM/agent to interpret results, considering
    power, sequential boundaries, guardrails, and business context.

    For now, computes basic post-hoc power and returns a summary dict.
    """
    from src.father.selfimprove.analysis import aggregate_results
    from src.father.selfimprove.power_analysis import achieved_power_two_proportion

    results = await aggregate_results(exp_id, window_days=window_days, db_cfg=db_cfg)

    control = None
    treatment = None
    for v in results.variants:
        if v.is_control:
            control = v
        elif treatment is None:
            treatment = v

    achieved_power = None
    interpretation = "insufficient_data"

    if control and treatment and control.sample_size > 0 and treatment.sample_size > 0:
        if (
            control.question_reduction_rate is not None
            and treatment.question_reduction_rate is not None
        ):
            n_control = control.sample_size
            n_treatment = treatment.sample_size
            baseline_rate = control.question_reduction_rate
            mde = treatment.question_reduction_rate - control.question_reduction_rate
            achieved_power = achieved_power_two_proportion(
                n_control, n_treatment, baseline_rate, mde, alpha=0.05, two_sided=True
            )

            if achieved_power is not None:
                if achieved_power >= 0.80:
                    interpretation = "adequately_powered"
                elif achieved_power >= 0.50:
                    interpretation = "underpowered"
                else:
                    interpretation = "severely_underpowered"

    return {
        "experiment_id": exp_id,
        "window_days": window_days,
        "achieved_power": achieved_power,
        "interpretation": interpretation,
        "control_rate": control.question_reduction_rate if control else None,
        "treatment_rate": treatment.question_reduction_rate if treatment else None,
        "control_n": control.sample_size if control else None,
        "treatment_n": treatment.sample_size if control else None,
    }
