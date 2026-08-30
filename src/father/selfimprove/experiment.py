from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.database import get_sessionmaker
from src.models import Experiment, ExperimentVariant


async def _get_session() -> AsyncSession:
    from src.config import DatabaseConfig

    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        return session


async def create_experiment(
    name: str,
    description: str,
    variant_type: str,
    variants: list[dict[str, Any]],
    config: dict[str, Any],
) -> Experiment:
    from src.config import DatabaseConfig

    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = Experiment(
            name=name,
            description=description,
            variant_type=variant_type,
            traffic_allocation=config.get("traffic_allocation", {}),
            holdout_percentage=config.get("holdout_percentage", 0.05),
            ramp_config=config.get("ramp_config"),
            guardrail_config=config.get("guardrail_config"),
            sequential_config=config.get("sequential_config"),
            status="draft",
        )
        session.add(exp)
        await session.flush()

        for v in variants:
            variant = ExperimentVariant(
                experiment_id=exp.id,
                name=v["name"],
                config=v.get("config", {}),
                weight=v.get("weight", 1.0),
                is_control=v.get("is_control", False),
            )
            session.add(variant)

        await session.commit()
        await session.refresh(exp)
        return exp


async def start_experiment(exp_id: int) -> None:
    from src.config import DatabaseConfig

    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp:
            exp.status = "running"
            await session.commit()


async def pause_experiment(exp_id: int) -> None:
    from src.config import DatabaseConfig

    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp:
            exp.status = "paused"
            await session.commit()


async def conclude_experiment(exp_id: int, winner_variant_id: int) -> None:
    from src.config import DatabaseConfig

    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp:
            exp.status = "concluded"
            exp.winner_variant_id = winner_variant_id
            exp.concluded_at = datetime.utcnow()
            await session.commit()


async def get_experiment(exp_id: int) -> Experiment | None:
    from src.config import DatabaseConfig

    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        return await session.get(Experiment, exp_id)


async def list_experiments(status: str | None) -> list[Experiment]:
    from src.config import DatabaseConfig

    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        stmt = select(Experiment)
        if status:
            stmt = stmt.where(Experiment.status == status)
        result = await session.execute(stmt)
        return list(result.scalars().all())
