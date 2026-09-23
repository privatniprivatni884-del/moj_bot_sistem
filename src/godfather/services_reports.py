from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.database import DatabaseConfig, get_sessionmaker
from src.godfather.feature_requests import get_pending_feature_requests
from src.godfather.services_kb_review import get_kb_queue_stats
from src.models.godfather import FatherRegistry, SystemReport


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
    kb_stats = await get_kb_queue_stats(db_cfg)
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
        "kb_queue_stats": kb_stats,
    }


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
