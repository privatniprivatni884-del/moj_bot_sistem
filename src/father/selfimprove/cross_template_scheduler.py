"""Cross-template scheduler crons (SI-5 v2-4 §11.4, §11.5)."""
import logging
import os
from datetime import datetime, timezone

from sqlalchemy import select

from src.database import get_sessionmaker
from src.father.selfimprove.cross_template import check_template_version_conflict
from src.father.selfimprove.guardrails import check_bridge_guardrails
from src.models.father import CrossTemplateBridge, Experiment

logger = logging.getLogger(__name__)


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


async def cron_bridge_guardrails(app) -> None:
    """Check per-bridge guardrails every 5 minutes (spec §11.4)."""
    if not _env_bool("CROSS_TEMPLATE_EXPERIMENTS", False):
        return
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        return

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.guardrail_enabled.is_(True),
                CrossTemplateBridge.status.in_(["active", "canary"]),
            )
        )
        for bridge in bridges.scalars().all():
            result = await check_bridge_guardrails(bridge.id, db_cfg)
            if result.paused:
                bridge.status = "paused"
                bridge.guardrail_paused_at = datetime.now(timezone.utc)
                bridge.guardrail_pause_reason = result.reason
                session.add(bridge)
                logger.warning(f"Bridge {bridge.id} paused by guardrail: {result.reason}")
        await session.commit()


async def cron_cross_template_version_check(app) -> None:
    """Check template version conflicts hourly; pause affected experiments (spec §11.5)."""
    if not _env_bool("CROSS_TEMPLATE_EXPERIMENTS", False):
        return
    db_cfg = app.get("db_cfg")
    if not db_cfg:
        return

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        bridges = await session.execute(
            select(CrossTemplateBridge).where(
                CrossTemplateBridge.status.in_(["active", "canary"]),
            )
        )
        for bridge in bridges.scalars().all():
            conflicts = await check_template_version_conflict(db_cfg, bridge.id)
            if conflicts:
                experiments = await session.execute(
                    select(Experiment).where(
                        Experiment.cross_template_enabled.is_(True),
                        Experiment.source_template == bridge.source_template,
                        Experiment.status == "running",
                    )
                )
                # Filter target_templates in Python for cross-dialect safety
                for exp in experiments.scalars().all():
                    if bridge.target_template not in (exp.target_templates or []):
                        continue
                    exp.status = "paused"
                    exp.pause_reason = f"template_version_conflict: {conflicts}"
                    session.add(exp)
                bridge.status = "paused"
                bridge.guardrail_pause_reason = f"version_conflict: {conflicts}"
                session.add(bridge)
                logger.warning(
                    f"Paused experiment(s) on bridge {bridge.id} due to template version conflict: {conflicts}"
                )
        await session.commit()
