from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models import Experiment, ExperimentVariant


async def create_experiment(
    name: str,
    description: str,
    variant_type: str,
    variants: list[dict[str, Any]],
    config: dict[str, Any],
) -> Experiment:
    """Create a new experiment with variants."""
    if not any(v.get("is_control", False) for v in variants):
        raise ValueError("At least one variant must have is_control=True")
    control_count = sum(1 for v in variants if v.get("is_control", False))
    if control_count != 1:
        raise ValueError("Exactly one variant must have is_control=True")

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
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is None:
            raise ValueError(f"Experiment {exp_id} not found")
        exp.status = "running"
        await session.commit()


async def pause_experiment(exp_id: int) -> None:
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is None:
            raise ValueError(f"Experiment {exp_id} not found")
        exp.status = "paused"
        await session.commit()


async def conclude_experiment(exp_id: int, winner_variant_id: int) -> None:
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        exp = await session.get(Experiment, exp_id)
        if exp is None:
            raise ValueError(f"Experiment {exp_id} not found")
        # Validate winner variant belongs to this experiment
        variant = await session.get(ExperimentVariant, winner_variant_id)
        if variant is None or variant.experiment_id != exp.id:
            raise ValueError(f"Winner variant {winner_variant_id} not found in experiment {exp.id}")
        exp.status = "concluded"
        exp.winner_variant_id = winner_variant_id
        exp.concluded_at = datetime.now(timezone.utc)
        await session.commit()


async def get_experiment(exp_id: int) -> Experiment | None:
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        return await session.get(Experiment, exp_id)


async def list_experiments(status: str | None) -> list[Experiment]:
    cfg = DatabaseConfig()
    sm = get_sessionmaker(cfg)
    async with sm() as session:
        stmt = select(Experiment)
        if status:
            stmt = stmt.where(Experiment.status == status)
        result = await session.execute(stmt)
        return list(result.scalars().all())
