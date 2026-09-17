from __future__ import annotations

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
