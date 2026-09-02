"""Cross-bot API routes (SI-4-v2)."""
from __future__ import annotations

from aiohttp import web
from aiohttp.web_request import Request
from aiohttp.web_response import Response

from src.father.routes import require_auth
from src.father.selfimprove.crossbot_analytics import compute_daily_analytics
from src.father.selfimprove.privacy_controls import get_effective_privacy
from src.father.selfimprove.crossbot_rollback import revoke_propagation
from src.father.selfimprove.crossbot_audit import write_audit
from src.father.selfimprove.ml_conflict_resolver import train_conflict_model, promote_champion
from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import CrossBotAuditLog, CrossBotKBEntry, CrossBotKBEntry

from datetime import date

routes = web.RouteTableDef()


@routes.get("/api/crossbot/analytics")
@require_auth
async def get_analytics(request: Request) -> Response:
    """Get analytics for a date/template (Godfather only)."""
    db_cfg = request.app["db_cfg"]
    d = request.query.get("date")
    template = request.query.get("template")
    if not d or not template:
        return web.json_response({"error": "date and template required"}, status=400)
    # TODO: query CrossBotAnalyticsDaily
    return web.json_response({"date": d, "template": template, "data": {}})


@routes.get("/api/crossbot/privacy/{bot_id}")
@require_auth
async def get_privacy(request: Request) -> Response:
    """Get privacy controls for a bot (Owner/Godfather)."""
    bot_id = request.match_info["bot_id"]
    db_cfg = request.app["db_cfg"]
    # TODO: query PrivacyControl
    return web.json_response({"bot_id": bot_id, "controls": {}})


@routes.put("/api/crossbot/privacy/{bot_id}")
@require_auth
async def put_privacy(request: Request) -> Response:
    """Update privacy controls (Godfather)."""
    bot_id = request.match_info["bot_id"]
    data = await request.json()
    # TODO: update PrivacyControl
    return web.json_response({"status": "updated"})


@routes.get("/api/crossbot/template-bridge")
@require_auth
async def list_bridges(request: Request) -> Response:
    """List cross-template bridges (Godfather)."""
    # TODO: query CrossTemplateBridge
    return web.json_response({"bridges": []})


@routes.post("/api/crossbot/template-bridge")
@require_auth
async def create_bridge(request: Request) -> Response:
    """Create cross-template bridge (Godfather)."""
    data = await request.json()
    # TODO: create CrossTemplateBridge
    return web.json_response({"status": "created"})


@routes.post("/api/crossbot/template-bridge/{bridge_id}/promote")
@require_auth
async def promote_bridge(request: Request) -> Response:
    """Promote canary bridge to active (Godfather)."""
    bridge_id = int(request.match_info["bridge_id"])
    # TODO: promote canary
    return web.json_response({"status": "promoted"})


@routes.post("/api/crossbot/conflict-model")
@require_auth
async def retrain_conflict_model(request: Request) -> Response:
    """Retrain ML conflict model (Godfather)."""
    db_cfg = request.app["db_cfg"]
    # TODO: call train_conflict_model
    return web.json_response({"status": "training_started"})


@routes.post("/api/crossbot/conflict-model/promote")
@require_auth
async def promote_conflict_model(request: Request) -> Response:
    """Promote challenger to champion (Godfather)."""
    data = await request.json()
    model_version = data.get("model_version")
    # TODO: call promote_champion
    return web.json_response({"status": "promoted"})


@routes.post("/api/crossbot/rollback/{entry_id}")
@require_auth
async def rollback_entry(request: Request) -> Response:
    """Revoke a propagated KB entry (Godfather)."""
    entry_id = int(request.match_info["entry_id"])
    db_cfg = request.app["db_cfg"]
    # TODO: call revoke_propagation
    return web.json_response({"status": "revoked"})


@routes.get("/api/crossbot/audit")
@require_auth
async def get_audit(request: Request) -> Response:
    """Query audit log (Godfather)."""
    # TODO: query CrossBotAuditLog
    return web.json_response({"audit": []})
