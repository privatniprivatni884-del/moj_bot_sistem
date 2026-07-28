from __future__ import annotations

import json
import logging

from src.crews.father.config import father_get_llm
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


async def analyze_owner(owner_data: dict) -> MentorInsight:
    prompt = OWNER_PROMPT_TEMPLATE.format(
        business_name=owner_data.get("business_name", "Nepoznat"),
        service_count=owner_data.get("service_count", 0),
        employee_count=owner_data.get("employee_count", 0),
    )
    try:
        raw = father_get_llm().generate(prompt)
        data = json.loads(raw)
        return MentorInsight(**data)
    except Exception:
        logger.exception("Owner analysis failed for %s", owner_data.get("business_name"))
        return MentorInsight(action="nothing", message="Greska u analizi")
