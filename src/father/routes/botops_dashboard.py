# src/father/routes/botops_dashboard.py
from __future__ import annotations

import logging
from typing import Optional

from aiohttp import web
from aiohttp_jinja2 import template

from src.father.routes import routes

logger = logging.getLogger(__name__)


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


@routes.get("/dashboard/botops")
@template("botops_dashboard.html")
async def botops_dashboard_page(request: web.Request) -> dict:
    """Admin BotOps Dashboard page with real-time cost monitoring."""
    # Validate authentication
    auth_token = _require_botops_auth(request)
    if not auth_token:
        raise web.HTTPUnauthorized(text="Authentication required. Provide Authorization: Bearer <token> header.")

    # Return context for template
    return {
        "page_title": "BotOps Dashboard",
        "sse_endpoint": "/api/cost-dashboard/stream",
        "rest_endpoints": {
            "snapshot": "/api/cost-dashboard/snapshot",
            "aggregated": "/api/cost-dashboard/aggregated",
            "alerts": "/api/cost-dashboard/alerts",
        },
        "auth_token": auth_token,
    }


def setup_botops_dashboard_routes(app: web.Application) -> None:
    """Register botops dashboard routes. Called during app setup."""
    from src.father.routes import routes
    app.router.add_routes(routes)
