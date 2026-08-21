from __future__ import annotations

import logging

import aiohttp_jinja2
from aiohttp import web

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
    propagate_template,
    toggle_father_status,
)

logger = logging.getLogger(__name__)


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
    web.get("/login", login_get),
    web.post("/login", login_post),
    web.get("/logout", logout),
    web.get("/dashboard", dashboard),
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
