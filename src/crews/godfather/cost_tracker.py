from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.observability.cost_budget import CostBudget
from src.models.father import AiCostLog


class CostTracker:
    def __init__(self, db_cfg: DatabaseConfig):
        self.db_cfg = db_cfg

    async def log_call(
        self,
        agent_role: str,
        model: str,
        input_tokens: int,
        output_tokens: int,
        cost: float,
        duration_ms: int,
        success: bool = True,
        error_message: str | None = None,
        bot_id: str | None = None,
        experiment_id: int | None = None,
        experiment_variant_id: int | None = None,
        budget: CostBudget | None = None,
    ) -> None:
        if budget is not None:
            await budget.check_and_record(experiment_variant_id, cost)
        sm = get_sessionmaker(self.db_cfg)
        async with sm() as session:
            record = AiCostLog(
                agent_role=agent_role,
                model=model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost=cost,
                duration_ms=duration_ms,
                success=success,
                error_message=error_message,
                bot_id=bot_id,
                experiment_id=experiment_id,
                experiment_variant_id=experiment_variant_id,
            )
            session.add(record)
            await session.commit()

    async def daily_total(self) -> float:
        sm = get_sessionmaker(self.db_cfg)
        async with sm() as session:
            today = datetime.now(timezone.utc).date()
            result = await session.scalar(
                select(func.coalesce(func.sum(AiCostLog.cost), 0)).where(
                    func.date(AiCostLog.created_at) == today
                )
            )
            return float(result or 0)
