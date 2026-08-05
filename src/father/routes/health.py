from __future__ import annotations

from aiohttp import web

from src.father.routes import routes


@routes.get("/health")
async def health(request: web.Request) -> web.Response:
    return web.json_response({"status": "ok"})
