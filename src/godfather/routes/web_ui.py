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
from src.godfather.services import (
    get_all_fathers,
    get_all_features,
    get_dashboard_data,
    get_father_with_report,
    get_template_detail,
    get_template_list,
    mark_all_features_implemented,
    mark_feature_implemented,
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
    return {"features": features}


@require_web_session
async def features_mark_all(request: web.Request) -> web.Response:
    result = await mark_all_features_implemented(request.app["db_cfg"])
    raise web.HTTPFound("/features")


@require_web_session
async def feature_implement(request: web.Request) -> web.Response:
    try:
        feature_id = int(request.match_info["feature_id"])
    except (ValueError, TypeError):
        return web.json_response({"success": False, "error": "invalid id"}, status=400)
    result = await mark_feature_implemented(request.app["db_cfg"], feature_id)
    if result["success"]:
        return web.json_response({"success": True})
    return web.json_response({"success": False, "error": result.get("error", "Unknown")}, status=404)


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
]