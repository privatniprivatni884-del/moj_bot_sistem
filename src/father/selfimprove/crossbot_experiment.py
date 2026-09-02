"""A/B experiment integration bridge (SI-4-v2 §3.8 / SI-5)."""
from __future__ import annotations

import os
import hashlib
from sqlalchemy import select
from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import Experiment, ExperimentVariant, ExperimentAssignment, CrossBotExperiment

__all__ = ["maybe_assign_experiment", "conclude_crossbot_arm"]


def _ab_enabled() -> bool:
    return os.environ.get("CROSS_BOT_AB_INTEGRATION", "false").lower() == "true"


def _get_experiment_bucket(bot_id: str, template: str, experiment_id: int) -> str:
    """Deterministic bucket assignment using hash (consistent with SI-5 Assignment)."""
    key = f"{experiment_id}:{template}:{bot_id}"
    hash_val = int(hashlib.sha256(key.encode()).hexdigest(), 16)
    return "propagated" if hash_val % 2 == 0 else "local"


async def maybe_assign_experiment(db_cfg, bot_id: str, template: str, answer_source: str) -> bool:
    """Check if an active SI-5 experiment targets this template; if so, route answer_source
    ('propagated' vs 'local') and record CrossBotExperiment assignment. Returns True if assigned."""
    if not _ab_enabled():
        return False

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Find active experiment targeting this template
        exp = (await session.execute(
            select(Experiment).where(
                Experiment.status == "running",
                Experiment.template == template,
            )
        )).scalar_one_or_none()

        if not exp:
            return False

        # Check if already assigned
        existing = (await session.execute(
            select(CrossBotExperiment).where(
                CrossBotExperiment.experiment_id == exp.id,
                CrossBotExperiment.crossbot_kb_entry_id.is_(None),  # simplified: per-template for now
            )
        )).scalar_one_or_none()

        # Get variant assignment (deterministic)
        bucket = _get_experiment_bucket(bot_id, template, exp.id)

        # Only assign if answer_source matches the bucket (simplified: propagated=even, local=odd)
        if (answer_source == "propagated" and bucket != "propagated") or \
           (answer_source == "local" and bucket != "local"):
            return False

        # Record assignment
        variant = (await session.execute(
            select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp.id)
        )).scalars().first()

        session.add(CrossBotExperiment(
            experiment_id=exp.id,
            variant_id=variant.id if variant else None,
            template=template,
            bucket=bucket,
        ))
        await session.commit()
        return True

    return False


async def conclude_crossbot_arm(db_cfg, experiment_id: int, crossbot_kb_entry_id: int) -> None:
    """Aggregate cross-bot experiment results (no-op placeholder for Phase 3 roadmap)."""
    pass
