from __future__ import annotations

from aiohttp import web

from src.services.bot_cloner import clone_request, plan_clone_request


routes = web.RouteTableDef()


@routes.post("/api/clone-bot/plan")
async def api_plan_clone(request: web.Request) -> web.Response:
    data = await request.json()
    db_cfg = request.app["db_cfg"]
    result, status = await plan_clone_request(db_cfg, data)
    return web.json_response(result, status=status)


@routes.post("/api/clone-bot")
async def api_clone_bot(request: web.Request) -> web.Response:
    data = await request.json()
    db_cfg = request.app["db_cfg"]
    result, status = await clone_request(db_cfg, data)
    return web.json_response(result, status=status)
