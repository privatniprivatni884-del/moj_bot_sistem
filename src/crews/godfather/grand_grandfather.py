from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from src.crews.father.config import estimate_cost
from src.crews.godfather.config import godfather_get_llm
from src.crews.godfather.db import get_decisions_for_weekly_review, has_weekly_review_run_this_week
from src.crews.models import WeeklyReview

logger = logging.getLogger(__name__)

REVIEW_PROMPT = """Ti si Vrhovni cuvar ideologije. Pregledaj odluke iz protekle nedelje.

Odluke:
{decisions_text}

Proveri da li nesto zvuci korporativno, agresivno ili manipulativno.
Odgovori JSON:
  week_start: "{week_start}"
  total_decisions: N
  approved: N
  vetoed: N
  summary: rezime na srpskom
  concerns: ["problem1", "problem2"] ili prazan niz
"""

WEEKLY_REVIEW_INTERVAL = 604800  # 7 days in seconds


async def run_weekly_review(decisions: list[dict], cost_tracker=None) -> WeeklyReview:
    week_start = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    decisions_text = "\n".join(
        f"- {d['decision_type']}: {d['status']} — {d.get('summary', '')}"
        for d in decisions
    )
    prompt = REVIEW_PROMPT.format(
        week_start=week_start,
        decisions_text=decisions_text,
    )
    try:
        llm = godfather_get_llm()
        raw = llm.generate(prompt)
        if cost_tracker and llm.last_usage:
            await cost_tracker.log_call(
                agent_role="grand_grandfather",
                model=llm.model,
                input_tokens=llm.last_usage.prompt_tokens or 0,
                output_tokens=llm.last_usage.completion_tokens or 0,
                cost=estimate_cost(
                    llm.model,
                    llm.last_usage.prompt_tokens or 0,
                    llm.last_usage.completion_tokens or 0,
                ),
                duration_ms=0,
            )
        data = json.loads(raw)
        return WeeklyReview(**data)
    except Exception:
        logger.exception("Grand-Grandfather review failed")
        return WeeklyReview(
            week_start=week_start,
            total_decisions=len(decisions),
            summary="Greska u review-u",
            concerns=["Automatski review nije uspeo"],
        )


async def run_weekly_review_if_due(db_cfg, cost_tracker=None) -> WeeklyReview | None:
    """Run Grand-Grandfather review if 7+ days have passed since last review."""
    if await has_weekly_review_run_this_week(db_cfg):
        return None
    decisions = await get_decisions_for_weekly_review(db_cfg)
    if not decisions:
        return None
    review = await run_weekly_review(decisions, cost_tracker=cost_tracker)
    await _store_weekly_review(db_cfg, review)
    return review


async def _store_weekly_review(db_cfg, review: WeeklyReview) -> None:
    """Persist weekly review result to DB as an insight log entry."""
    from src.crews.father.db import log_decision_event

    await log_decision_event(
        db_cfg=db_cfg,
        decision_id=0,
        event_type="weekly_review",
        actor="grand_grandfather",
        notes=review.model_dump_json(),
    )
