"""UCB selectors (SI-5 v2)."""
from __future__ import annotations

import src.database
from src.config import DatabaseConfig
from src.father.observability import metrics
from src.father.selfimprove.bandit_allocator import ucb1_score, ucb_tuned_score
from src.father.selfimprove.bandit_state import get_bandit_state
from src.models.father import BanditAllocationLog, ExperimentVariant


async def ucb1_select(
    exp_id: int,
    variants: list[ExperimentVariant],
    db_cfg: DatabaseConfig | None = None,
) -> ExperimentVariant | None:
    """Select variant using UCB1 algorithm."""
    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    total_pulls = 0
    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is not None:
                total_pulls += state.ucb_n_pulls

    best_variant = None
    best_score = float("-inf")

    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is None or state.ucb_n_pulls == 0:
                score = float("inf")
            else:
                score = await ucb1_score(state, total_pulls)

            log = BanditAllocationLog(
                experiment_id=exp_id,
                variant_id=v.id,
                allocation_probability=score if score != float("inf") else 0.0,
                method="ucb1",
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

            if score > best_score:
                best_score = score
                best_variant = v

        await session.commit()

    return best_variant


async def ucb_tuned_select(
    exp_id: int,
    variants: list[ExperimentVariant],
    db_cfg: DatabaseConfig | None = None,
) -> ExperimentVariant | None:
    """Select variant using UCB-Tuned algorithm."""
    cfg = db_cfg if db_cfg is not None else DatabaseConfig()
    sm = src.database.get_sessionmaker(cfg)

    total_pulls = 0
    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is not None:
                total_pulls += state.ucb_n_pulls

    best_variant = None
    best_score = float("-inf")

    async with sm() as session:
        for v in variants:
            state = await get_bandit_state(cfg, exp_id, v.id)
            if state is None or state.ucb_n_pulls == 0:
                score = float("inf")
            else:
                score = await ucb_tuned_score(state, total_pulls)

            log = BanditAllocationLog(
                experiment_id=exp_id,
                variant_id=v.id,
                allocation_probability=score if score != float("inf") else 0.0,
                method="ucb_tuned",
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

            if score > best_score:
                best_score = score
                best_variant = v

        await session.commit()

    return best_variant

