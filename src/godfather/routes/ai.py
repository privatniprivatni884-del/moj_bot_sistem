from __future__ import annotations

from aiohttp import web

from src.crews.godfather.circuit_breaker import CircuitBreaker, CircuitBreakerConfig
from src.crews.godfather.cost_tracker import CostTracker
from src.crews.godfather.db import get_pending_escalations, update_decision_status
from src.database import get_sessionmaker
from src.godfather.auth import require_auth
from src.models.father import AiDecisionLog

routes = web.RouteTableDef()


@routes.get("/api/ai/pending")
@require_auth
async def list_pending(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "no db"}, status=500)
    pending = await get_pending_escalations(db_cfg)
    return web.json_response({"pending": pending, "count": len(pending)})


@routes.post("/api/ai/decision/{id}/override")
@require_auth
async def override_decision(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "no db"}, status=500)
    try:
        dec_id = int(request.match_info["id"])
    except ValueError:
        return web.json_response({"error": "invalid id"}, status=400)

    body = await request.json()
    new_status = body.get("status", "rejected")
    await update_decision_status(db_cfg, dec_id, new_status, "human")
    return web.json_response({"status": "ok"})


@routes.get("/api/ai/cost")
@require_auth
async def ai_cost(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "no db"}, status=500)
    tracker = CostTracker(db_cfg)
    daily = await tracker.daily_total()
    return web.json_response({"daily_total": daily})


@routes.get("/api/ai/circuit-breaker")
@require_auth
async def circuit_breaker_status(request: web.Request) -> web.Response:
    cb = request.app.get("_circuit_breaker") or CircuitBreaker(CircuitBreakerConfig())
    return web.json_response(cb.status())


@routes.get("/api/ai/audit")
@require_auth
async def audit_log(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "no db"}, status=500)
    limit_str = request.query.get("limit", "50")
    try:
        limit = min(int(limit_str), 200)
    except ValueError:
        limit = 50

    from sqlalchemy import select

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecisionLog)
            .order_by(AiDecisionLog.created_at.desc())
            .limit(limit)
        )
        items = result.scalars().all()

    data = [
        {
            "id": e.id,
            "decision_id": e.decision_id,
            "event_type": e.event_type,
            "actor": e.actor,
            "notes": e.notes,
            "created_at": e.created_at.isoformat() if e.created_at else None,
        }
        for e in items
    ]
    return web.json_response({"audit": data, "count": len(data)})
