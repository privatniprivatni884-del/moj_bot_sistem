"""Risk classification and budgets for optimizer change proposals."""

from __future__ import annotations

from datetime import date

import src.database as database
from src.father.selfimprove.optimizer_config import get_optimizer_config

__all__ = [
    "classify_risk",
    "RISK_BUDGETS",
    "budget_available",
]


RISK_BUDGETS = {"low": 3, "medium": 1, "high": 1}

_CHANGE_TYPE_RISK = {
    "prompt_tweak": "low",
    "few_shot": "low",
    "heuristic_threshold": "medium",
    "prompt_structure": "high",
    "model_config": "high",
    "code_change": "high",
}


def classify_risk(change_type: str) -> str:
    return _CHANGE_TYPE_RISK.get(change_type, "high")


async def budget_available(db_cfg, risk_level: str, day: date | None = None) -> bool:
    day = day or date.today()
    limit = await get_optimizer_config(db_cfg, "change_budget", default=RISK_BUDGETS)
    if isinstance(limit, dict):
        limit = limit.get(risk_level, RISK_BUDGETS[risk_level])
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        from sqlalchemy import func, select

        from src.models.father import OptimizerChangeProposal
        count = await session.scalar(
            select(func.count(OptimizerChangeProposal.id)).where(
                OptimizerChangeProposal.risk_level == risk_level,
                func.date(OptimizerChangeProposal.created_at) == day,
                OptimizerChangeProposal.status == "approved",
            )
        )
    return (count or 0) < limit
