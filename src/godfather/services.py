from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import func, select

from src.database import DatabaseConfig, get_sessionmaker
from src.models.godfather import FatherRegistry, FeatureRequestLog, SystemReport
from src.profile_loader import atomic_toml_write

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
                    "cancel_deadline_min": bot.get("cancel_deadline_min", 0),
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
    config_dir: Path | None = None,
) -> dict:
    from src.profile_loader import merge_template_additive
    from src.templates import load_template

    try:
        template_data = load_template(template_name)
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

    import toml

    config_dir = config_dir or Path("config")
    updated: list[str] = []
    for path in sorted(config_dir.glob("*.toml")):
        try:
            raw = toml.load(path)
        except Exception as e:
            logger.warning("Skipping unreadable config %s: %s", path, e)
            continue
        bot = raw.get("bot")
        if not isinstance(bot, dict) or bot.get("template") != template_name:
            continue
        try:
            raw = merge_template_additive(template_data, raw)
        except ValueError as e:
            logger.warning("Skipping %s: %s", path, e)
            continue
        atomic_toml_write(path, raw)
        updated.append(path.stem)

    return {
        "success": True,
        "template": template_name,
        "propagated_to": len(updated),
        "bots": updated,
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


async def get_all_fathers(
    db_cfg: DatabaseConfig,
) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(select(FatherRegistry).order_by(FatherRegistry.father_id))
        fathers = result.scalars().all()
    return [
        {
            "father_id": f.father_id,
            "name": f.name,
            "status": f.status,
            "is_active": f.is_active,
            "child_bot_count": getattr(f, "child_bot_count", 0),
            "last_report_at": f.last_report_at.isoformat() if f.last_report_at else None,
            "created_at": f.created_at.isoformat() if f.created_at else None,
        }
        for f in fathers
    ]


async def get_father_with_report(
    db_cfg: DatabaseConfig,
    father_id: str,
) -> tuple[dict | None, dict | None]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        father = result.scalar_one_or_none()
        if not father:
            return None, None
        rpt = await session.execute(
            select(SystemReport)
            .where(SystemReport.father_id == father_id)
            .order_by(SystemReport.report_date.desc())
            .limit(1)
        )
        report = rpt.scalar_one_or_none()
    f = {
        "father_id": father.father_id,
        "name": father.name,
        "status": father.status,
        "is_active": father.is_active,
        "child_bot_count": getattr(father, "child_bot_count", 0),
        "created_at": father.created_at.isoformat() if father.created_at else None,
    }
    r = None
    if report:
        r = {
            "report_date": report.report_date.isoformat() if report.report_date else None,
            "child_bot_count": report.total_bots,
            "total_appointments": report.total_appointments,
            "total_revenue": report.total_revenue,
            "total_clients": report.total_clients,
        }
    return f, r


async def get_recent_reports(
    db_cfg: DatabaseConfig,
    limit: int = 10,
) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(SystemReport).order_by(SystemReport.report_date.desc()).limit(limit)
        )
        reports = result.scalars().all()
    return [
        {
            "id": r.id,
            "father_id": r.father_id,
            "report_date": r.report_date.isoformat() if r.report_date else None,
            "child_bot_count": r.total_bots,
            "total_appointments": r.total_appointments,
            "total_revenue": r.total_revenue,
            "total_clients": r.total_clients,
        }
        for r in reports
    ]


async def get_dashboard_data(
    db_cfg: DatabaseConfig,
) -> dict:
    fathers = await get_all_fathers(db_cfg)
    total = len(fathers)
    active = sum(1 for f in fathers if f["is_active"] and f["status"] == "active")

    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(
                FatherRegistry.is_active.is_(True),
                FatherRegistry.last_report_at.isnot(None),
                FatherRegistry.last_report_at < cutoff,
            )
        )
        silent = len(result.scalars().all())

    summary = await get_system_report_summary(db_cfg, days=30)
    features_pending = await get_pending_feature_requests(db_cfg, implemented=False)
    features_implemented = await get_pending_feature_requests(db_cfg, implemented=True)
    recent = await get_recent_reports(db_cfg, limit=10)
    return {
        "total_fathers": total,
        "active_fathers": active,
        "silent_fathers": silent,
        "total_child_bots": sum(f.get("child_bot_count", 0) for f in fathers),
        "total_appointments": summary["total_appointments"],
        "total_revenue": summary["total_revenue"],
        "total_clients": summary["total_clients"],
        "pending_features": len(features_pending),
        "implemented_features": len(features_implemented),
        "recent_reports": recent,
        "reports_by_date": [r for r in recent if r.get("report_date")],
        "revenue_by_father": [{"father_id": f["father_id"], "revenue": 0} for f in fathers],
    }


async def get_all_features(
    db_cfg: DatabaseConfig,
    implemented_filter: bool | None = None,
) -> list[dict]:
    return await get_pending_feature_requests(db_cfg, implemented=implemented_filter)


async def get_cross_category_analytics(db_cfg: DatabaseConfig) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        numerator = await session.execute(
            select(
                FeatureRequestLog.template,
                FeatureRequestLog.request_type,
                func.count(func.distinct(FeatureRequestLog.child_bot_id)),
                func.max(FeatureRequestLog.description),
            )
            .where(FeatureRequestLog.is_implemented.is_(False))
            .where(FeatureRequestLog.template != "")
            .group_by(FeatureRequestLog.template, FeatureRequestLog.request_type)
        )
        denominator = await session.execute(
            select(
                FeatureRequestLog.template,
                func.count(func.distinct(FeatureRequestLog.child_bot_id)),
            )
            .where(FeatureRequestLog.template != "")
            .group_by(FeatureRequestLog.template)
        )

    totals: dict[str, int] = {
        row[0]: int(row[1] or 0) for row in denominator.all()
    }

    categories: dict[str, list] = {}
    suggestions: list = []
    for template, request_type, bots, sample_description in numerator.all():
        if not template:
            continue
        bots_int = int(bots or 0)
        total = totals.get(template, 0)
        pct = round(bots_int / total * 100) if total else 0
        categories.setdefault(template, []).append(
            {
                "request_type": request_type,
                "bots": bots_int,
                "total": total,
                "pct": pct,
                "sample_description": sample_description or "",
            }
        )
        if total and bots_int / total >= 0.5:
            suggestions.append(
                {
                    "template": template,
                    "request_type": request_type,
                    "bots": bots_int,
                    "total": total,
                }
            )

    category_list = [
        {
            "template": template,
            "total_bots": totals.get(template, 0),
            "requests": sorted(
                requests, key=lambda r: (-r["bots"], r["request_type"])
            ),
        }
        for template, requests in sorted(categories.items())
    ]
    suggestions.sort(key=lambda s: (-s["bots"], s["template"], s["request_type"]))

    return {"categories": category_list, "suggestions": suggestions}


async def toggle_father_status(
    db_cfg: DatabaseConfig,
    father_id: str,
) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == father_id)
        )
        father = result.scalar_one_or_none()
        if not father:
            return {"success": False, "error": f"Father '{father_id}' not found"}
        father.is_active = not father.is_active
        father.status = "active" if father.is_active else "inactive"
        await session.commit()
    return {"success": True, "father_id": father_id, "is_active": father.is_active}


async def mark_all_features_implemented(db_cfg: DatabaseConfig) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(FeatureRequestLog).where(FeatureRequestLog.is_implemented.is_(False))
        )
        features = result.scalars().all()
        for f in features:
            f.is_implemented = True
        await session.commit()
    return {"success": True, "count": len(features)}
