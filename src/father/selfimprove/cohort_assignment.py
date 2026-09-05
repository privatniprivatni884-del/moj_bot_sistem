"""Cohort assignment logic for SI-5 v2-3."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from src.models.father import Experiment, ExperimentAssignment, ExperimentVariant

__all__ = ["get_cohort_variant", "get_cohort_assignment"]


async def get_cohort_variant(
    sm: async_sessionmaker,
    exp: "Experiment",
    cohort_name: str
) -> Any | None:
    """Get variant for a cohort based on experiment's cohort_allocation."""
    if not exp.cohort_enabled or not exp.cohort_allocation:
        return None

    alloc = exp.cohort_allocation.get(cohort_name)
    if not alloc:
        return None

    # Get variant
    variant_name = alloc.get("variant")
    if variant_name:
        async with sm() as session:
            from src.models.father import ExperimentVariant
            variant = await session.scalar(
                select(ExperimentVariant).where(
                    ExperimentVariant.experiment_id == exp.id,
                    ExperimentVariant.name == variant_name,
                )
            )
            if variant:
                return variant

    return None


async def get_cohort_assignment(
    sm: async_sessionmaker,
    exp_id: int,
    cohort_name: str
) -> Any | None:
    """Get existing cohort assignment or create new one."""
    async with sm() as session:
        result = await session.execute(
            select(ExperimentAssignment, ExperimentVariant)
            .join(ExperimentVariant, ExperimentAssignment.variant_id == ExperimentVariant.id)
            .where(
                ExperimentAssignment.experiment_id == exp_id,
                ExperimentAssignment.assignment_type == "cohort",
                ExperimentAssignment.assignment_key == cohort_name,
            )
        )
        row = result.first()
        if row:
            return row[1]
    return None
