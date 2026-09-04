"""Cohort registry: global user cohort management + precedence resolution."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from sqlalchemy import select, func

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.cohort_criteria import _build_user_profile, _matches_criteria, evaluate_reeval_trigger
from src.models.father import CohortDefinition, UserCohort, UserCohortHistory, FATHER_SCHEMA

logger = logging.getLogger(__name__)

__all__ = [
    "get_user_cohort",
    "assign_user_cohort",
    "resolve_cohort_precedence",
    "re_evaluate_user_cohort",
]


async def get_user_cohort(user_id: int, db_cfg: DatabaseConfig) -> str | None:
    """Get user's current active cohort."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        cohort = await session.scalar(
            select(UserCohort.cohort_name).where(
                UserCohort.user_id == user_id,
                UserCohort.is_active.is_(True)
            )
        )
    return cohort


async def assign_user_cohort(
    user_id: int, 
    cohort_name: str, 
    reason: str, 
    metadata: dict, 
    db_cfg: DatabaseConfig
) -> UserCohort:
    """Assign user to cohort, write history, return UserCohort."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Get current cohort for history
        old_cohort = await session.scalar(
            select(UserCohort.cohort_name).where(
                UserCohort.user_id == user_id,
                UserCohort.is_active.is_(True)
            )
        )
        
        # Upsert UserCohort
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        
        engine = session.bind
        dialect_name = "sqlite"
        if hasattr(engine, 'sync_engine'):
            dialect_name = engine.sync_engine.dialect.name
        elif hasattr(engine, 'dialect'):
            dialect_name = engine.dialect.name
        
        # Use Python attribute name 'cohort_metadata' for INSERT values
        # Use DB column name 'metadata' for ON CONFLICT DO UPDATE set_ clause
        if dialect_name == "sqlite":
            from sqlalchemy.dialects.sqlite import insert as sqlite_insert
            stmt = sqlite_insert(UserCohort).values(
                user_id=user_id,
                cohort_name=cohort_name,
                assigned_at=func.now(),
                cohort_metadata=metadata,
                is_active=True,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["user_id"],
                set_={"cohort_name": cohort_name, "metadata": metadata, "is_active": True, "assigned_at": func.now()},
            )
        else:
            from sqlalchemy.dialects.postgresql import insert as pg_insert
            stmt = pg_insert(UserCohort).values(
                user_id=user_id,
                cohort_name=cohort_name,
                assigned_at=func.now(),
                cohort_metadata=metadata,
                is_active=True,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["user_id"],
                set_={"cohort_name": cohort_name, "cohort_metadata": metadata, "is_active": True, "assigned_at": func.now()},
            )
        await session.execute(stmt)
        
        # Write history
        history = UserCohortHistory(
            user_id=user_id,
            old_cohort=old_cohort,
            new_cohort=cohort_name,
            reason=reason,
            changed_by="system",
            cohort_history_metadata=metadata,
        )
        session.add(history)
        
        await session.commit()
        
        return await session.scalar(
            select(UserCohort).where(UserCohort.user_id == user_id)
        )


async def resolve_cohort_precedence(user_id: int, db_cfg: DatabaseConfig) -> str | None:
    """Resolve user's cohort using CohortDefinition priority."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Get active cohort definitions ordered by priority DESC
        definitions = await session.execute(
            select(CohortDefinition).where(
                CohortDefinition.is_active.is_(True)
            ).order_by(CohortDefinition.priority.desc())
        )
        defs = list(definitions.scalars().all())
        
        if not defs:
            return None
        
        # Get user profile
        profile = await _build_user_profile(user_id, session)
        
        # Check each definition by priority
        for defn in defs:
            if _matches_criteria(profile, defn.criteria):
                return defn.name
        
        # Fallback to default
        default = await session.scalar(
            select(CohortDefinition).where(CohortDefinition.is_default.is_(True))
        )
        return default.name if default else None


async def re_evaluate_user_cohort(user_id: int, db_cfg: DatabaseConfig) -> str | None:
    """Re-evaluate user's cohort based on current criteria."""
    new_cohort = await resolve_cohort_precedence(user_id, db_cfg)
    if new_cohort:
        await assign_user_cohort(user_id, new_cohort, "re_eval", {}, db_cfg)
    return new_cohort
