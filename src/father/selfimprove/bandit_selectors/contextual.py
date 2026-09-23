"""Contextual bandit selector (SI-5 v2)."""
from __future__ import annotations

import numpy as np

import src.database
from src.config import DatabaseConfig
from src.father.observability import metrics
from src.father.selfimprove.bandit_allocator import build_context_vector, contextual_sample
from src.father.selfimprove.bandit_state import get_bandit_state
from src.models.father import BanditAllocationLog, ExperimentVariant


async def contextual_select(
    exp_id: int,
    variants: list[ExperimentVariant],
    bot_id: str,
    user_id: str,
    session_id: str,
    template: str,
    intent: str,
    db_cfg: DatabaseConfig | None = None,
) -> ExperimentVariant | None:
    """Select variant using Contextual Thompson Sampling."""
    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    context_vec = await build_context_vector(template, intent, bot_id, user_id, session_id, cfg)

    best_variant = None
    best_sample = float("-inf")

    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is None:
                sample = float(np.random.normal(0.0, 1.0))
            else:
                sample = await contextual_sample(state, context_vec)

            context_list = (
                context_vec.tolist() if isinstance(context_vec, np.ndarray) else context_vec
            )

            log = BanditAllocationLog(
                experiment_id=exp_id,
                variant_id=v.id,
                allocation_probability=sample,
                method="contextual",
                context=context_list,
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

