from __future__ import annotations

import logging
from datetime import datetime, timezone

from sqlalchemy import select

from src.database import DatabaseConfig, get_sessionmaker
from src.models.godfather import FatherRegistry, FeatureRequestLog, SystemReport

logger = logging.getLogger(__name__)


async def get_template_list() -> list[dict]:
    from src.templates import list_templates, load_template

    names = list_templates()
    result: list[dict] = []
    for name in names:
        try:
            data = load_template(name)
            bot = data.get("bot", {})
            result.append(
                {
                    "name": name,
                    "services_count": len(bot.get("services", [])),
                    "schedule_days": len(bot.get("schedule", [])),
                    "timezone": bot.get("timezone", ""),
                    "language": bot.get("language", ""),
                    "cancel_deadline_minutes": bot.get("cancel_deadline_minutes", 0),
                    "booking_horizon_days": bot.get("booking_horizon_days", 0),
                }
            )
        except Exception as e:
            logger.warning("Failed to load template %s: %s", name, e)
    return result


async def get_template_detail(name: str) -> dict | None:
    from src.templates import load_template

    try:
        return load_template(name)
    except FileNotFoundError:
        return None


async def propagate_template(
    db_cfg: DatabaseConfig,
    template_name: str,
) -> dict:
    from src.templates import load_template

    try:
        load_template(template_name)
    except FileNotFoundError:
        return {"success": False, "error": f"Template '{template_name}' not found"}

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(
                FatherRegistry.status == "active",
                FatherRegistry.is_active.is_(True),
            )
        )
        fathers = result.scalars().all()

    return {
        "success": True,
        "template": template_name,
        "propagated_to": len(fathers),
        "fathers": [f.father_id for f in fathers],
    }


async def get_pending_feature_requests(
    db_cfg: DatabaseConfig,
    implemented: bool | None = None,
) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        query = select(FeatureRequestLog).order_by(FeatureRequestLog.created_at.desc())
        if implemented is not None:
            query = query.where(FeatureRequestLog.is_implemented == implemented)
        result = await session.execute(query)
        items = result.scalars().all()

    return [
        {
            "id": item.id,
            "father_id": item.father_bot_id,
            "child_id": item.child_bot_id,
            "request_type": item.request_type,
            "description": item.description,
            "is_implemented": item.is_implemented,
            "created_at": item.created_at.isoformat() if item.created_at else None,
        }
        for item in items
    ]


async def mark_feature_implemented(
    db_cfg: DatabaseConfig,
    feature_id: int,
    implemented: bool = True,
) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FeatureRequestLog).where(FeatureRequestLog.id == feature_id)
        )
        feature = result.scalar_one_or_none()
        if not feature:
            return {"success": False, "error": f"Feature request #{feature_id} not found"}

        feature.is_implemented = implemented
        await session.commit()

    return {
        "success": True,
        "feature_id": feature_id,
        "is_implemented": implemented,
    }


async def get_system_report_summary(
    db_cfg: DatabaseConfig,
    days: int = 30,
) -> dict:
    from datetime import timedelta

    from sqlalchemy import func

    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        total_reports = (
            await session.scalar(
                select(func.count(SystemReport.id)).where(SystemReport.report_date >= cutoff)
            )
            or 0
        )

        total_appointments = (
            await session.scalar(
                select(func.coalesce(func.sum(SystemReport.total_appointments), 0)).where(
                    SystemReport.report_date >= cutoff
                )
            )
            or 0
        )

        total_revenue = (
            await session.scalar(
                select(func.coalesce(func.sum(SystemReport.total_revenue), 0.0)).where(
                    SystemReport.report_date >= cutoff
                )
            )
            or 0.0
        )

        total_clients = (
            await session.scalar(
                select(func.coalesce(func.sum(SystemReport.total_clients), 0)).where(
                    SystemReport.report_date >= cutoff
                )
            )
            or 0
        )

        fathers_active = (
            await session.scalar(
                select(func.count(FatherRegistry.id)).where(
                    FatherRegistry.status == "active",
                    FatherRegistry.is_active.is_(True),
                )
            )
            or 0
        )

        total_fathers = await session.scalar(select(func.count(FatherRegistry.id))) or 0

    return {
        "period_days": days,
        "cutoff": cutoff.isoformat(),
        "total_reports": total_reports,
        "total_appointments": int(total_appointments),
        "total_revenue": round(total_revenue, 2),
        "total_clients": int(total_clients),
        "active_fathers": fathers_active,
        "total_fathers": total_fathers,
    }
