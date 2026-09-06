"""A/B experiment integration bridge (SI-4-v2 §3.8 / SI-5), repaired for SI-5 v2-4."""
from __future__ import annotations

import hashlib
import os
from datetime import datetime, timezone

from sqlalchemy import select

from src.database import get_sessionmaker
from src.models.father import (
    CrossBotExperimentEntry,
    Experiment,
    ExperimentVariant,
)

__all__ = ["maybe_assign_experiment", "conclude_crossbot_arm"]


def _ab_enabled() -> bool:
    return os.environ.get("CROSS_BOT_AB_INTEGRATION", "false").lower() == "true"


def _get_experiment_bucket(bot_id: str, template: str, experiment_id: int) -> str:
    """Deterministic bucket assignment using hash (consistent with SI-5 Assignment)."""
    key = f"{experiment_id}:{template}:{bot_id}"
    hash_val = int(hashlib.sha256(key.encode()).hexdigest(), 16)
    return "propagated" if hash_val % 2 == 0 else "local"


async def maybe_assign_experiment(db_cfg, bot_id: str, template: str, answer_source: str) -> bool:
    """Check if an active SI-5 experiment targets this template; record a
    CrossBotExperimentEntry for the routed assignment. Returns True if assigned."""
    if not _ab_enabled():
        return False

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        exp = (await session.execute(
            select(Experiment).where(
                Experiment.status == "running",
                Experiment.template == template,
            )
        )).scalar_one_or_none()
        if not exp:
            return False

        bucket = _get_experiment_bucket(bot_id, template, exp.id)
        if (answer_source == "propagated" and bucket != "propagated") or \
           (answer_source == "local" and bucket != "local"):
            return False

        variant = (await session.execute(
            select(ExperimentVariant).where(ExperimentVariant.experiment_id == exp.id)
        )).scalars().first()
        if not variant:
            return False

        session.add(CrossBotExperimentEntry(
            experiment_id=exp.id,
            variant_id=variant.id,
            template=template,
            assignment_type=bucket,
            bucket=bucket,
            outcome_status=None,
            propagated_at=datetime.now(timezone.utc),
        ))
        await session.commit()
        return True

    return False


async def conclude_crossbot_arm(db_cfg, experiment_id: int, crossbot_kb_entry_id: int) -> None:
    """Aggregate cross-bot experiment results (no-op placeholder for Phase 3 roadmap)."""
    pass
