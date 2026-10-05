from __future__ import annotations

import asyncio
import hmac
import json
import logging
import time
from datetime import datetime, timezone
from functools import wraps

import aiohttp_jinja2
from aiohttp import web
from sqlalchemy import text

from src.database import get_sessionmaker
from src.godfather.auth import (
    _get_master_key,
    clear_session_cookie,
    create_session_cookie,
    require_web_session,
)
from src.godfather.feature_requests import (
    get_all_features,
    get_cross_category_analytics,
    mark_all_features_implemented,
    mark_feature_implemented,
)
from src.godfather.services import (
    get_all_fathers,
    get_dashboard_data,
    get_father_with_report,
    get_template_list,
)
from src.godfather.services_reports import toggle_father_status
from src.godfather.services_templates import propagate_template
from src.services.bot_cloner import clone_request, plan_clone_request

logger = logging.getLogger(__name__)


@require_web_session
async def health_check(request: web.Request) -> web.Response:
    db_cfg = request.app["db_cfg"]
    try:
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            await session.execute(text("SELECT 1"))
        return web.json_response({"status": "ok", "db": True})
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return web.json_response({"status": "degraded", "db": False}, status=503)


async def root_redirect(request: web.Request) -> web.Response:
    raise web.HTTPFound("/dashboard")


@aiohttp_jinja2.template("login.html")
async def login_get(request: web.Request) -> dict:
    error = request.query.get("error", "")
    return {"error": error}


async def login_post(request: web.Request) -> web.Response:
    data = await request.post()
    key = data.get("key", "")
    master = _get_master_key()
    if key != master:
        resp = web.HTTPFound("/login?error=1")
        clear_session_cookie(resp)
        raise resp

    resp = web.HTTPFound("/dashboard")
    create_session_cookie(resp, _get_master_key())
    raise resp


@require_web_session
async def logout(request: web.Request) -> web.Response:
    resp = web.HTTPFound("/login")
    clear_session_cookie(resp)
    raise resp


@require_web_session
@aiohttp_jinja2.template("dashboard.html")
async def dashboard(request: web.Request) -> dict:
    data = await get_dashboard_data(request.app["db_cfg"])
    return {"data": data}


def require_dashboard_auth(f):
    """Auth for SSE endpoint - accepts API key in header or query param."""
    @wraps(f)
    async def wrapper(request: web.Request, *args, **kwargs):
        # Check X-API-Key header
        api_key = request.headers.get("X-API-Key", "")
        # Check query parameter
        if not api_key:
            api_key = request.query.get("api_key", "")
        master_key = _get_master_key()
        if not api_key or not hmac.compare_digest(api_key, master_key):
            raise web.HTTPUnauthorized(text="Unauthorized")
        return await f(request, *args, **kwargs)
    return wrapper


@require_dashboard_auth
async def dashboard_stream(request: web.Request) -> web.StreamResponse:
    """SSE stream za real-time dashboard podatke."""
    response = web.StreamResponse()
    response.headers["Content-Type"] = "text/event-stream"
    response.headers["Cache-Control"] = "no-cache"
    response.headers["Connection"] = "keep-alive"
    response.headers["Retry-After"] = "5000"
    await response.prepare(request)

    heartbeat_interval = 30
    data_interval = 10

    # Register stream for graceful shutdown
    streams = request.app.setdefault("_dashboard_streams", set())
    streams.add(response)

    try:
        last_data = 0
        last_heartbeat = 0
        while True:
            now = time.time()

            # Send data every data_interval
            if now - last_data >= data_interval:
                try:
                    data = await get_dashboard_data(request.app["db_cfg"])
                    data["timestamp"] = datetime.now(timezone.utc).isoformat()
                    await response.write(f"data: {json.dumps(data)}\n\n".encode())
                except Exception as e:
                    logger.warning("Dashboard stream data error: %s", e)
                    await response.write(f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n".encode())
                last_data = now

            # Send heartbeat to keep connection alive
            if now - last_heartbeat >= heartbeat_interval:
                await response.write(b": ping\n\n")
                last_heartbeat = now

            await asyncio.sleep(1)
    except asyncio.CancelledError:
        pass
    finally:
        streams = request.app.get("_dashboard_streams", set())
        streams.discard(response)
    return response


@require_web_session
@aiohttp_jinja2.template("fathers.html")
async def fathers_list(request: web.Request) -> dict:
    fathers = await get_all_fathers(request.app["db_cfg"])
    return {"fathers": fathers}


@require_web_session
@aiohttp_jinja2.template("father_detail.html")
async def father_detail(request: web.Request) -> dict:
    father_id = request.match_info["father_id"]
    father, report = await get_father_with_report(request.app["db_cfg"], father_id)
    if not father:
        raise web.HTTPNotFound(text=f"Father '{father_id}' not found")
    return {"father": father, "report": report}


@require_web_session
async def father_toggle(request: web.Request) -> web.Response:
    father_id = request.match_info["father_id"]
    result = await toggle_father_status(request.app["db_cfg"], father_id)
    if result["success"]:
        raise web.HTTPFound(f"/father/{father_id}")
    raise web.HTTPNotFound(text=result.get("error", "Unknown error"))


@require_web_session
@aiohttp_jinja2.template("templates.html")
async def templates_list(request: web.Request) -> dict:
    templates = await get_template_list()
    return {"templates": templates}


@require_web_session
async def template_propagate(request: web.Request) -> web.Response:
    name = request.match_info["name"]
    result = await propagate_template(request.app["db_cfg"], name)
    if result["success"]:
        raise web.HTTPFound("/templates")
    raise web.HTTPNotFound(text=result.get("error", "Unknown error"))


@require_web_session
@aiohttp_jinja2.template("features.html")
async def features_list(request: web.Request) -> dict:
    status = request.query.get("status")
    implemented = None
    if status == "pending":
        implemented = False
    elif status == "implemented":
        implemented = True
    features = await get_all_features(request.app["db_cfg"], implemented_filter=implemented)
    cross = await get_cross_category_analytics(request.app["db_cfg"])
    return {"features": features, "cross": cross}


@require_web_session
async def features_mark_all(request: web.Request) -> web.Response:
    await mark_all_features_implemented(request.app["db_cfg"])
    raise web.HTTPFound("/features")


@require_web_session
@aiohttp_jinja2.template("create_bot.html")
async def create_bot_page(request: web.Request) -> dict:
    templates = await get_template_list()
    return {"templates": templates}


@require_web_session
async def create_bot_submit(request: web.Request) -> web.Response:
    form = await request.post()
    from src.services.bot_publisher import create_bot, generate_bot_id

    try:
        owner_id = int(form.get("owner_telegram_id", 0) or 0)
    except (ValueError, TypeError):
        owner_id = 0
    bot_id = (form.get("bot_id") or "").strip()
    if not bot_id:
        bot_id = generate_bot_id(form.get("template", ""))
    try:
        result = await create_bot(
            bot_id,
            form.get("token", ""),
            owner_id,
            form.get("template", ""),
            form.get("hosting", "client"),
            db_cfg=request.app["db_cfg"],
        )
    except Exception as e:
        raise web.HTTPBadRequest(text=f"Greška pri kreiranju bota: {e}")
    if result.get("success"):
        raise web.HTTPFound(f"/profile?bot_id={result.get('bot_id') or bot_id}")
    raise web.HTTPBadRequest(text=result.get("error", "Nepoznata greška"))


@require_web_session
@aiohttp_jinja2.template("publish_profile.html")
async def publish_profile_page(request: web.Request) -> dict:
    templates = await get_template_list()
    return {"templates": templates}


@require_web_session
async def publish_profile_submit(request: web.Request) -> web.Response:
    form = await request.post()
    from src.services.bot_publisher import publish_profile

    try:
        owner_id = int(form.get("owner_telegram_id", 0) or 0)
    except (ValueError, TypeError):
        owner_id = 0
    bot_id = (form.get("bot_id") or "").strip()
    employees: list[dict] = []
    tg_ids = form.getall("telegram_id", [])
    names = form.getall("employee_name", [])
    for tg_id, name in zip(tg_ids, names):
        name = (name or "").strip()
        if not name:
            continue
        try:
            parsed_tg = int(tg_id) if (tg_id or "").strip() else None
        except (ValueError, TypeError):
            parsed_tg = None
        employees.append({"telegram_id": parsed_tg, "name": name})
    try:
        result = await publish_profile(
            bot_id,
            owner_id,
            form.get("template", ""),
            employees,
            db_cfg=request.app["db_cfg"],
        )
    except Exception:
        raise web.HTTPBadRequest(text="Greška pri publikovanju profila.")
    if result.get("success") is False or result.get("code") in (400, 409):
        raise web.HTTPBadRequest(text=result.get("error", "Greška pri publikovanju profila."))
    raise web.HTTPFound(f"/profile?bot_id={bot_id}")


@require_web_session
@aiohttp_jinja2.template("profile_view.html")
async def profile_view(request: web.Request) -> dict:
    from src.services.bot_publisher import get_profile

    bot_id = request.query.get("bot_id", "")
    profile = None
    error = ""
    if bot_id:
        try:
            profile = await get_profile(bot_id, db_cfg=request.app["db_cfg"])
        except Exception as e:
            error = f"Profil nije dostupan: {e}"
    return {"bot_id": bot_id, "profile": profile, "error": error}


@require_web_session
async def feature_implement(request: web.Request) -> web.Response:
    try:
        feature_id = int(request.match_info["feature_id"])
    except (ValueError, TypeError):
        return web.json_response({"success": False, "error": "invalid id"}, status=400)
    result = await mark_feature_implemented(request.app["db_cfg"], feature_id)
    if result["success"]:
        return web.json_response({"success": True})
    return web.json_response(
        {"success": False, "error": result.get("error", "Unknown")}, status=404
    )


routes = [
    web.get("/", root_redirect),
    web.get("/health", health_check),
    web.get("/login", login_get),
    web.post("/login", login_post),
    web.get("/logout", logout),
    web.get("/dashboard", dashboard),
    web.get("/dashboard/stream", dashboard_stream),
    web.get("/fathers", fathers_list),
    web.get("/father/{father_id}", father_detail),
    web.post("/father/{father_id}/toggle", father_toggle),
    web.get("/templates", templates_list),
    web.post("/templates/{name}/propagate", template_propagate),
    web.get("/features", features_list),
    web.post("/features/mark-all", features_mark_all),
    web.post("/features/{feature_id}/implement", feature_implement),
    web.get("/create-bot", create_bot_page),
    web.post("/create-bot", create_bot_submit),
    web.get("/publish-profile", publish_profile_page),
    web.post("/publish-profile", publish_profile_submit),
    web.get("/profile", profile_view),
]


# =============================================================================
# CLONE BOT ROUTES (Session-based, per A23b)
# =============================================================================

def _flag(form: dict, key: str, default: bool = True) -> bool:
    """Parsira checkbox vrednost iz forme."""
    raw = form.get(key)
    if raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, str):
        return raw.lower() not in ("0", "false", "off", "no", "")
    return bool(raw)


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

    source, target = _payload(form)
    if not source or not target:
        raise web.HTTPBadRequest(text="Izvorni i ciljni bot_id su obavezni.")
    if source == target:
        raise web.HTTPBadRequest(text="Izvorni i ciljni bot_id ne mogu biti isti.")

    data, status = await plan_clone_request(db_cfg, dict(form))
    return web.json_response(data, status=status)


@require_web_session
async def clone_bot_submit(request: web.Request) -> web.Response:
    """POST /clone-bot - Izvršava kloniranje."""
    print("DEBUG: clone_bot_submit CALLED")
    form = await request.post()
    print(f"DEBUG clone_bot_submit form keys: {list(form.keys())}")
    import logging
    logger = logging.getLogger(__name__)
    form_dict = dict(form)
    print(f"DEBUG clone_bot_submit form keys: {list(form_dict.keys())}")
    for k, v in form_dict.items():
        print(f"  form[{k!r}] = {v!r}")
    logger.warning(f"clone_bot_submit form keys: {list(form_dict.keys())}")
    for k, v in form_dict.items():
        logger.warning(f"  form[{k!r}] = {v!r}")
    db_cfg = request.app["db_cfg"]

    source, target = _payload(form)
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

    import json
    progress = {k: json.loads(v) if v.startswith('{') or v.startswith('[') else v
                for k, v in data.items()}

    return web.json_response(progress)


def _payload(form: dict) -> tuple[str, str]:
    return (
        str(form.get("source_bot_id") or "").strip(),
        str(form.get("target_bot_id") or "").strip(),
    )


routes.extend([
    web.get("/clone-bot", clone_bot_page),
    web.post("/clone-bot/plan", clone_plan_submit),
    web.post("/clone-bot", clone_bot_submit),
    web.get("/api/clone-bot/{clone_id}/progress", clone_progress),
])
