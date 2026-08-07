from __future__ import annotations

import json
import logging

from src.crews.father.config import estimate_cost, father_get_llm
from src.crews.models import ClientInsight

logger = logging.getLogger(__name__)

CLIENT_PROMPT_TEMPLATE = """Ti si Koordinator za klijente. Analiziraj podatke.

Klijent: {client_name}
Otkazivanja: {cancellations}
No-show: {no_shows}

Odgovori JSON:
  action: "suggest_reminder", "alert_client", "escalate", "nothing"
  message: poruka na srpskom
  client_name: "{client_name}"
  severity: "critical", "warning", "info"
"""


async def analyze_clients(client_data: dict, cost_tracker=None) -> ClientInsight:
    _llm = father_get_llm()
    prompt = CLIENT_PROMPT_TEMPLATE.format(
        client_name=client_data.get("client_name", "Nepoznat"),
        cancellations=client_data.get("cancellations", 0),
        no_shows=client_data.get("no_shows", 0),
    )
    try:
        raw = await _llm.generate(prompt)
        if cost_tracker and _llm.last_usage:
            await cost_tracker.log_call(
                agent_role="client_crew",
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
        return ClientInsight(**data)
    except Exception:
        logger.exception("Client analysis failed for %s", client_data.get("client_name"))
        return ClientInsight(
            action="nothing",
            message="Greska u analizi",
            client_name=client_data.get("client_name", ""),
        )
