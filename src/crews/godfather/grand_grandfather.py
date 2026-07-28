from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from src.crews.godfather.config import godfather_get_llm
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


async def run_weekly_review(decisions: list[dict]) -> WeeklyReview:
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
