"""Per-variant + global daily cost budget (SI-6/7 v1-8/15)."""
from __future__ import annotations

import enum
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select

from src.database import get_sessionmaker
from src.father.observability import metrics
from src.models.father import AiCostLog

__all__ = ["BudgetStatus", "BudgetExceeded", "CostBudget"]


class BudgetStatus(enum.Enum):
    OK = "ok"
    WARNING = "warning"
    EXCEEDED = "exceeded"


class BudgetExceeded(Exception):  # noqa: N818
    def __init__(self, scope: str, spend: float, limit: float) -> None:
        self.scope = scope
        self.spend = spend
        self.limit = limit
        super().__init__(f"cost budget exceeded for {scope}: {spend:.4f} > {limit:.4f}")


class CostBudget:
    def __init__(
        self,
        global_daily_limit_usd: float,
        variant_limits_usd: dict[int, float] | None = None,
        db_cfg: Any = None,
        warning_threshold: float = 0.8,
    ) -> None:
        self.global_limit = global_daily_limit_usd
        self.variant_limits = variant_limits_usd or {}
        self.db_cfg = db_cfg
        self.warning_threshold = warning_threshold

    async def daily_spend(self, scope: str) -> float:
        sm = get_sessionmaker(self.db_cfg)
        today = datetime.now(timezone.utc).date()
        async with sm() as session:
            if scope == "global":
                result = await session.scalar(
                    select(func.coalesce(func.sum(AiCostLog.cost), 0)).where(
                        func.date(AiCostLog.created_at) == today
                    )
                )
            elif scope.startswith("variant:"):
                variant_id = int(scope.split(":", 1)[1])
                result = await session.scalar(
                    select(func.coalesce(func.sum(AiCostLog.cost), 0)).where(
                        func.date(AiCostLog.created_at) == today,
                        AiCostLog.experiment_variant_id == variant_id,
                    )
                )
            else:
                return 0.0
            return float(result or 0)

    async def check(self, variant_id: int | None, cost_usd: float) -> BudgetStatus:
        global_spend = await self.daily_spend("global")
        if global_spend + cost_usd > self.global_limit:
            self._emit_exceeded("global", global_spend + cost_usd, self.global_limit)
            raise BudgetExceeded("global", global_spend + cost_usd, self.global_limit)
        if variant_id is not None and variant_id in self.variant_limits:
            variant_spend = await self.daily_spend(f"variant:{variant_id}")
            v_limit = self.variant_limits[variant_id]
            if variant_spend + cost_usd > v_limit:
                self._emit_exceeded(f"variant:{variant_id}", variant_spend + cost_usd, v_limit)
                raise BudgetExceeded(f"variant:{variant_id}", variant_spend + cost_usd, v_limit)
            if variant_spend + cost_usd >= self.warning_threshold * v_limit:
                self._emit_daily("variant", variant_id, variant_spend + cost_usd)
                return BudgetStatus.WARNING
        if global_spend + cost_usd >= self.warning_threshold * self.global_limit:
            self._emit_daily("global", variant_id, global_spend + cost_usd)
            return BudgetStatus.WARNING
        return BudgetStatus.OK

    @staticmethod
    def _emit_exceeded(scope: str, spend: float, limit: float) -> None:
        if metrics.metric_enabled():
            metrics.cost_budget_exceeded.labels(scope=scope, experiment_id="").inc()
            metrics.llm_daily_cost.labels(scope=scope, experiment_id="").set(spend)

    @staticmethod
    def _emit_daily(scope: str, variant_id: int | None, spend: float) -> None:
        if metrics.metric_enabled():
            labels = {"scope": scope, "experiment_id": str(variant_id or "")}
            metrics.llm_daily_cost.labels(**labels).set(spend)

    async def check_and_record(self, variant_id: int | None, cost_usd: float) -> BudgetStatus:
        """Guard the cost: raises BudgetExceeded when above any limit. Persist happens in CostTracker."""
        return await self.check(variant_id, cost_usd)
