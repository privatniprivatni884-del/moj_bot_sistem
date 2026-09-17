"""Experiment result interpretation (markdown summary)."""

from __future__ import annotations

import logging

from src.config import DatabaseConfig
from src.father.selfimprove.power_analysis import (
    achieved_power_two_proportion,
    confidence_interval_two_proportion,
)

logger = logging.getLogger(__name__)


async def interpret_experiment_result(
    db_cfg: DatabaseConfig | None = None,
    exp_id: int = 0,
    *,
    window_days: int = 7,
) -> str:
    """Interpret experiment result and generate markdown summary.

    Called from conclude_experiment to populate Experiment.summary.

    Args:
        db_cfg: Database configuration
        exp_id: Experiment ID
        window_days: Measurement window

    Returns:
        Markdown-formatted summary string.
    """
    from src.father.selfimprove.analysis import aggregate_results
    from src.father.selfimprove.experiment import get_experiment

    if db_cfg is None:
        db_cfg = DatabaseConfig()

    try:
        exp = await get_experiment(db_cfg, exp_id)
        exp_name = exp.name if exp else f"Experiment #{exp_id}"
    except Exception:
        exp_name = f"Experiment #{exp_id}"

    try:
        results = await aggregate_results(exp_id, window_days=window_days, db_cfg=db_cfg)
    except Exception as e:
        logger.warning(f"Failed to aggregate results for exp {exp_id}: {e}")
        return f"## {exp_name} Result\n\n❌ **Error**: Could not retrieve results: {e}"

    control = None
    treatment = None
    for v in results.variants:
        if v.is_control:
            control = v
        elif treatment is None:
            treatment = v

    if not control or not treatment:
        return f"## {exp_name} Result\n\n❌ **Error**: Could not identify control/treatment variants."

    # Build result summary
    lines = [f"## {exp_name} Result", ""]

    # Initialize achieved_power to avoid UnboundLocalError
    achieved_power = None

    # Sample sizes
    lines.append(f"**Sample Sizes**: Control={control.sample_size:,}, Treatment={treatment.sample_size:,}")

    # Rates
    if control.question_reduction_rate is not None and treatment.question_reduction_rate is not None:
        cr = control.question_reduction_rate
        tr = treatment.question_reduction_rate
        diff = tr - cr
        lines.append(f"**Rates**: Control={cr:.1%}, Treatment={tr:.1%}, Difference={diff:+.1%}")

        # Significance
        if treatment.p_value is not None:
            p_val = treatment.p_value
            if p_val < 0.05:
                sig = "✅ **Significant**"
            elif p_val < 0.10:
                sig = "⚠️ **Marginally significant**"
            else:
                sig = "❌ **Not significant**"
            lines.append(f"**p-value**: {p_val:.4f} ({sig})")

        # Achieved power
        achieved_power = None
        if cr > 0 and control.sample_size > 0 and treatment.sample_size > 0:
            mde = diff
            if mde > 0:
                try:
                    achieved_power = achieved_power_two_proportion(
                        n_control=control.sample_size,
                        n_treatment=treatment.sample_size,
                        baseline_rate=cr,
                        mde=mde,
                        alpha=0.05,
                        two_sided=True,
                    )
                except Exception:
                    pass

        if achieved_power is not None:
            lines.append(f"**Achieved Power**: {achieved_power:.0%}")

        # Confidence interval
        try:
            ci_low, ci_high = confidence_interval_two_proportion(
                n_control=control.sample_size,
                n_treatment=treatment.sample_size,
                baseline_rate=cr,
                mde=diff,
                alpha=0.05,
                method="wald",
            )
            lines.append(f"**95% CI for Difference**: [{ci_low:+.1%}, {ci_high:+.1%}]")
        except Exception:
            pass

    lines.append("")

    # Recommendation
    winner = None
    if treatment.p_value is not None and treatment.p_value < 0.05 and diff > 0:
        winner = treatment.variant_name
        lines.append(f"**Winner**: **{winner}** (Variant {treatment.variant_id})")
        if achieved_power is not None and achieved_power >= 0.8:
            lines.append("**Recommendation**: 🚀 Rollout to 100% traffic.")
        elif achieved_power is not None and achieved_power >= 0.5:
            lines.append("**Recommendation**: ✅ Consider rollout with monitoring (moderate power).")
        else:
            lines.append("**Recommendation**: ⚠️ Low power — consider replication before full rollout.")
    elif treatment.p_value is not None and treatment.p_value < 0.05 and diff < 0:
        winner = control.variant_name
        lines.append(f"**Winner**: **{winner}** (Control)")
        lines.append("**Recommendation**: Keep current variant (control won).")
    else:
        lines.append("**Winner**: No clear winner (not significant)")
        if achieved_power is not None:
            if achieved_power < 0.5:
                lines.append("**Note**: ⚠️ Severely underpowered — consider replication with larger sample.")
            elif achieved_power < 0.8:
                lines.append("**Note**: ⚠️ Underpowered — inconclusive result, consider extending experiment.")
            else:
                lines.append("**Note**: Adequately powered — no detectable effect at this MDE.")
        else:
            lines.append("**Note**: Insufficient data for power assessment.")

    return "\n".join(lines)
