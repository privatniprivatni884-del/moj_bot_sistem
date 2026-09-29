"""Auto-rollback functionality for optimizer."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import sqlalchemy as sa
from sqlalchemy import func, select, union_all

import src.database as database
from src.father.observability import metrics
from src.father.selfimprove.bandit_state import get_all_bandit_states
from src.father.selfimprove.optimizer.exceptions import VariantNotFoundError
from src.models.father import (
    Experiment,
    ExperimentEvent,
    ExperimentVariant,
    OptimizerChangeProposal,
)

__all__ = [
    "auto_rollback_check",
    "auto_rollback",
    "get_rollback_history",
]


async def auto_rollback_check(db_cfg: Any) -> dict:
    """Check all active experiments for rollback conditions.

    Returns a dict with rollback candidates and their reasons.
    """
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        active_experiments = (
            await session.execute(
                select(Experiment).where(Experiment.status == "running")
            )
        ).scalars().all()

    rollback_candidates = []
    for exp in active_experiments:
        bandit_states = await get_all_bandit_states(db_cfg, exp.id)
        for state in bandit_states:
            if state.get("should_rollback"):
                variant_id = state.get("variant_id")
                reason = state.get("rollback_reason", "bandit_triggered")
                rollback_candidates.append(
                    {"experiment_id": exp.id, "variant_id": variant_id, "reason": reason}
                )

    return {"candidates": rollback_candidates, "count": len(rollback_candidates)}


async def auto_rollback(db_cfg: Any, variant_id: int, reason: str) -> dict:
    """Execute automatic rollback for a variant."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        variant = await session.get(ExperimentVariant, variant_id)
        if variant is None:
            raise VariantNotFoundError(f"Variant {variant_id} not found")

        # Mark variant as rolled back
        variant.status = "rolled_back"
        variant.rolled_back_at = datetime.now(timezone.utc)
        variant.rollback_reason = reason

        # Deactivate the variant
        variant.is_active = False

        # Record rollback event in experiment
        exp = await session.get(Experiment, variant.experiment_id)
        if exp:
            exp.last_rollback_at = datetime.now(timezone.utc)
            exp.rollback_count = (exp.rollback_count or 0) + 1

        await session.commit()

    # Emit rollback metric
    try:
        metrics.optimizer_rollbacks_total.labels(reason=reason).inc()
    except Exception:
        pass

    return {"status": "rolled_back", "variant_id": variant_id, "reason": reason}


async def get_rollback_history(
    db_cfg,
    page: int = 1,
    limit: int = 20,
    experiment_id: int | None = None,
    from_date: datetime | None = None,
) -> dict:
    """Get paginated rollback history from two sources.

    1. Manual rollbacks: OptimizerChangeProposal with status='rejected'
    2. Auto rollbacks: ExperimentEvent with event_type in
       ('auto_rollback', 'force_approve_rollback') — AMANDMAN A2.
    """
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        manual_query = select(
            OptimizerChangeProposal.id.label("id"),
            sa.literal("manual").label("type"),
            OptimizerChangeProposal.id.label("proposal_id"),
            sa.cast(None, sa.Integer).label("variant_id"),
            sa.cast(OptimizerChangeProposal.target, sa.String).label("target"),
            OptimizerChangeProposal.reasoning.label("reason"),
            OptimizerChangeProposal.reviewed_at.label("rolled_back_at"),
            OptimizerChangeProposal.reviewed_by.label("rolled_back_by"),
        ).where(OptimizerChangeProposal.status == "rejected")

        auto_query = select(
            ExperimentEvent.id.label("id"),
            sa.literal("auto").label("type"),
            sa.cast(None, sa.Integer).label("proposal_id"),
            ExperimentEvent.variant_id.label("variant_id"),
            sa.cast(None, sa.String).label("target"),
            ExperimentEvent.payload["reason"].astext.label("reason"),
            ExperimentEvent.created_at.label("rolled_back_at"),
            sa.literal("auto_rollback_cron").label("rolled_back_by"),
        ).where(
            ExperimentEvent.event_type.in_(("auto_rollback", "force_approve_rollback"))
        )

        if experiment_id is not None:
            manual_query = manual_query.where(
                OptimizerChangeProposal.target.like(f"experiment:{experiment_id}:%")
            )
            auto_query = auto_query.where(ExperimentEvent.experiment_id == experiment_id)

        if from_date is not None:
            manual_query = manual_query.where(OptimizerChangeProposal.reviewed_at >= from_date)
            auto_query = auto_query.where(ExperimentEvent.created_at >= from_date)

        combined = union_all(manual_query, auto_query).order_by(sa.desc("rolled_back_at"))

        total_result = await session.execute(
            select(func.count()).select_from(combined.subquery())
        )
        total = total_result.scalar() or 0

        offset = (page - 1) * limit
        result = await session.execute(combined.offset(offset).limit(limit))
        rows = result.all()

    items = []
    for row in rows:
        item = {
            "id": row.id,
            "type": row.type,
            "proposal_id": row.proposal_id,
            "variant_id": row.variant_id,
            "target": row.target,
            "reason": row.reason,
            "rolled_back_at": row.rolled_back_at.isoformat() if row.rolled_back_at else None,
            "rolled_back_by": row.rolled_back_by,
        }
        if row.type == "manual" and row.target:
            try:
                parts = row.target.split(":")
                if len(parts) >= 2 and parts[0] == "experiment":
                    item["experiment_id"] = int(parts[1])
            except (ValueError, IndexError):
                pass
        items.append(item)

    return {"items": items, "page": page, "limit": limit, "total": total}
