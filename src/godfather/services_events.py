from __future__ import annotations

import logging

from src.database import get_sessionmaker
from src.father.selfimprove.cross_template_analysis import aggregate_results_cross_template
from src.father.selfimprove.experiment import list_experiments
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

    # Cross-Template Bridge Events
    try:
        if last_state.get("cross_template_enabled", False):
            # Get all experiments with cross_template_enabled for this bot
            experiments = await list_experiments(db_cfg=db_cfg, status=None)
            cross_template_exps = [
                exp for exp in experiments
                if getattr(exp, "cross_template_enabled", False) and getattr(exp, "source_template", None) == bot_id
            ]
            
            for exp in cross_template_exps:
                exp_id = exp.id
                bridge_data = await aggregate_results_cross_template(exp_id, window_days=7, db_cfg=db_cfg)
                cross_template = bridge_data.get("cross_template", {})
                canary_metrics = cross_template.get("canary_metrics", {})
                
                for target_template, metrics in canary_metrics.items():
                    # Find bridge ID for this source/target template
                    bridge_key = f"bridge_{exp.source_template}_{target_template}"
                    current_status = metrics.get("status", "unknown")
                    last_status = last_state.get("bridges", {}).get(bridge_key)
                    
                    if last_status != current_status:
                        events.append({
                            "type": "bridge_status_change",
                            "experiment_id": exp.id,
                            "source_template": exp.source_template,
                            "target_template": target_template,
                            "old_status": last_status,
                            "new_status": current_status,
                            "canary_percentage": metrics.get("canary_percentage"),
                            "entries_count": metrics.get("entries_count"),
                            "answered": metrics.get("answered"),
                            "unanswered": metrics.get("unanswered"),
                        })
                        last_state.setdefault("bridges", {})[bridge_key] = current_status
    except Exception as e:
        logger.warning("Cross-template bridge events poll error: %s", e)

    return events