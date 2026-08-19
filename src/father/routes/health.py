from __future__ import annotations

import time

from aiohttp import web

from src.father.routes import routes

_start = time.monotonic()


@routes.get("/health")
async def health(request: web.Request) -> web.Response:
    db_ok = False
    db_cfg = request.app.get("db_cfg")
    if db_cfg:
        try:
            from sqlalchemy import text

            from src.database import get_sessionmaker

            sm = get_sessionmaker(db_cfg)
            async with sm() as session:
                await session.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
    return web.json_response(
        {
            "status": "ok",
            "db": db_ok,
            "uptime_s": int(time.monotonic() - _start),
            "version": "0.1.0",
        }
    )
