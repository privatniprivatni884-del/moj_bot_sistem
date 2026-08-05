from __future__ import annotations

import logging
from datetime import datetime, timezone

from aiohttp import web

from src.database import get_sessionmaker
from src.father.routes import routes
from src.services.father_feature_requests import upsert_feature_request

logger = logging.getLogger(__name__)


@routes.post("/api/feature-request")
async def handle_feature_request_push(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid JSON"}, status=400)

    child_bot_id = body.get("child_bot_id")
    request_type = body.get("request_type")
    description = body.get("description")

    if not all([child_bot_id, request_type, description]):
        return web.json_response({"error": "missing fields"}, status=400)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "db not ready"}, status=503)

    sm = get_sessionmaker(db_cfg)
    created_at_str = body.get("created_at")
    created_at = None
    if created_at_str:
        try:
            created_at = datetime.fromisoformat(created_at_str)
        except (ValueError, TypeError):
            created_at = datetime.now(timezone.utc)

    async with sm() as session:
        await upsert_feature_request(
            session=session,
            child_bot_id=child_bot_id,
            request_type=request_type,
            description=description,
            created_at=created_at,
        )
        await session.commit()

    return web.json_response({"status": "ok"})
