"""Auto-rollback functionality for optimizer."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

import src.database as database
from src.father.observability import metrics
from src.father.selfimprove.bandit_state import get_all_bandit_states
from src.father.selfimprove.optimizer.exceptions import VariantNotFoundError
from src.models.father import Experiment, ExperimentVariant, OptimizerChangeProposal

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


async def get_rollback_history(db_cfg, limit: int = 50) -> list[dict]:
    """Get rollback history from proposals and experiments."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        # From proposals
        rolled_back_proposals = (
            await session.execute(
                select(OptimizerChangeProposal)
                .where(OptimizerChangeProposal.status == "rolled_back")
                .order_by(OptimizerChangeProposal.reviewed_at.desc())
                .limit(limit)
            )
        ).scalars().all()

        # From experiments
        rolled_back_variants = (
            await session.execute(
                select(ExperimentVariant)
                .where(ExperimentVariant.status == "rolled_back")
                .order_by(ExperimentVariant.rolled_back_at.desc())
                .limit(limit)
            )
        ).scalars().all()

    history = []
    for p in rolled_back_proposals:
        history.append(
            {
                "type": "proposal",
                "id": p.id,
                "rolled_back_at": p.reviewed_at.isoformat() if p.reviewed_at else None,
                "reason": getattr(p, "rejection_reason", "manual"),
            }
        )
    for v in rolled_back_variants:
        history.append(
            {
                "type": "variant",
                "id": v.id,
                "experiment_id": v.experiment_id,
                "rolled_back_at": v.rolled_back_at.isoformat() if v.rolled_back_at else None,
                "reason": getattr(v, "rollback_reason", "auto"),
            }
        )

    # Sort by date descending
    history.sort(key=lambda x: x["rolled_back_at"] or "", reverse=True)
    return history[:limit]
