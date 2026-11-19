# src/father/botops/cost_dashboard.py
from __future__ import annotations

import asyncio
import logging
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from src.father.botops.model_router import ModelRouter

logger = logging.getLogger(__name__)


@dataclass
class CostSnapshot:
    timestamp: datetime
    bot_id: str
    model: str
    tier: str
    tokens_in: int
    tokens_out: int
    cost_usd: float
    requests: int


@dataclass
class AggregatedCosts:
    by_model: Dict[str, float]      # model -> cost_usd
    by_tier: Dict[str, float]       # tier -> cost_usd
    by_bot: Dict[str, float]        # bot_id -> cost_usd
    total_usd: float
    period_start: datetime
    period_end: datetime


@dataclass
class CostAlert:
    type: str  # "daily_budget_exceeded", "model_budget_exceeded", "tier_budget_exceeded"
    message: str
    current_value: float
    threshold: float
    bot_id: Optional[str] = None
    model: Optional[str] = None


class CostDashboard:
    """Cost Dashboard for BotOps - provides real-time cost tracking and alerts."""

    # Model pricing (USD per 1M tokens)
    MODEL_PRICING = {
        # Free models
        "llama-3.1-8b-instant": {"input": 0.0, "output": 0.0},
        "google/gemma-2-9b-it:free": {"input": 0.0, "output": 0.0},
        "mistralai/mistral-7b-instruct:free": {"input": 0.0, "output": 0.0},
        "Qwen/Qwen2.5-7B-Instruct-Turbo": {"input": 0.0, "output": 0.0},
        "phi3.5:mini": {"input": 0.0, "output": 0.0},
        "llama3.2:3b": {"input": 0.0, "output": 0.0},
        # Paid models
        "llama-3.1-70b-versatile": {"input": 0.59, "output": 0.79},
        "openai/gpt-4o-mini": {"input": 0.15, "output": 0.60},
        "anthropic/claude-3.5-haiku": {"input": 0.25, "output": 1.25},
    }

    def __init__(
        self,
        db_cfg: Any,
        model_router: ModelRouter,
        config: dict,
        session_factory: Optional[Callable[[], Any]] = None,
    ):
        self.db_cfg = db_cfg
        self.router = model_router
        self.config = config
        self.sse_interval = config.get("sse_interval_seconds", 5)
        self.history_hours = config.get("history_retention_hours", 24)
        self.alert_thresholds = config.get("alert_thresholds", {})
        self._session_factory = session_factory or (lambda: None)

    async def _get_session(self):
        """Get a session from the factory. For testing, returns a mock."""
        factory = self._session_factory
        return factory()

    def _calculate_cost(self, model: str, tokens_in: int, tokens_out: int) -> float:
        """Calculate cost in USD for given model and token counts."""
        pricing = self.MODEL_PRICING.get(model, {"input": 0.0, "output": 0.0})
        input_cost = (tokens_in / 1_000_000) * pricing["input"]
        output_cost = (tokens_out / 1_000_000) * pricing["output"]
        return input_cost + output_cost

    def _get_tier_for_model(self, model: str) -> str:
        """Get tier for a model from router configuration."""
        for endpoint in self.router.model_chain:
            if endpoint.model_id == model:
                return endpoint.tier.value
        return "unknown"

    async def get_current_snapshot(self) -> List[CostSnapshot]:
        """Get latest cost data for all active models/bots from the last hour."""
        session = await self._get_session()
        if session is None:
            return []

        try:
            async with session as session:
                from sqlalchemy import select

                from src.models.father import AiCostLog

                # Get cost data from last hour
                cutoff = datetime.now(timezone.utc) - timedelta(hours=1)
                result = await session.execute(
                    select(AiCostLog).where(AiCostLog.created_at >= cutoff)
                )
                cost_logs = result.scalars().all()

                snapshots = []
                for log in cost_logs:
                    model = log.model_name
                    tier = self._get_tier_for_model(model)
                    cost = self._calculate_cost(model, log.tokens_in, log.tokens_out)

                    snapshots.append(CostSnapshot(
                        timestamp=log.created_at,
                        bot_id=log.bot_id,
                        model=model,
                        tier=tier,
                        tokens_in=log.tokens_in,
                        tokens_out=log.tokens_out,
                        cost_usd=cost,
                        requests=1,  # Each log entry = 1 request
                    ))

                return snapshots
        except Exception as e:
            logger.warning("Failed to get cost snapshot: %s", e)
            return []

    async def get_aggregated(self, hours: int = 24) -> AggregatedCosts:
        """Get aggregated costs for time period."""
        session = await self._get_session()
        if session is None:
            now = datetime.now(timezone.utc)
            return AggregatedCosts(
                by_model={},
                by_tier={},
                by_bot={},
                total_usd=0.0,
                period_start=now - timedelta(hours=hours),
                period_end=now,
            )

        try:
            async with session as session:
                from sqlalchemy import select

                from src.models.father import AiCostLog

                cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
                result = await session.execute(
                    select(AiCostLog).where(AiCostLog.created_at >= cutoff)
                )
                cost_logs = result.scalars().all()

                by_model: Dict[str, float] = {}
                by_tier: Dict[str, float] = {}
                by_bot: Dict[str, float] = {}
                total_usd = 0.0

                for log in cost_logs:
                    model = log.model_name
                    tier = self._get_tier_for_model(model)
                    cost = self._calculate_cost(model, log.tokens_in, log.tokens_out)

                    by_model[model] = by_model.get(model, 0.0) + cost
                    by_tier[tier] = by_tier.get(tier, 0.0) + cost
                    by_bot[log.bot_id] = by_bot.get(log.bot_id, 0.0) + cost
                    total_usd += cost

                now = datetime.now(timezone.utc)
                return AggregatedCosts(
                    by_model=by_model,
                    by_tier=by_tier,
                    by_bot=by_bot,
                    total_usd=total_usd,
                    period_start=now - timedelta(hours=hours),
                    period_end=now,
                )
        except Exception as e:
            logger.warning("Failed to get aggregated costs: %s", e)
            now = datetime.now(timezone.utc)
            return AggregatedCosts(
                by_model={},
                by_tier={},
                by_bot={},
                total_usd=0.0,
                period_start=now - timedelta(hours=hours),
                period_end=now,
            )

    async def check_alerts(self) -> List[CostAlert]:
        """Check if any budget thresholds exceeded."""
        alerts = []

        # Get current day's aggregated costs
        agg = await self.get_aggregated(24)

        # Check daily budget
        daily_budget = self.alert_thresholds.get("daily_budget_usd", 10.0)
        if agg.total_usd > daily_budget:
            alerts.append(CostAlert(
                type="daily_budget_exceeded",
                message=f"Daily budget exceeded: ${agg.total_usd:.4f} > ${daily_budget:.2f}",
                current_value=agg.total_usd,
                threshold=daily_budget,
            ))

        # Check per-model budget
        model_budget = self.alert_thresholds.get("model_budget_usd", 5.0)
        for model, cost in agg.by_model.items():
            if cost > model_budget:
                alerts.append(CostAlert(
                    type="model_budget_exceeded",
                    message=f"Model {model} budget exceeded: ${cost:.4f} > ${model_budget:.2f}",
                    current_value=cost,
                    threshold=model_budget,
                    model=model,
                ))

        # Check per-tier budget (optional, can be added to config)
        tier_budgets = self.alert_thresholds.get("tier_budgets", {})
        for tier, cost in agg.by_tier.items():
            threshold = tier_budgets.get(tier)
            if threshold and cost > threshold:
                alerts.append(CostAlert(
                    type="tier_budget_exceeded",
                    message=f"Tier {tier} budget exceeded: ${cost:.4f} > ${threshold:.2f}",
                    current_value=cost,
                    threshold=threshold,
                    model=None,  # tier-level, not model-specific
                ))

        return alerts

    async def sse_generator(self):
        """Async generator for SSE stream."""
        while True:
            try:
                snapshot = await self.get_current_snapshot()
                aggregated = await self.get_aggregated(1)  # Last hour
                alerts = await self.check_alerts()

                yield {
                    "type": "cost_update",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "snapshots": [asdict(s) for s in snapshot],
                    "aggregated": asdict(aggregated),
                    "alerts": [asdict(a) for a in alerts],
                }
            except Exception as e:
                logger.error("Error in SSE generator: %s", e)
                yield {
                    "type": "error",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "message": str(e),
                }

            await asyncio.sleep(self.sse_interval)
