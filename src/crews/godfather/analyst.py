from __future__ import annotations

import json
import logging

from src.crews.godfather.config import godfather_get_llm

logger = logging.getLogger(__name__)

ANALYST_PROMPT = """Ti si analyst sistema. Produi analizu eskalacije.

Tip: {decision_type}
Opis: {summary}

Dodatna analiza — sta jos treba uzeti u obzir? JSON odgovor.
"""


async def run_analysis(escalation: dict) -> dict:
    llm = godfather_get_llm()
    prompt = ANALYST_PROMPT.format(
        decision_type=escalation.get("decision_type", "unknown"),
        summary=escalation.get("summary", ""),
    )
    try:
        raw = llm.generate(prompt)
        extra = json.loads(raw)
    except Exception:
        logger.exception("Analysis enrichment failed")
        extra = {"additional_insight": "Greska u analizi"}
    return {
        "original_type": escalation.get("decision_type"),
        "original_summary": escalation.get("summary"),
        "enriched_analysis": extra,
    }
