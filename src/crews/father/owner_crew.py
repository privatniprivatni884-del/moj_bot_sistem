from __future__ import annotations

import json
import logging

from src.crews.father.config import estimate_cost, father_get_llm
from src.crews.models import MentorInsight

logger = logging.getLogger(__name__)

OWNER_PROMPT_TEMPLATE = """Ti si Mentor za vlasnike biznisa. Analiziraj podatke vlasnika i predlozi akciju.

Vlasnik: {business_name}
Usluga: {service_count}
Zaposlenih: {employee_count}

Odgovori JSON:
  action: "ask_owner" (pitanje vlasniku), "alert" (upozorenje), "escalate" (posalji Godfather-u), "nothing"
  message: poruka na srpskom
  target: "owner", "system"
  severity: "critical", "warning", "info"
"""


async def analyze_owner(owner_data: dict, cost_tracker=None) -> MentorInsight:
    _llm = father_get_llm()
    prompt = OWNER_PROMPT_TEMPLATE.format(
        business_name=owner_data.get("business_name", "Nepoznat"),
        service_count=owner_data.get("service_count", 0),
        employee_count=owner_data.get("employee_count", 0),
    )
    try:
        raw = await _llm.generate(prompt)
        if cost_tracker and _llm.last_usage:
            await cost_tracker.log_call(
                agent_role="owner_crew",
                model=_llm.model,
                input_tokens=_llm.last_usage.prompt_tokens or 0,
                output_tokens=_llm.last_usage.completion_tokens or 0,
                cost=estimate_cost(
                    _llm.model,
                    _llm.last_usage.prompt_tokens or 0,
                    _llm.last_usage.completion_tokens or 0,
                ),
                duration_ms=0,
            )
        data = json.loads(raw)
        return MentorInsight(**data)
    except Exception:
        logger.exception("Owner analysis failed for %s", owner_data.get("business_name"))
        return MentorInsight(action="nothing", message="Greska u analizi")
