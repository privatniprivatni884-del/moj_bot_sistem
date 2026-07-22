from __future__ import annotations

from datetime import datetime, timedelta, timezone

from aiohttp import web
from sqlalchemy import func, select

from src.database import get_sessionmaker
from src.father.auth import require_auth
from src.models.father import FATHER_SCHEMA, AnalyticsAggregate, BotRegistry, DailyReport
from src.services.backup import backup_schema

routes = web.RouteTableDef()


@routes.get("/health")
async def health(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok"})


@routes.post("/api/register")
@require_auth
async def register_bot(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    bot_id = data.get("bot_id", "").strip()
    token_encrypted = data.get("token_encrypted", "").strip()
    owner_telegram_id = data.get("owner_telegram_id")
    template = data.get("template", "")

    if not bot_id or not token_encrypted or not owner_telegram_id:
        return web.json_response({"error": "missing required fields"}, status=400)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry).where(BotRegistry.bot_id == bot_id)
        )
        bot = result.scalar_one_or_none()

        if bot:
            bot.token_encrypted = token_encrypted
            bot.owner_telegram_id = owner_telegram_id
            bot.template = template
            bot.status = "active"
            bot.is_active = True
            bot.last_report_at = datetime.now(timezone.utc)
        else:
            bot = BotRegistry(
                bot_id=bot_id,
                token_encrypted=token_encrypted,
                owner_telegram_id=owner_telegram_id,
                template=template,
                status="active",
                last_report_at=datetime.now(timezone.utc),
            )
            session.add(bot)

        await session.commit()

    return web.json_response({"status": "registered", "bot_id": bot_id})


@routes.post("/api/report")
@require_auth
async def receive_report(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    bot_id = data.get("bot_id", "").strip()
    if not bot_id:
        return web.json_response({"error": "missing bot_id"}, status=400)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        bot_reg = await session.execute(
            select(BotRegistry).where(BotRegistry.bot_id == bot_id)
        )
        bot = bot_reg.scalar_one_or_none()
        if not bot:
            return web.json_response({"error": "bot not registered"}, status=404)

        report = DailyReport(
            bot_id=bot_id,
            total_appointments=data.get("total_appointments", 0),
            new_clients=data.get("new_clients", 0),
            revenue=data.get("revenue", 0.0),
            no_shows=data.get("no_shows", 0),
            insights=data.get("insights", ""),
        )
        session.add(report)

        bot.last_report_at = datetime.now(timezone.utc)
        await session.commit()

    return web.json_response({"status": "report_received", "bot_id": bot_id})


@routes.post("/api/aggregate")
@require_auth
async def receive_analytics(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    bot_id = data.get("bot_id", "").strip()
    period = data.get("period", "").strip().lower()
    period_start = data.get("period_start")
    period_end = data.get("period_end")

    if not bot_id or period not in ("daily", "weekly", "monthly"):
        return web.json_response({"error": "missing or invalid bot_id/period"}, status=400)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    try:
        start_dt = datetime.fromisoformat(period_start)
        end_dt = datetime.fromisoformat(period_end)
    except (TypeError, ValueError):
        return web.json_response({"error": "invalid period_start/period_end"}, status=400)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        bot_reg = await session.execute(
            select(BotRegistry).where(BotRegistry.bot_id == bot_id)
        )
        if not bot_reg.scalar_one_or_none():
            return web.json_response({"error": "bot not registered"}, status=404)

        existing = await session.execute(
            select(AnalyticsAggregate).where(
                AnalyticsAggregate.bot_id == bot_id,
                AnalyticsAggregate.period == period,
                AnalyticsAggregate.period_start == start_dt,
                AnalyticsAggregate.period_end == end_dt,
            )
        )
        agg = existing.scalar_one_or_none()

        if agg:
            agg.total_appointments = data.get("total_appointments", agg.total_appointments)
            agg.total_revenue = data.get("total_revenue", agg.total_revenue)
            agg.unique_clients = data.get("unique_clients", agg.unique_clients)
        else:
            agg = AnalyticsAggregate(
                bot_id=bot_id,
                period=period,
                period_start=start_dt,
                period_end=end_dt,
                total_appointments=data.get("total_appointments", 0),
                total_revenue=data.get("total_revenue", 0.0),
                unique_clients=data.get("unique_clients", 0),
            )
            session.add(agg)

        await session.commit()

    return web.json_response({"status": "aggregate_saved", "bot_id": bot_id})


@routes.get("/api/silent-bots")
@require_auth
async def list_silent_bots(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry).where(
                BotRegistry.status == "active",
                BotRegistry.is_active.is_(True),
                BotRegistry.last_report_at < cutoff,
            )
        )
        silent = result.scalars().all()

    bots = [
        {
            "bot_id": b.bot_id,
            "template": b.template,
            "last_report_at": b.last_report_at.isoformat() if b.last_report_at else None,
            "owner_telegram_id": b.owner_telegram_id,
        }
        for b in silent
    ]

    return web.json_response({"bots": bots, "count": len(bots)})


@routes.get("/api/dashboard")
@require_auth
async def dashboard(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    cutoff = datetime.now(timezone.utc) - timedelta(hours=24)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        total_bots = await session.scalar(
            select(func.count(BotRegistry.id))
        ) or 0

        active_bots = await session.scalar(
            select(func.count(BotRegistry.id)).where(
                BotRegistry.status == "active",
                BotRegistry.is_active.is_(True),
            )
        ) or 0

        silent_bots = await session.scalar(
            select(func.count(BotRegistry.id)).where(
                BotRegistry.status == "active",
                BotRegistry.is_active.is_(True),
                BotRegistry.last_report_at < cutoff,
            )
        ) or 0

        total_appointments = await session.scalar(
            select(func.coalesce(func.sum(DailyReport.total_appointments), 0))
        ) or 0

        total_revenue = await session.scalar(
            select(func.coalesce(func.sum(DailyReport.revenue), 0.0))
        ) or 0.0

        recent = (
            await session.execute(
                select(DailyReport)
                .order_by(DailyReport.created_at.desc())
                .limit(10)
            )
        ).scalars().all()

    reports = [
        {
            "bot_id": r.bot_id,
            "date": r.created_at.isoformat() if r.created_at else None,
            "appointments": r.total_appointments,
            "revenue": r.revenue,
        }
        for r in recent
    ]

    return web.json_response({
        "total_bots": total_bots,
        "active_bots": active_bots,
        "inactive_bots": total_bots - active_bots,
        "silent_bots": silent_bots,
        "total_appointments": int(total_appointments),
        "total_revenue": round(total_revenue, 2),
        "recent_reports": reports,
    })


@routes.post("/api/backup")
@require_auth
async def run_backup(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry).where(
                BotRegistry.status == "active",
                BotRegistry.is_active.is_(True),
            )
        )
        bots = result.scalars().all()

    def _run(schema: str, label: str) -> dict:
        try:
            p = backup_schema(db_cfg, schema, label)
            return {"schema": schema, "label": label, "path": str(p), "size": p.stat().st_size}
        except Exception as exc:
            return {"schema": schema, "label": label, "error": str(exc)}

    backed_up: list[dict] = []
    errors: list[dict] = []

    father = _run(FATHER_SCHEMA, "father")
    (errors if father.get("error") else backed_up).append(father)

    for bot in bots:
        schema = bot.bot_id.replace("-", "_")
        result = _run(schema, bot.bot_id)
        (errors if result.get("error") else backed_up).append(result)

    return web.json_response({
        "backed_up": backed_up,
        "errors": errors,
        "count": len(backed_up),
    })


@routes.get("/api/monthly-report")
@require_auth
async def monthly_report(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    year = request.query.get("year")
    month = request.query.get("month")
    if not year or not month:
        return web.json_response({"error": "year and month required"}, status=400)

    try:
        y, m = int(year), int(month)
    except ValueError:
        return web.json_response({"error": "invalid year/month"}, status=400)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(
                DailyReport.bot_id,
                func.sum(DailyReport.total_appointments),
                func.sum(DailyReport.revenue),
                func.sum(DailyReport.new_clients),
                func.sum(DailyReport.no_shows),
            )
            .where(
                func.extract("year", DailyReport.created_at) == y,
                func.extract("month", DailyReport.created_at) == m,
            )
            .group_by(DailyReport.bot_id)
        )
        rows = result.all()

    per_bot = [
        {
            "bot_id": row[0],
            "total_appointments": int(row[1] or 0),
            "total_revenue": round(float(row[2] or 0), 2),
            "new_clients": int(row[3] or 0),
            "no_shows": int(row[4] or 0),
        }
        for row in rows
    ]

    totals = {
        "total_appointments": sum(r["total_appointments"] for r in per_bot),
        "total_revenue": round(sum(r["total_revenue"] for r in per_bot), 2),
        "new_clients": sum(r["new_clients"] for r in per_bot),
        "no_shows": sum(r["no_shows"] for r in per_bot),
    }

    return web.json_response({
        "year": y,
        "month": m,
        "per_bot": per_bot,
        "totals": totals,
    })


@routes.post("/api/takeover/{bot_id}")
@require_auth
async def takeover_bot(request: web.Request) -> web.Response:
    bot_id = request.match_info.get("bot_id", "").strip()
    if not bot_id:
        return web.json_response({"error": "missing bot_id"}, status=400)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(BotRegistry).where(BotRegistry.bot_id == bot_id)
        )
        bot = result.scalar_one_or_none()
        if not bot:
            return web.json_response({"error": "bot not found"}, status=404)

        if bot.status == "taken_over":
            return web.json_response({"error": "bot already taken over"}, status=409)

        token_encrypted = bot.token_encrypted
        owner_id = bot.owner_telegram_id
        template = bot.template

        bot.status = "taken_over"
        await session.commit()

    return web.json_response({
        "status": "takeover_initiated",
        "bot_id": bot_id,
        "token_encrypted": token_encrypted,
        "owner_telegram_id": owner_id,
        "template": template,
    })
