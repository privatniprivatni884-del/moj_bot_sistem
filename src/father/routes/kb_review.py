"""KB Review API endpoints."""

from __future__ import annotations

from aiohttp import web

from src.father.auth import require_auth
from src.father.selfimprove.kb_review import build_digest, review_approve, review_reject
from src.father.routes import routes


@routes.post("/api/kb-review/{item_id}")
@require_auth
async def kb_review_handler(request: web.Request) -> web.Response:
    """Handle review approve/reject actions."""
    item_id = int(request.match_info["item_id"])
    data = await request.json()
    action = data.get("action")
    edited = data.get("edited_answer")
    db_cfg = request.app["db_cfg"]
    
    if action == "approve":
        status = await review_approve(db_cfg, item_id, edited_answer=edited)
    elif action == "reject":
        status = await review_reject(db_cfg, item_id)
    else:
        return web.json_response({"error": "invalid action"}, status=400)
    return web.json_response({"status": status})


@routes.get("/api/kb-review/pending")
@require_auth
async def kb_review_pending(request: web.Request) -> web.Response:
    """Get all pending review items."""
    db_cfg = request.app["db_cfg"]
    digest = await build_digest(db_cfg)
    return web.json_response(digest)


@routes.get("/api/kb-review/stats")
@require_auth
async def kb_review_stats(request: web.Request) -> web.Response:
    """Get review queue statistics."""
    db_cfg = request.app["db_cfg"]
    digest = await build_digest(db_cfg)
    return web.json_response(digest["stats"])
