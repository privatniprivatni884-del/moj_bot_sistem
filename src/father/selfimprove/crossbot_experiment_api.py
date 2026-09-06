"""Cross-bot experiment API service layer (SI-5 v2-4 §6.2)."""
from __future__ import annotations

from sqlalchemy import select

from src.models.father import CrossBotExperiment, CrossBotExperimentEntry


async def list_cross_bot_experiments(session) -> list[dict]:
    """List cross-bot experiments (spec §6.2)."""
    rows = (await session.execute(
        select(CrossBotExperiment).order_by(CrossBotExperiment.id.desc()).limit(100)
    )).scalars().all()
    result = []
    for exp in rows:
        result.append({
            "id": exp.id,
            "name": exp.name,
            "template": exp.template,
            "description": exp.description,
            "status": exp.status,
            "source_experiment_id": exp.source_experiment_id,
            "bridge_id": exp.bridge_id,
            "started_at": exp.started_at.isoformat() if exp.started_at else None,
            "ended_at": exp.ended_at.isoformat() if exp.ended_at else None,
            "variant_config": exp.variant_config,
            "traffic_allocation": exp.traffic_allocation,
        })
    return result


async def create_cross_bot_experiment(
    session, name: str, template: str, source_experiment_id: int, bridge_id: int,
    description: str | None = None,
) -> CrossBotExperiment:
    """Create cross-bot experiment linking SI-5 experiment + bridge (spec §6.2)."""
    exp = CrossBotExperiment(
        name=name,
        template=template,
        description=description,
        status="draft",
        source_experiment_id=source_experiment_id,
        bridge_id=bridge_id,
        variant_config={},
        traffic_allocation={},
    )
    session.add(exp)
    return exp


async def get_cross_bot_entries(session, exp_id: int) -> list[CrossBotExperimentEntry]:
    """List f_cross_bot_experiment_entry entries for a cross-bot experiment (spec §6.2)."""
    return list((await session.execute(
        select(CrossBotExperimentEntry).where(CrossBotExperimentEntry.experiment_id == exp_id)
    )).scalars().all())


async def get_cross_bot_propagation(session, exp_id: int) -> dict:
    """View variant propagation status (spec §6.2)."""
    entries = await get_cross_bot_entries(session, exp_id)
    total = len(entries)
    answered = sum(1 for e in entries if e.outcome_status == "answered")
    propagated = sum(1 for e in entries if e.assignment_type == "propagated")
    return {
        "experiment_id": exp_id,
        "total_entries": total,
        "answered": answered,
        "unanswered": total - answered,
        "propagated_entries": propagated,
        "canary_entries": sum(1 for e in entries if e.assignment_type == "canary"),
        "templates": sorted({e.template for e in entries if e.template}),
    }
