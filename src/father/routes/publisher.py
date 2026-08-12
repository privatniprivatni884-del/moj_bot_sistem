from __future__ import annotations

from aiohttp import web

from src.father.auth import require_auth
from src.father.routes import routes


@routes.post("/api/create-bot")
@require_auth
async def create_bot_route(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)
    bot_id = data.get("bot_id")
    token = data.get("token")
    owner_id = data.get("owner_telegram_id")
    template = data.get("template")
    hosting = data.get("hosting", "client")
    if not bot_id or not token or not owner_id or not template:
        return web.json_response({"error": "missing required fields"}, status=400)
    from src.services.bot_publisher import create_bot

    result = await create_bot(bot_id, token, owner_id, template, hosting)
    if result.get("code") == 409:
        return web.json_response(result, status=409)
    if result.get("code") == 400:
        return web.json_response(result, status=400)
    return web.json_response(result)


@routes.post("/api/publish-profile")
@require_auth
async def publish_profile_route(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)
    bot_id = data.get("bot_id")
    owner_id = data.get("owner_telegram_id")
    template = data.get("template")
    employees = data.get("employees")
    if not bot_id or not owner_id or not template:
        return web.json_response({"error": "missing required fields"}, status=400)
    from src.services.bot_publisher import publish_profile

    try:
        result = await publish_profile(bot_id, owner_id, template, employees)
    except FileNotFoundError:
        return web.json_response({"error": "template nije pronađen"}, status=404)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=400)
    if result.get("code") == 400:
        return web.json_response(result, status=400)
    return web.json_response(result)


@routes.get("/api/profile")
@require_auth
async def profile_route(request: web.Request) -> web.Response:
    bot_id = request.query.get("bot_id")
    if not bot_id:
        return web.json_response({"error": "bot_id required"}, status=400)
    from src.services.bot_publisher import get_profile

    try:
        result = await get_profile(bot_id)
    except Exception as e:
        return web.json_response({"error": str(e)}, status=400)
    return web.json_response(result)
