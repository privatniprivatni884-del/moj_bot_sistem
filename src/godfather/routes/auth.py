from __future__ import annotations

from datetime import datetime, timedelta, timezone

from aiohttp import web
from sqlalchemy import func, select

from src.database import get_sessionmaker
from src.godfather.auth import require_auth
from src.godfather.services import get_system_report_summary
from src.models.godfather import FatherRegistry, FeatureRequestLog, SystemReport

routes = web.RouteTableDef()


@routes.get("/api/dashboard")
@require_auth
async def dashboard(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    sm = get_sessionmaker(db_cfg)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)

    async with sm() as session:
        total_fathers = await session.scalar(select(func.count(FatherRegistry.id))) or 0

        active_fathers = (
            await session.scalar(
                select(func.count(FatherRegistry.id)).where(
                    FatherRegistry.status == "active",
                    FatherRegistry.is_active.is_(True),
                )
            )
            or 0
        )

        silent_fathers = (
            await session.scalar(
                select(func.count(FatherRegistry.id)).where(
                    FatherRegistry.status == "active",
                    FatherRegistry.is_active.is_(True),
                    FatherRegistry.last_report_at < cutoff,
                )
            )
            or 0
        )

        total_system_reports = await session.scalar(select(func.count(SystemReport.id))) or 0

        total_bots = (
            await session.scalar(select(func.coalesce(func.sum(FatherRegistry.child_bot_count), 0)))
            or 0
        )

        total_appointments = (
            await session.scalar(
                select(func.coalesce(func.sum(SystemReport.total_appointments), 0))
            )
            or 0
        )

        total_revenue = (
            await session.scalar(select(func.coalesce(func.sum(SystemReport.total_revenue), 0.0)))
            or 0.0
        )

        total_feature_requests = await session.scalar(select(func.count(FeatureRequestLog.id))) or 0

        recent_reports = (
            (
                await session.execute(
                    select(SystemReport).order_by(SystemReport.created_at.desc()).limit(10)
                )
            )
            .scalars()
            .all()
        )

    reports = [
        {
            "father_id": r.father_id,
            "date": r.created_at.isoformat() if r.created_at else None,
            "total_bots": r.total_bots,
            "active_bots": r.active_bots,
            "appointments": r.total_appointments,
            "revenue": r.total_revenue,
            "clients": r.total_clients,
        }
        for r in recent_reports
    ]

    return web.json_response(
        {
            "total_fathers": total_fathers,
            "active_fathers": active_fathers,
            "inactive_fathers": total_fathers - active_fathers,
            "silent_fathers": silent_fathers,
            "total_system_reports": total_system_reports,
            "total_bots": int(total_bots),
            "total_appointments": int(total_appointments),
            "total_revenue": round(total_revenue, 2),
            "total_feature_requests": total_feature_requests,
            "recent_reports": reports,
        }
    )


@routes.get("/api/cross-analytics")
@require_auth
async def cross_analytics(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    days = request.query.get("days", "7")
    try:
        days_int = min(int(days), 365)
    except ValueError:
        return web.json_response({"error": "invalid days"}, status=400)

    cutoff = datetime.now(timezone.utc) - timedelta(days=days_int)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(
                SystemReport.father_id,
                func.sum(SystemReport.total_appointments),
                func.sum(SystemReport.total_revenue),
                func.sum(SystemReport.total_clients),
                func.sum(SystemReport.total_bots),
                func.sum(SystemReport.active_bots),
            )
            .where(SystemReport.report_date >= cutoff)
            .group_by(SystemReport.father_id)
        )
        rows = result.all()

    per_father = [
        {
            "father_id": row[0],
            "total_appointments": int(row[1] or 0),
            "total_revenue": round(float(row[2] or 0), 2),
            "total_clients": int(row[3] or 0),
            "total_bots": int(row[4] or 0),
            "active_bots": int(row[5] or 0),
        }
        for row in rows
    ]

    totals = {
        "total_appointments": sum(r["total_appointments"] for r in per_father),
        "total_revenue": round(sum(r["total_revenue"] for r in per_father), 2),
        "total_clients": sum(r["total_clients"] for r in per_father),
        "total_bots": sum(r["total_bots"] for r in per_father),
        "active_bots": sum(r["active_bots"] for r in per_father),
    }

    return web.json_response(
        {
            "period_days": days_int,
            "cutoff": cutoff.isoformat(),
            "per_father": per_father,
            "totals": totals,
            "father_count": len(per_father),
        }
    )


@routes.get("/api/system-reports/summary")
@require_auth
async def system_report_summary(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    days_str = request.query.get("days", "30")
    try:
        days = min(int(days_str), 365)
    except ValueError:
        return web.json_response({"error": "invalid days"}, status=400)

    summary = await get_system_report_summary(db_cfg, days)
    return web.json_response(summary)
