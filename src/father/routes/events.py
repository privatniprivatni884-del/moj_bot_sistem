from __future__ import annotations

import json
import logging

from aiohttp import web

from src.database import get_sessionmaker
from src.father.auth import require_auth
from src.father.routes import routes
from src.models.father import BotEvent

logger = logging.getLogger(__name__)


@routes.post("/api/event")
@require_auth
async def handle_event_push(request: web.Request) -> web.Response:
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"error": "invalid JSON"}, status=400)

    bot_id = body.get("bot_id")
    event_type = body.get("event_type")
    payload = body.get("payload")

    if not bot_id or not event_type:
        return web.json_response({"error": "missing fields"}, status=400)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "db not ready"}, status=503)

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        session.add(
            BotEvent(
                bot_id=bot_id,
                event_type=event_type,
                payload_json=json.dumps(payload or {}, ensure_ascii=False),
            )
        )
        await session.commit()

    return web.json_response({"status": "ok"})
