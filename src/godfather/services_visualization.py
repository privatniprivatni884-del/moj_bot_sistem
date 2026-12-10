from __future__ import annotations

from src.database import get_sessionmaker
from src.father.selfimprove.cross_template_analysis import aggregate_results_cross_template
from src.father.selfimprove.experiment import list_experiments
from src.father.selfimprove.metrics import (
    get_bandit_allocation_history,
    get_guardrail_events,
    get_sequential_test_history,
)
from src.father.selfimprove.metrics import (
    get_cross_template_results as get_cross_template_results_metrics,
)


async def get_bandit_visualization(bot_id: str, exp_id: int, db_cfg) -> dict:
    """Wrap get_bandit_allocation_history with bot_id context for API layer."""
    return await get_bandit_allocation_history(exp_id, db_cfg)


async def get_sequential_visualization(bot_id: str, exp_id: int, db_cfg) -> dict:
    """Wrap get_sequential_test_history with bot_id context for API layer."""
    return await get_sequential_test_history(exp_id, db_cfg)


async def get_guardrail_history(bot_id: str, exp_id: int, db_cfg) -> dict:
    """Wrap get_guardrail_events with bot_id context for API layer."""
    return await get_guardrail_events(exp_id, db_cfg)


async def get_cross_template_results(bot_id: str, exp_id: int, db_cfg) -> dict:
    """Wrap get_cross_template_results with bot_id context for API layer."""
    return await get_cross_template_results_metrics(exp_id, db_cfg)


async def get_cross_template_results_by_bot(bot_id: str, db_cfg) -> dict:
    """Get cross-template results for all experiments of a bot."""
    # Get the bot's template
    from src.models.father import BotRegistry
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        bot = await session.get(BotRegistry, bot_id)
        if not bot:
            return {"bot_id": bot_id, "bridges": [], "experiment_id": None}
        bot_template = bot.template

    experiments = await list_experiments(db_cfg=db_cfg, status=None)
    cross_template_exps = [
        exp for exp in experiments
        if getattr(exp, "cross_template_enabled", False) and getattr(exp, "source_template", None) == bot_template
    ]

    bridges = []
    for exp in cross_template_exps:
        bridge_data = await aggregate_results_cross_template(exp.id, window_days=7, db_cfg=db_cfg)
        cross_template = bridge_data.get("cross_template", {})
        canary_metrics = cross_template.get("canary_metrics", {})

        for target_template, metrics in canary_metrics.items():
            # Deterministic bridge ID from source+target template (stable across restarts)
            bridge_key = f"{exp.source_template}___{target_template}"
            bridges.append({
                "bridge_id": bridge_key,
                "source_template": exp.source_template,
                "target_template": target_template,
                "similarity_score": None,  # not computed yet
                "status": metrics.get("status", "unknown"),
                "canary_percentage": metrics.get("canary_percentage", 0),
                "current_experiments": 1,
                "max_concurrent_experiments": 3,
                "current_rps": 0,
                "max_rps": 100,
                "guardrail_enabled": True,
                "guardrail_cost_multiplier": 2.0,
                "guardrail_outcome_p_threshold": 0.05,
                "propagated_variants": metrics.get("propagated_variants", []),
                "propagation_active": len(metrics.get("propagated_variants", [])) > 0,
            })

    return {
        "bot_id": bot_id,
        "bridges": bridges,
        "experiment_id": cross_template_exps[0].id if cross_template_exps else None,
    }
