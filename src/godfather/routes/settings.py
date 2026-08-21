from __future__ import annotations

import logging

from aiohttp import web

from src.database import get_sessionmaker
from src.godfather.auth import require_auth
from src.godfather.feature_requests import (
    get_pending_feature_requests,
    mark_feature_implemented,
)
from src.godfather.services import (
    get_template_detail,
    get_template_list,
    propagate_template,
)
from src.godfather.telegram.alerts import notify_feature_request
from src.models.godfather import FeatureRequestLog

logger = logging.getLogger(__name__)

routes = web.RouteTableDef()


@routes.post("/api/feature-request")
@require_auth
async def receive_feature_request(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    father_bot_id = data.get("father_id", "").strip()
    child_bot_id = data.get("child_id", "").strip()
    request_type = data.get("request_type", "").strip()
    description = data.get("description", "").strip()
    template = data.get("template", "").strip()
    if not template:
        template = child_bot_id.split("-", 1)[0] if "-" in child_bot_id else ""

    if not father_bot_id or not child_bot_id or not request_type:
        return web.json_response(
            {"error": "missing required fields: father_id, child_id, request_type"},
            status=400,
        )

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        feature = FeatureRequestLog(
            father_bot_id=father_bot_id,
            child_bot_id=child_bot_id,
            request_type=request_type,
            description=description,
            template=template,
        )
        session.add(feature)
        await session.commit()
        feature_id = feature.id
        father_id_val = feature.father_bot_id
        req_type = feature.request_type
        desc = feature.description

    try:
        await notify_feature_request(
            request.app,
            {
                "id": feature_id,
                "father_id": father_id_val,
                "request_type": req_type,
                "description": desc,
            },
        )
    except Exception:
        logger.exception("Failed to send feature request alert")

    return web.json_response({"status": "logged", "father_id": father_bot_id})


@routes.get("/api/templates")
@require_auth
async def list_templates(request: web.Request) -> web.Response:
    templates = await get_template_list()
    return web.json_response({"templates": templates, "count": len(templates)})


@routes.get("/api/templates/{name}")
@require_auth
async def template_detail(request: web.Request) -> web.Response:
    name = request.match_info.get("name", "").strip()
    data = await get_template_detail(name)
    if data is None:
        return web.json_response({"error": f"Template '{name}' not found"}, status=404)
    return web.json_response(data)


@routes.post("/api/propagate-template")
@require_auth
async def propagate_template_route(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)

    template_name = data.get("template", "").strip()
    if not template_name:
        return web.json_response({"error": "template name required"}, status=400)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    result = await propagate_template(db_cfg, template_name)
    if not result["success"]:
        return web.json_response({"error": result["error"]}, status=404)
    return web.json_response(result)


@routes.get("/api/feature-requests")
@require_auth
async def list_feature_requests(request: web.Request) -> web.Response:
    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    implemented_str = request.query.get("implemented")
    implemented: bool | None = None
    if implemented_str is not None:
        implemented = implemented_str.lower() == "true"

    items = await get_pending_feature_requests(db_cfg, implemented)
    return web.json_response({"feature_requests": items, "count": len(items)})


@routes.post("/api/feature-requests/{feature_id}/implement")
@require_auth
async def implement_feature(request: web.Request) -> web.Response:
    try:
        feature_id = int(request.match_info.get("feature_id", ""))
    except (ValueError, TypeError):
        return web.json_response({"error": "invalid feature_id"}, status=400)

    try:
        data = await request.json()
    except Exception:
        data = {}

    implemented = data.get("implemented", True)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "database not configured"}, status=500)

    result = await mark_feature_implemented(db_cfg, feature_id, implemented)
    if not result["success"]:
        return web.json_response({"error": result["error"]}, status=404)
    return web.json_response(result)
