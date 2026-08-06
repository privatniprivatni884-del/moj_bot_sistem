from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from aiohttp import web
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from src.database import get_sessionmaker
from src.father.auth import require_auth
from src.father.routes import routes
from src.models.father import BotEvent, BotRegistry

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
    event_key = body.get("event_key")

    if not bot_id or not event_type:
        return web.json_response({"error": "missing fields"}, status=400)

    from src.father.validation import is_valid_bot_id

    if not is_valid_bot_id(bot_id):
        return web.json_response({"error": "invalid bot_id"}, status=400)

    db_cfg = request.app.get("db_cfg")
    if not db_cfg:
        return web.json_response({"error": "db not ready"}, status=503)

    sm = get_sessionmaker(db_cfg)
    now = datetime.now(timezone.utc)
    async with sm() as session:
        if event_key:
            existing = await session.execute(
                select(BotEvent).where(
                    BotEvent.bot_id == bot_id, BotEvent.event_key == event_key
                )
            )
            if existing.scalar_one_or_none():
                return web.json_response({"status": "ok", "duplicate": True})

        session.add(
            BotEvent(
                bot_id=bot_id,
                event_type=event_type,
                payload_json=json.dumps(payload or {}, ensure_ascii=False),
                event_key=event_key or None,
                processed=False,
            )
        )
        await session.execute(
            update(BotRegistry)
            .where(BotRegistry.bot_id == bot_id)
            .values(last_event_at=now)
        )
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            return web.json_response({"status": "ok", "duplicate": True})

    return web.json_response({"status": "ok"})
