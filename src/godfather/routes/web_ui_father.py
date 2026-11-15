"""Father UI routes: kreiranje i pregledi father botova."""

from __future__ import annotations

import logging

from aiohttp import web
from aiohttp_jinja2 import template
from sqlalchemy import text

from src.database import get_sessionmaker
from src.godfather.auth import require_web_session
from src.godfather.orchestrator.spawn import spawn_father

logger = logging.getLogger(__name__)


@require_web_session
@template("create_father.html")
async def create_father_page(request: web.Request) -> dict:
    return {}


@require_web_session
async def create_father_submit(request: web.Request) -> web.Response:
    form = await request.post()

    father_id = (form.get("father_id") or "").strip()
    if not father_id:
        raise web.HTTPBadRequest(text="Father ID je obavezan")

    name = (form.get("name") or "").strip()
    try:
        port = int(form.get("port", 8001) or 8001)
    except (ValueError, TypeError):
        raise web.HTTPBadRequest(text="Port mora biti broj")

    schema_name = (form.get("schema_name") or "").strip()
    if not schema_name:
        schema_name = father_id
    # DB schema names must be alphanumeric + underscore only (no hyphens)
    schema_name = schema_name.replace("-", "_")

    managed_by = form.get("managed_by", "orchestrator")
    if managed_by not in ("orchestrator", "static"):
        raise web.HTTPBadRequest(text="managed_by mora biti 'orchestrator' ili 'static'")

    db_cfg = request.app["db_cfg"]

    try:
        await spawn_father(
            db_cfg,
            father_id=father_id,
            schema_name=schema_name,
            port=port,
        )
        # Update name and managed_by if provided
        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            await session.execute(
                text(
                    "UPDATE godfather.father_registry "
                    "SET name = :name, managed_by = :managed "
                    "WHERE father_id = :fid"
                ),
                {"name": name, "managed": managed_by, "fid": father_id},
            )
            await session.commit()
    except Exception as e:
        logger.exception("create_father exception")
        raise web.HTTPBadRequest(text=f"Greška pri kreiranju father bota: {e}")

    raise web.HTTPFound(f"/father/{father_id}")


father_ui_routes = [
    web.get("/create-father", create_father_page),
    web.post("/create-father", create_father_submit),
]
