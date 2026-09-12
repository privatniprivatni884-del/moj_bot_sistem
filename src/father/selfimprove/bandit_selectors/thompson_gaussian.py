"""Thompson Sampling Gaussian selector (SI-5 v2)."""
from __future__ import annotations

import numpy as np

import src.database
from src.config import DatabaseConfig
from src.father.selfimprove.bandit_allocator import thompson_sample_gaussian
from src.father.selfimprove.bandit_state import get_bandit_state
from src.models.father import BanditAllocationLog, ExperimentVariant


async def thompson_gaussian_select(
    exp_id: int,
    variants: list[ExperimentVariant],
    db_cfg: DatabaseConfig | None = None,
) -> ExperimentVariant | None:
    """Select variant using Thompson Sampling for continuous (Gaussian) rewards."""
    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    best_variant = None
    best_sample = float("-inf")

    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is None:
                sample = float(np.random.normal(0.0, 1.0))
            else:
                sample = await thompson_sample_gaussian(state)

            log = BanditAllocationLog(
                experiment_id=exp_id,
                variant_id=v.id,
                allocation_probability=sample,
                method="thompson_gaussian",
                context=None,
            )
            session.add(log)

            if sample > best_sample:
                best_sample = sample
                best_variant = v

        await session.commit()

    return best_variant

