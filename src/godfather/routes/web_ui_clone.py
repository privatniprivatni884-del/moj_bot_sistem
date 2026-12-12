"""Clone-bot web rute (session-based, A23b).

Izdvojeno iz `src/godfather/routes/web_ui.py` da taj fajl ostane ispod limita
od 400 linija (kućni red). Rute se sklapaju u `clone_routes`, a `web_ui.py` ih
dodaje na svoju listu.
"""

from __future__ import annotations

import json

import aiohttp_jinja2
from aiohttp import web

from src.godfather.auth import require_web_session
from src.godfather.services import get_template_list
from src.services.bot_cloner import clone_request, plan_clone_request


@require_web_session
@aiohttp_jinja2.template("bot_clone.html")
async def clone_bot_page(request: web.Request) -> dict:
    """Prikazuje formu za kloniranje bota sa izborom izvora."""
    from src.services.bot_cloner import list_clone_sources

    sources = await list_clone_sources(request.app["db_cfg"])
    templates = await get_template_list()
    return {"sources": sources, "templates": templates}


@require_web_session
async def clone_plan_submit(request: web.Request) -> web.Response:
    """POST /clone-bot/plan - Generiše plan kloniranja."""
    form = await request.post()
    db_cfg = request.app["db_cfg"]

    source, target = _payload(dict(form))
    if not source or not target:
        raise web.HTTPBadRequest(text="Izvorni i ciljni bot_id su obavezni.")
    if source == target:
        raise web.HTTPBadRequest(text="Izvorni i ciljni bot_id ne mogu biti isti.")

    data, status = await plan_clone_request(db_cfg, dict(form))
    return web.json_response(data, status=status)


@require_web_session
async def clone_bot_submit(request: web.Request) -> web.Response:
    """POST /clone-bot - Izvršava kloniranje."""
    form = await request.post()
    db_cfg = request.app["db_cfg"]

    source, target = _payload(dict(form))
    bot_token = str(form.get("bot_token") or "")
    plan_token = str(form.get("plan_token") or "")
    if not bot_token:
        raise web.HTTPBadRequest(text="bot_token je obavezan.")
    if not plan_token:
        raise web.HTTPBadRequest(text="plan_token je obavezan.")

    result, status = await clone_request(db_cfg, dict(form))
    return web.json_response(result, status=status)


async def clone_progress(request: web.Request) -> web.Response:
    """GET /api/clone-bot/{clone_id}/progress - Get clone progress."""
    clone_id = request.match_info["clone_id"]

    # Get Redis client
    try:
        import redis.asyncio as redis

        redis_client = redis.from_url("redis://localhost:6379/0", decode_responses=True)
    except Exception:
        return web.json_response({"error": "progress tracking unavailable"}, status=503)

    data = await redis_client.hgetall(f"clone:progress:{clone_id}")
    if not data:
        return web.json_response({"error": "clone not found"}, status=404)

    progress = {
        k: json.loads(v) if v.startswith("{") or v.startswith("[") else v
        for k, v in data.items()
    }

    return web.json_response(progress)


def _payload(form: dict) -> tuple[str, str]:
    return (
        str(form.get("source_bot_id") or "").strip(),
        str(form.get("target_bot_id") or "").strip(),
    )


clone_routes = [
    web.get("/clone-bot", clone_bot_page),
    web.post("/clone-bot/plan", clone_plan_submit),
    web.post("/clone-bot", clone_bot_submit),
    web.get("/api/clone-bot/{clone_id}/progress", clone_progress),
]
