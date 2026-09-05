"""Cohort scheduler: re-evaluation + health monitoring cron jobs."""

from __future__ import annotations

import logging
import os

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.cohort_criteria import evaluate_reeval_trigger
from src.models.father import (
    CohortDefinition,
    CohortHealth,
    UserCohort,
    UserCohortHistory,
)

logger = logging.getLogger(__name__)

__all__ = ["cron_cohort_reeval", "cron_cohort_health"]


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


async def _get_all_user_ids(db_cfg: DatabaseConfig) -> list[int]:
    """Get all user IDs with active cohorts."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(UserCohort.user_id).where(UserCohort.is_active.is_(True))
        )
        return [row[0] for row in result.all()]


async def _get_active_cohort_definitions(db_cfg: DatabaseConfig) -> list:
    """Get all active cohort definitions with reeval_cron."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(CohortDefinition).where(
                CohortDefinition.is_active.is_(True),
                CohortDefinition.reeval_cron.isnot(None),
            )
        )
        return list(result.scalars().all())


async def cron_cohort_reeval(app) -> None:
    """Re-evaluate user cohorts based on CohortDefinition.re_eval_cron."""
    if not _env_bool("COHORT_ENABLED", False):
        return

    db_cfg = app.get("db_cfg")
    if not db_cfg:
        return

    logger.info("Starting cohort re-evaluation cron")

    try:
        definitions = await _get_active_cohort_definitions(db_cfg)
        if not definitions:
            return

        user_ids = await _get_all_user_ids(db_cfg)
        reeval_count = 0

        for user_id in user_ids:
            # Check if any definition's trigger matches
            for defn in definitions:
                trigger = defn.reeval_trigger or {}
                if not trigger:
                    continue

                sm = get_sessionmaker(db_cfg)
                async with sm() as session:
                    if await evaluate_reeval_trigger(user_id, trigger, session):
                        # Re-evaluate
                        from src.father.selfimprove.cohort_registry import re_evaluate_user_cohort
                        await re_evaluate_user_cohort(user_id, db_cfg)
                        reeval_count += 1
                        break  # Only one re-eval per user per cron

        logger.info(f"Cohort re-evaluation complete: {reeval_count} users re-evaluated")

    except Exception as e:
        logger.exception("Cohort re-evaluation cron failed: %s", e)


async def cron_cohort_health(app) -> None:
    """Daily cohort health metrics (size, drift, stability)."""
    if not _env_bool("COHORT_ENABLED", False):
        return

    db_cfg = app.get("db_cfg")
    if not db_cfg:
        return

    logger.info("Starting cohort health metrics cron")

    try:
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            # Get all active cohorts
            cohorts = await session.execute(
                select(UserCohort.cohort_name, func.count(UserCohort.user_id))
                .where(UserCohort.is_active.is_(True))
                .group_by(UserCohort.cohort_name)
            )
            cohort_counts = {row[0]: row[1] for row in cohorts.all()}

            # Get history for drift calculation
            from datetime import datetime, timedelta, timezone

            for cohort_name, total_users in cohort_counts.items():
                # Calculate drift (users who changed cohort in last 24h)
                cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
                drift_count = await session.scalar(
                    select(func.count(UserCohortHistory.id)).where(
                        UserCohortHistory.changed_at >= cutoff,
                        UserCohortHistory.new_cohort == cohort_name,
                    )
                ) or 0

                new_24h = await session.scalar(
                    select(func.count(UserCohortHistory.id)).where(
                        UserCohortHistory.changed_at >= cutoff,
                        UserCohortHistory.new_cohort == cohort_name,
                        UserCohortHistory.old_cohort.is_(None),
                    )
                ) or 0

                churned_24h = await session.scalar(
                    select(func.count(UserCohortHistory.id)).where(
                        UserCohortHistory.changed_at >= cutoff,
                        UserCohortHistory.old_cohort == cohort_name,
                        UserCohortHistory.new_cohort != cohort_name,
                    )
                ) or 0

                # Stability: % of users who stayed in same cohort over 7 days
                week_ago = datetime.now(timezone.utc) - timedelta(days=7)
                stable_count = await session.scalar(
                    select(func.count(UserCohort.id)).where(
                        UserCohort.cohort_name == cohort_name,
                        UserCohort.assigned_at <= week_ago,
                        UserCohort.is_active.is_(True),
                    )
                ) or 0

                stability_pct = (stable_count / total_users * 100) if total_users > 0 else 0
                drift_rate = (drift_count / total_users) if total_users > 0 else 0

                # Check alerts
                drift_threshold = float(os.environ.get("COHORT_DRIFT_THRESHOLD", "0.15"))
                min_size = int(os.environ.get("COHORT_MIN_SIZE_ALERT", "10"))

                drift_alert = drift_rate > drift_threshold
                size_alert = total_users < min_size

                # Write health snapshot
                health = CohortHealth(
                    cohort_name=cohort_name,
                    measured_at=datetime.now(timezone.utc),
                    total_users=total_users,
                    active_users=total_users,
                    new_users_24h=new_24h,
                    churned_users_24h=churned_24h,
                    assignment_stability_pct=stability_pct,
                    drift_rate_24h=drift_rate,
                    reeval_triggered_24h=0,  # would need separate tracking
                    drift_alert=drift_alert,
                    size_alert=size_alert,
                )
                session.add(health)

            await session.commit()
            logger.info("Cohort health metrics updated")

    except Exception as e:
        logger.exception("Cohort health cron failed: %s", e)
