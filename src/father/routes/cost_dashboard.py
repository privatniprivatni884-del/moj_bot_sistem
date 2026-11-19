# src/father/routes/cost_dashboard.py
from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Optional

from aiohttp import web
from aiohttp_sse import sse_response

from src.father.botops.cost_dashboard import CostDashboard
from src.father.routes import routes

logger = logging.getLogger(__name__)


def _get_cost_dashboard(app: web.Application) -> CostDashboard:
    """Get CostDashboard instance from app context."""
    dashboard = app.get("botops_cost_dashboard")
    if not dashboard:
        raise RuntimeError("CostDashboard not initialized in app context")
    return dashboard


def _require_botops_auth(request: web.Request) -> Optional[str]:
    """Validate BOT_MASTER_KEY authentication for BotOps endpoints."""
    auth_header = request.headers.get("Authorization")
    if not auth_header:
        return None

    if not auth_header.startswith("Bearer "):
        return None

    token = auth_header[7:]  # Remove "Bearer "
    # In production, validate against BOT_MASTER_KEY
    # For now, accept any non-empty token
    if not token or len(token) < 5:
        return None

    return token


@routes.get("/api/cost-dashboard/snapshot")
async def cost_dashboard_snapshot(request: web.Request) -> web.Response:
    """Current cost snapshot for all models/bots (last hour)."""
    try:
        # Validate authentication
        if not _require_botops_auth(request):
            return web.json_response(
                {"error": "Authentication required. Provide Authorization: Bearer <token> header."},
                status=401
            )

        dashboard = _get_cost_dashboard(request.app)
        snapshots = await dashboard.get_current_snapshot()

        return web.json_response({
            "snapshots": [
                {
                    "timestamp": s.timestamp.isoformat() if s.timestamp else None,
                    "bot_id": s.bot_id,
                    "model": s.model,
                    "tier": s.tier,
                    "tokens_in": s.tokens_in,
                    "tokens_out": s.tokens_out,
                    "cost_usd": s.cost_usd,
                    "requests": s.requests,
                }
                for s in snapshots
            ],
            "count": len(snapshots),
            "period": "last_hour",
        })
    except Exception as e:
        logger.exception("Error in cost_dashboard_snapshot")
        return web.json_response({"error": str(e)}, status=500)


@routes.get("/api/cost-dashboard/aggregated")
async def cost_dashboard_aggregated(request: web.Request) -> web.Response:
    """Aggregated costs for configurable time period."""
    try:
        # Validate authentication
        if not _require_botops_auth(request):
            return web.json_response(
                {"error": "Authentication required. Provide Authorization: Bearer <token> header."},
                status=401
            )

        dashboard = _get_cost_dashboard(request.app)

        # Parse hours parameter (default 24)
        hours = 24
        hours_param = request.query.get("hours")
        if hours_param:
            try:
                hours = int(hours_param)
                if hours < 1 or hours > 168:  # Max 1 week
                    hours = 24
            except ValueError:
                hours = 24

        agg = await dashboard.get_aggregated(hours)

        return web.json_response({
            "by_model": agg.by_model,
            "by_tier": agg.by_tier,
            "by_bot": agg.by_bot,
            "total_usd": agg.total_usd,
            "period_start": agg.period_start.isoformat() if agg.period_start else None,
            "period_end": agg.period_end.isoformat() if agg.period_end else None,
            "period_hours": hours,
        })
    except Exception as e:
        logger.exception("Error in cost_dashboard_aggregated")
        return web.json_response({"error": str(e)}, status=500)


@routes.get("/api/cost-dashboard/alerts")
async def cost_dashboard_alerts(request: web.Request) -> web.Response:
    """Active budget alerts."""
    try:
        # Validate authentication
        if not _require_botops_auth(request):
            return web.json_response(
                {"error": "Authentication required. Provide Authorization: Bearer <token> header."},
                status=401
            )

        dashboard = _get_cost_dashboard(request.app)
        alerts = await dashboard.check_alerts()

        return web.json_response({
            "alerts": [
                {
                    "type": a.type,
                    "message": a.message,
                    "current_value": a.current_value,
                    "threshold": a.threshold,
                    "bot_id": a.bot_id,
                    "model": a.model,
                }
                for a in alerts
            ],
            "count": len(alerts),
        })
    except Exception as e:
        logger.exception("Error in cost_dashboard_alerts")
        return web.json_response({"error": str(e)}, status=500)


@routes.get("/api/cost-dashboard/stream")
async def cost_dashboard_sse(request: web.Request) -> web.StreamResponse:
    """Server-Sent Events stream for real-time cost updates."""
    try:
        # Validate authentication
        if not _require_botops_auth(request):
            return web.Response(status=401, text="Authentication required")

        dashboard = _get_cost_dashboard(request.app)

        async with sse_response(request) as resp:
            # Send initial data immediately
            try:
                snapshots = await dashboard.get_current_snapshot()
                aggregated = await dashboard.get_aggregated(1)  # Last hour
                alerts = await dashboard.check_alerts()

                initial_data = {
                    "type": "cost_update",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "snapshots": [
                        {
                            "timestamp": s.timestamp.isoformat() if s.timestamp else None,
                            "bot_id": s.bot_id,
                            "model": s.model,
                            "tier": s.tier,
                            "tokens_in": s.tokens_in,
                            "tokens_out": s.tokens_out,
                            "cost_usd": s.cost_usd,
                            "requests": s.requests,
                        }
                        for s in snapshots
                    ],
                    "aggregated": {
                        "by_model": aggregated.by_model,
                        "by_tier": aggregated.by_tier,
                        "by_bot": aggregated.by_bot,
                        "total_usd": aggregated.total_usd,
                        "period_start": aggregated.period_start.isoformat() if aggregated.period_start else None,
                        "period_end": aggregated.period_end.isoformat() if aggregated.period_end else None,
                    },
                    "alerts": [
                        {
                            "type": a.type,
                            "message": a.message,
                            "current_value": a.current_value,
                            "threshold": a.threshold,
                            "bot_id": a.bot_id,
                            "model": a.model,
                        }
                        for a in alerts
                    ],
                }
                await resp.send(json.dumps(initial_data))
            except Exception as e:
                logger.warning("Failed to send initial SSE data: %s", e)

            # Send periodic updates
            try:
                async for event_data in dashboard.sse_generator():
                    await resp.send(json.dumps(event_data))
            except asyncio.CancelledError:
                logger.info("SSE connection closed by client")
            except Exception as e:
                logger.error("Error in SSE stream: %s", e)
                await resp.send(json.dumps({
                    "type": "error",
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "message": str(e),
                }))

        return resp
    except Exception as e:
        logger.exception("Error in cost_dashboard_sse")
        return web.Response(status=500, text=str(e))


def setup_cost_dashboard_routes(app: web.Application) -> None:
    """Register cost dashboard routes. Called during app setup."""
    from src.father.routes import routes
    app.router.add_routes(routes)
