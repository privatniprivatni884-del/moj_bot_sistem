"""Bandit state persistence layer (SI-5 v2)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import src.database
from src.config import DatabaseConfig
from src.models.father import BanditState

__all__ = ["get_bandit_state", "upsert_bandit_state", "get_all_bandit_states"]


async def get_bandit_state(
    db_cfg: DatabaseConfig,
    experiment_id: int,
    variant_id: int,
    session: "AsyncSession | None" = None,
) -> BanditState | None:
    """Get bandit state by experiment and variant ID.

    If session is not provided, use it; otherwise create a new session.
    """
    if session is not None:
        result = await session.execute(
            select(BanditState).where(
                BanditState.experiment_id == experiment_id,
                BanditState.variant_id == variant_id,
            )
        )
        return result.scalar_one_or_none()

    sm = src.database.get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(BanditState).where(
                BanditState.experiment_id == experiment_id,
                BanditState.variant_id == variant_id,
            )
        )
        return result.scalar_one_or_none()


async def upsert_bandit_state(
    db_cfg: DatabaseConfig,
    experiment_id: int,
    variant_id: int,
    alpha: float | None = None,
    beta: float | None = None,
    pulls: int | None = None,
    rewards: float | None = None,
    mu: float | None = None,
    sigma2: float | None = None,
    n_obs: int | None = None,
    ucb_sum_rewards: float | None = None,
    ucb_n_pulls: int | None = None,
    contextual_A: list[list[float]] | None = None,  # noqa: N803
    contextual_B: list[float] | None = None,  # noqa: N803
    session: "AsyncSession | None" = None,
) -> BanditState:
    """Insert or update bandit state for a variant."""
    if session is not None:
        result = await session.execute(
            select(BanditState).where(
                BanditState.experiment_id == experiment_id,
                BanditState.variant_id == variant_id,
            )
        )
        state = result.scalar_one_or_none()

        if state is None:
            state = BanditState(
                experiment_id=experiment_id,
                variant_id=variant_id,
            )
            session.add(state)

        if alpha is not None:
            state.alpha = alpha
        if beta is not None:
            state.beta = beta
        if pulls is not None:
            state.pulls = pulls
        if rewards is not None:
            state.rewards = rewards
        if mu is not None:
            state.mu = mu
        if sigma2 is not None:
            state.sigma2 = sigma2
        if n_obs is not None:
            state.n_obs = n_obs
        if ucb_sum_rewards is not None:
            state.ucb_sum_rewards = ucb_sum_rewards
        if ucb_n_pulls is not None:
            state.ucb_n_pulls = ucb_n_pulls
        if contextual_A is not None:
            state.contextual_A = contextual_A  # type: ignore[assignment]
        if contextual_B is not None:
            state.contextual_b = contextual_B  # type: ignore[assignment]

        await session.commit()
        await session.refresh(state)
        return state

    sm = src.database.get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(BanditState).where(
                BanditState.experiment_id == experiment_id,
                BanditState.variant_id == variant_id,
            )
        )
        state = result.scalar_one_or_none()

        if state is None:
            state = BanditState(
                experiment_id=experiment_id,
                variant_id=variant_id,
            )
            session.add(state)

        if alpha is not None:
            state.alpha = alpha
        if beta is not None:
            state.beta = beta
        if pulls is not None:
            state.pulls = pulls
        if rewards is not None:
            state.rewards = rewards
        if mu is not None:
            state.mu = mu
        if sigma2 is not None:
            state.sigma2 = sigma2
        if n_obs is not None:
            state.n_obs = n_obs
        if ucb_sum_rewards is not None:
            state.ucb_sum_rewards = ucb_sum_rewards
        if ucb_n_pulls is not None:
            state.ucb_n_pulls = ucb_n_pulls
        if contextual_A is not None:
            state.contextual_A = contextual_A  # type: ignore[assignment]
        if contextual_B is not None:
            state.contextual_b = contextual_B  # type: ignore[assignment]

        await session.commit()
        await session.refresh(state)
        return state


async def get_all_bandit_states(
    db_cfg: DatabaseConfig,
    experiment_id: int,
    session: "AsyncSession | None" = None,
) -> list[BanditState]:
    """Get all bandit states for an experiment."""
    if session is not None:
        result = await session.execute(
            select(BanditState).where(BanditState.experiment_id == experiment_id)
        )
        return list(result.scalars().all())

    sm = src.database.get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(BanditState).where(BanditState.experiment_id == experiment_id)
        )
        return list(result.scalars().all())
