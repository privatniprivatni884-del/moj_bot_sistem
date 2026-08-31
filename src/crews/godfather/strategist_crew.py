from __future__ import annotations

import json
import logging

from src.crews.father.config import estimate_cost
from src.crews.godfather.config import godfather_get_llm
from src.crews.models import StrategistDecision

logger = logging.getLogger(__name__)

STRATEGIST_PROMPT = """Ti si Strateg sistema. Analiziraj eskalaciju od Father-a.

Tip: {decision_type}
Opis: {summary}
Rizik: {risk_level}

Detaljno analiziraj i ponudi resenje. Odgovori JSON:
  decision: "approved", "rejected", "need_human"
  summary: kratak zakljucak
  analysis: detaljna analiza (sta, zasto, ko je pogodjen)
  solution: predlog resenja
  alternatives: ["alt1", "alt2"]
  risks: ["risk1", "risk2"]
  impact: ocekivani efekat
  cost_estimate: procena implementacije
"""


async def analyze_escalation(escalation: dict, cost_tracker=None) -> StrategistDecision:
    _llm = godfather_get_llm()
    prompt = STRATEGIST_PROMPT.format(
        decision_type=escalation.get("decision_type", "unknown"),
        summary=escalation.get("summary", ""),
        risk_level=escalation.get("risk_level", "info"),
    )
    try:
        raw = await _llm.generate(prompt)
        if cost_tracker and _llm.last_usage:
            await cost_tracker.log_call(
                agent_role="strategist",
                model=_llm.model,
                input_tokens=_llm.last_usage.prompt_tokens or 0,
                output_tokens=_llm.last_usage.completion_tokens or 0,
                cost=estimate_cost(
                    _llm.model,
                    _llm.last_usage.prompt_tokens or 0,
                    _llm.last_usage.completion_tokens or 0,
                ),
                duration_ms=0,
                bot_id=escalation.get("bot_id"),
            )
        data = json.loads(raw)
        return StrategistDecision(**data)
    except Exception:
        logger.exception("Strategist analysis failed")
        return StrategistDecision(
            decision="need_human",
            summary="Greska u analizi",
            analysis="LLM poziv nije uspeo",
            solution="Pitaj coveka",
            alternatives=[],
            risks=[],
            impact="Nepoznat",
            cost_estimate="?",
        )
