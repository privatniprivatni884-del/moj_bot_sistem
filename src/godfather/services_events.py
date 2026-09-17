from __future__ import annotations

import logging

from src.godfather.services_visualization import get_bandit_visualization

logger = logging.getLogger(__name__)


# SSE Experiment Events
async def get_experiment_events(bot_id: str, last_state: dict, db_cfg) -> list[dict]:
    """Poll for experiment changes and return new SSE events for real-time updates."""
    events = []

    # Bandit allocations - poll and compare
    try:
        bandit_data = await get_bandit_visualization("", 0, db_cfg)
        if bandit_data.get("variants"):
            for variant in bandit_data.get("variants", []):
                allocations = variant.get("allocations", [])
                if allocations:
                    latest = allocations[-1]
                    key = f"bandit_{variant.get('variant_id')}"
                    if last_state.get("bandit", {}).get(key) != latest.get("probability"):
                        events.append({
                            "type": "bandit_update",
                            "experiment_id": variant.get("experiment_id"),
                            "variant_id": variant.get("variant_id"),
                            "probability": latest.get("probability"),
                            "alpha": latest.get("alpha"),
                            "beta": latest.get("beta"),
                        })
                        last_state.setdefault("bandit", {})[key] = latest.get("probability")
    except Exception as e:
        logger.warning("Bandit events poll error: %s", e)

    # Sequential test - check for new looks
    try:
        # Note: We'd need to know which experiments to check. For now, return empty.
        # Could be extended to poll specific experiments.
        pass
    except Exception as e:
        logger.warning("Sequential events poll error: %s", e)

    # Guardrails - check for new events
    try:
        # Guardrail events are not persisted, so return empty
        pass
    except Exception as e:
        logger.warning("Guardrail events poll error: %s", e)

    return events
