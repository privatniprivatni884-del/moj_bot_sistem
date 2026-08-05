from __future__ import annotations

import asyncio
import logging

from src.crews.godfather.circuit_breaker import CircuitBreaker, CircuitBreakerConfig
from src.crews.godfather.cost_tracker import CostTracker
from src.crews.godfather.db import get_pending_escalations
from src.crews.godfather.grand_grandfather import run_weekly_review_if_due
from src.crews.godfather.orchestrator import Orchestrator
from src.crews.godfather.strategist_crew import analyze_escalation

logger = logging.getLogger(__name__)

PENDING_CHECK_INTERVAL = 60
WEEKLY_REVIEW_CHECK_INTERVAL = 3600  # once per hour check if weekly review due


async def godfather_ai_loop(app) -> None:
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        logger.error("No db_cfg in app, Godfather AI loop disabled")
        return

    orchestrator = Orchestrator(db_cfg)
    cost_tracker = CostTracker(db_cfg)
    circuit_breaker = CircuitBreaker(CircuitBreakerConfig())
    app["_circuit_breaker"] = circuit_breaker

    cycle_count = 0
    while True:
        try:
            await asyncio.sleep(PENDING_CHECK_INTERVAL)
            cb_status = circuit_breaker.status()
            if cb_status["state"] == "open":
                logger.warning("Circuit breaker open: %s", cb_status["reason"])
                continue

            pending = await get_pending_escalations(db_cfg)
            for escalation in pending:
                if circuit_breaker.status()["state"] == "open":
                    break
                decision = await analyze_escalation(escalation, cost_tracker=cost_tracker)
                circuit_breaker.record_decision(decision.decision)

                if decision.decision == "approved":
                    await orchestrator.approve(
                        escalation["id"],
                        solution={
                            "summary": decision.summary,
                            "analysis": decision.analysis,
                            "solution": decision.solution,
                            "alternatives": decision.alternatives,
                            "risks": decision.risks,
                            "impact": decision.impact,
                            "cost_estimate": decision.cost_estimate,
                        },
                    )
                elif decision.decision == "rejected":
                    await orchestrator.reject(escalation["id"], reason=decision.summary)
                else:
                    await orchestrator.need_human(escalation["id"], reason=decision.summary)

                daily = await cost_tracker.daily_total()
                circuit_breaker.record_cost(daily)

            cycle_count += 1
            if cycle_count * PENDING_CHECK_INTERVAL >= WEEKLY_REVIEW_CHECK_INTERVAL:
                cycle_count = 0
                review = await run_weekly_review_if_due(db_cfg, cost_tracker=cost_tracker)
                if review:
                    logger.info("Grand-Grandfather review: %s", review.summary)

        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Godfather AI loop failed")
