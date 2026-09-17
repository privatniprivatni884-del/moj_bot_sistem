from __future__ import annotations

import csv
import io

from src.father.selfimprove.experiment import list_experiments
from src.father.selfimprove.metrics import (
    get_bandit_allocation_history,
    get_guardrail_events,
    get_sequential_test_history,
)


# CSV Export Helpers
async def export_experiments_csv(bot_id: str, db_cfg) -> str:
    """Export all experiments for a bot as CSV string."""
    experiments = await list_experiments(db_cfg, status=None)
    # Filter by bot_id if template matches bot's template (simplified: return all for now)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["id", "name", "template", "status", "variant_type", "created_at", "concluded_at"])

    for exp in experiments:
        writer.writerow([
            exp.id,
            exp.name,
            exp.template or "",
            exp.status,
            exp.variant_type,
            exp.created_at.isoformat() if exp.created_at else "",
            exp.concluded_at.isoformat() if exp.concluded_at else "",
        ])

    return output.getvalue()


async def export_bandit_csv(exp_id: int, db_cfg) -> str:
    """Export bandit allocation history as CSV string."""
    history = await get_bandit_allocation_history(exp_id, db_cfg)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["experiment_id", "variant_id", "variant_name", "date", "probability", "alpha", "beta", "method"])

    for variant in history.get("variants", []):
        variant_id = variant["variant_id"]
        variant_name = variant["name"]
        for alloc in variant.get("allocations", []):
            writer.writerow([
                exp_id,
                variant_id,
                variant_name,
                alloc.get("date", ""),
                alloc.get("probability", ""),
                alloc.get("alpha", ""),
                alloc.get("beta", ""),
                alloc.get("method", ""),
            ])

    return output.getvalue()


async def export_sequential_csv(exp_id: int, db_cfg) -> str:
    """Export sequential test history as CSV string."""
    history = await get_sequential_test_history(exp_id, db_cfg)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["experiment_id", "look", "date", "variant_id", "variant_name", "p_value", "upper_bound", "lower_bound", "stopped", "method", "alpha_spent", "window_days"])

    for look in history.get("looks", []):
        writer.writerow([
            exp_id,
            look.get("look", ""),
            look.get("date", ""),
            look.get("variant_id", ""),
            look.get("variant_name", ""),
            look.get("p_value", ""),
            look.get("upper_bound", ""),
            look.get("lower_bound", ""),
            look.get("stopped", ""),
            look.get("method", ""),
            look.get("alpha_spent", ""),
            look.get("window_days", ""),
        ])

    return output.getvalue()


async def export_guardrails_csv(exp_id: int, db_cfg) -> str:
    """Export guardrail events as CSV string."""
    events_data = await get_guardrail_events(exp_id, db_cfg)

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["experiment_id", "timestamp", "guardrail", "triggered", "value", "threshold", "note"])

    note = events_data.get("note", "")
    for event in events_data.get("events", []):
        writer.writerow([
            exp_id,
            event.get("timestamp", ""),
            event.get("guardrail", ""),
            event.get("triggered", ""),
            event.get("value", ""),
            event.get("threshold", ""),
            note,
        ])

    if not events_data.get("events"):
        writer.writerow([exp_id, "", "", "", "", "", note])

    return output.getvalue()
