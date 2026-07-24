from __future__ import annotations

from datetime import datetime

from aiohttp import web
from sqlalchemy import select

from src.database import get_sessionmaker
from src.father.auth import require_auth
from src.father.routes import routes
from src.models.father import AnalyticsAggregate, BotRegistry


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
        bot_reg = await session.execute(select(BotRegistry).where(BotRegistry.bot_id == bot_id))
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
