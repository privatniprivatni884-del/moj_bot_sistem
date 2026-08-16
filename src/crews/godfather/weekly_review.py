from __future__ import annotations

import asyncio
import json
import logging

from src.crews.godfather.analyst import _validate_content_gap
from src.crews.godfather.circuit_breaker import CircuitBreaker, CircuitBreakerConfig
from src.crews.godfather.cost_tracker import CostTracker
from src.crews.godfather.db import get_pending_escalations, mark_proposal_notified
from src.crews.godfather.grand_grandfather import run_weekly_review_if_due
from src.crews.godfather.orchestrator import Orchestrator
from src.crews.godfather.strategist_crew import analyze_escalation
from src.father.selfimprove.detect import GapProposal
from src.godfather.telegram.proposal_notify import notify_owner_proposal

logger = logging.getLogger(__name__)

PENDING_CHECK_INTERVAL = 60
WEEKLY_REVIEW_CHECK_INTERVAL = 3600  # once per hour check if weekly review due

_GAP_META_FIELDS = {"gap_type", "source_bot_id", "notified", "notified_at", "notified_verdict"}


def _gap_proposal_from_details(escalation: dict) -> GapProposal | None:
    details = escalation.get("details") or "{}"
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except (json.JSONDecodeError, TypeError):
            details = {}
    gap_type = details.get("gap_type")
    if not gap_type:
        return None
    suggestion = {k: v for k, v in details.items() if k not in _GAP_META_FIELDS}
    return GapProposal(
        gap_type=gap_type,
        summary=escalation.get("summary") or "",
        suggestion=suggestion,
    )


async def _process_content_gap(app, escalation: dict) -> None:
    details = escalation.get("details") or {}
    if isinstance(details, str):
        try:
            details = json.loads(details)
        except (json.JSONDecodeError, TypeError):
            details = {}
    if details.get("notified"):
        return
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        logger.error("No db_cfg in app, skipping content_gap %s", escalation.get("id"))
        return
    verdict = _validate_content_gap(escalation)
    proposal = _gap_proposal_from_details(escalation)
    if proposal is None:
        logger.warning("Cannot build proposal for decision %s", escalation.get("id"))
        return
    sent = await notify_owner_proposal(
        app, escalation["id"], proposal, verdict["verdict"], verdict.get("reasons")
    )
    if sent:
        await mark_proposal_notified(db_cfg, escalation["id"], verdict["verdict"])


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
                if escalation.get("decision_type") == "content_gap":
                    await _process_content_gap(app, escalation)
                    continue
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
