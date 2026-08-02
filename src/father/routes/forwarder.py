from __future__ import annotations

import logging

from aiohttp import web

from src.father.auth import require_auth
from src.father.routes import routes
from src.services.godfather_forwarder import (
    forward_pending_feature_requests,
    forward_system_report,
)

logger = logging.getLogger(__name__)


@routes.post("/api/forward/system-report")
@require_auth
async def trigger_forward_system_report(request: web.Request) -> web.Response:
    result = await forward_system_report(request.app)
    return web.json_response(result)


@routes.post("/api/forward/feature-requests")
@require_auth
async def trigger_forward_feature_requests(request: web.Request) -> web.Response:
    results = await forward_pending_feature_requests(request.app)
    return web.json_response({"forwarded": len(results), "results": results})
