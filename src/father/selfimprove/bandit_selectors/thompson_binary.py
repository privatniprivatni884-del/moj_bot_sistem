"""Thompson Sampling Binary selector (SI-5 v2)."""
from __future__ import annotations

import random

import src.database
from src.config import DatabaseConfig
from src.father.observability import metrics
from src.father.selfimprove.bandit_allocator import thompson_sample_binary
from src.father.selfimprove.bandit_state import get_bandit_state
from src.models.father import BanditAllocationLog, ExperimentVariant


async def thompson_binary_select(
    exp_id: int,
    variants: list[ExperimentVariant],
    bandit_config: dict,
    db_cfg: DatabaseConfig | None = None,
) -> ExperimentVariant | None:
    """Select variant using Thompson Sampling for binary rewards."""
    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    best_variant = None
    best_sample = -1.0

    prior_alpha = bandit_config.get("alpha", 1.0)
    prior_beta = bandit_config.get("beta", 1.0)

    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is None:
                sample = random.betavariate(prior_alpha, prior_beta)
            else:
                sample = await thompson_sample_binary(state)

            log = BanditAllocationLog(
                experiment_id=exp_id,
                variant_id=v.id,
                allocation_probability=sample,
                method="thompson_binary",
                context=None,
            )
            if metrics.metric_enabled():
                try:
                    metrics.bandit_allocation_ratio.labels(
                        experiment_id=str(exp_id),
                        variant_id=str(v.id),
                    ).set(float(log.allocation_probability))
                except Exception:  # noqa: BLE001
                    pass
            session.add(log)

            if sample > best_sample:
                best_sample = sample
                best_variant = v

        await session.commit()

    return best_variant

