"""REST API za upravljanje child botovima."""

from __future__ import annotations

import hmac
import logging
from functools import wraps

from aiohttp import web
from sqlalchemy import text

from src.database import get_sessionmaker
from src.godfather.auth import _get_master_key
from src.services.bot_publisher import create_bot

logger = logging.getLogger(__name__)


def require_api_key(f):
    """Auth for REST API - accepts API key in header or query param."""
    @wraps(f)
    async def wrapper(request: web.Request, *args, **kwargs):
        api_key = request.headers.get("X-API-Key", "")
        if not api_key:
            api_key = request.query.get("api_key", "")
        master_key = _get_master_key()
        if not api_key or not hmac.compare_digest(api_key, master_key):
            raise web.HTTPUnauthorized(text="Unauthorized")
        return await f(request, *args, **kwargs)
    return wrapper


@require_api_key
async def api_create_bot(request: web.Request) -> web.Response:
    """POST /api/bot - Kreiraj novog child bota.

    JSON body:
    {
        "bot_id": "opcioni",
        "token": "bot_token_from_botfather",
        "owner_id": 123456789,
        "template": "frizer",
        "hosting": "client"  // opcioni, default "client"
    }
    """
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"success": False, "error": "Invalid JSON"}, status=400)

    bot_id = (data.get("bot_id") or "").strip()
    token = (data.get("token") or "").strip()
    try:
        owner_id = int(data.get("owner_id", 0) or 0)
    except (ValueError, TypeError):
        return web.json_response({"success": False, "error": "owner_id mora biti broj"}, status=400)
    template = (data.get("template") or "").strip()
    hosting = (data.get("hosting") or "client").strip()

    if not token:
        return web.json_response({"success": False, "error": "token je obavezan"}, status=400)
    if not template:
        return web.json_response({"success": False, "error": "template je obavezan"}, status=400)
    if owner_id <= 0:
        return web.json_response({"success": False, "error": "owner_id mora biti > 0"}, status=400)

    try:
        result = await create_bot(
            bot_id=bot_id or None,
            token=token,
            owner_id=owner_id,
            template=template,
            hosting=hosting,
            db_cfg=request.app["db_cfg"],
        )
    except Exception as e:
        logger.exception("create_bot exception")
        return web.json_response({"success": False, "error": str(e)}, status=500)

    if result.get("success"):
        return web.json_response(result, status=201)
    return web.json_response(result, status=result.get("code", 400))


@require_api_key
async def api_list_bots(request: web.Request) -> web.Response:
    """GET /api/bots - Lista svih child botova sa statusima."""
    db_cfg = request.app["db_cfg"]
    sm = get_sessionmaker(db_cfg)

    try:
        async with sm() as session:
            fathers_result = await session.execute(text(
                'SELECT father_id, schema_name, port, status, child_bot_count '
                'FROM godfather.father_registry WHERE is_active = true'
            ))
            fathers = {row.father_id: row for row in fathers_result}

            all_bots = []
            for father_id, father in fathers.items():
                try:
                    bots_result = await session.execute(text(
                        f'SELECT bot_id, token_encrypted, owner_telegram_id, template, '
                        f'status, is_active, created_at, updated_at, father_id '
                        f'FROM "{father.schema_name}".bot_registry'
                    ))
                    for row in bots_result:
                        all_bots.append({
                            "bot_id": row.bot_id,
                            "template": row.template,
                            "owner_telegram_id": row.owner_telegram_id,
                            "status": row.status,
                            "is_active": row.is_active,
                            "father_id": father.father_id,
                            "father_schema": father.schema_name,
                            "father_port": father.port,
                            "created_at": row.created_at.isoformat() if row.created_at else None,
                            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
                        })
                except Exception as e:
                    logger.warning("Failed to query bots from %s: %s", father.schema_name, e)

            return web.json_response({
                "success": True,
                "total": len(all_bots),
                "bots": all_bots,
            })
    except Exception as e:
        logger.exception("api_list_bots exception")
        return web.json_response({"success": False, "error": str(e)}, status=500)


@require_api_key
async def api_get_bot(request: web.Request) -> web.Response:
    """GET /api/bots/{bot_id} - Detalji konkretnog bota."""
    bot_id = request.match_info["bot_id"]
    db_cfg = request.app["db_cfg"]
    sm = get_sessionmaker(db_cfg)

    try:
        async with sm() as session:
            fathers_result = await session.execute(text(
                'SELECT father_id, schema_name, port FROM godfather.father_registry WHERE is_active = true'
            ))
            fathers = {row.father_id: row for row in fathers_result}

            bot_data = None
            for father_id, father in fathers.items():
                try:
                    result = await session.execute(text(
                        f'SELECT bot_id, token_encrypted, owner_telegram_id, template, '
                        f'status, is_active, created_at, updated_at, father_id '
                        f'FROM "{father.schema_name}".bot_registry '
                        f'WHERE bot_id = :bid'
                    ), {"bid": bot_id})
                    row = result.first()
                    if row:
                        bot_data = {
                            "bot_id": row.bot_id,
                            "template": row.template,
                            "owner_telegram_id": row.owner_telegram_id,
                            "status": row.status,
                            "is_active": row.is_active,
                            "father_id": father.father_id,
                            "father_schema": father.schema_name,
                            "father_port": father.port,
                            "created_at": row.created_at.isoformat() if row.created_at else None,
                            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
                        }
                        break
                except Exception as e:
                    logger.warning("Failed to query bot %s from %s: %s", bot_id, father.schema_name, e)

            if not bot_data:
                return web.json_response({"success": False, "error": "Bot not found"}, status=404)

            try:
                from src.services.bot_publisher import get_profile
                profile = await get_profile(bot_id, db_cfg=request.app["db_cfg"])
                bot_data["profile"] = profile
            except Exception as e:
                logger.warning("Failed to get profile for %s: %s", bot_id, e)
                bot_data["profile"] = None

            return web.json_response({"success": True, "bot": bot_data})
    except Exception as e:
        logger.exception("api_get_bot exception")
        return web.json_response({"success": False, "error": str(e)}, status=500)


@require_api_key
async def api_bot_health(request: web.Request) -> web.Response:
    """GET /api/bots/{bot_id}/health - Health check child bota."""
    bot_id = request.match_info["bot_id"]
    db_cfg = request.app["db_cfg"]
    sm = get_sessionmaker(db_cfg)

    try:
        async with sm() as session:
            fathers_result = await session.execute(text(
                'SELECT father_id, schema_name, port FROM godfather.father_registry WHERE is_active = true'
            ))
            fathers = {row.father_id: row for row in fathers_result}

            father_url = None
            for father_id, father in fathers.items():
                try:
                    result = await session.execute(text(
                        f'SELECT 1 FROM "{father.schema_name}".bot_registry WHERE bot_id = :bid'
                    ), {"bid": bot_id})
                    if result.first():
                        father_url = f"http://127.0.0.1:{father.port}"
                        break
                except Exception:
                    continue

            if not father_url:
                return web.json_response({"success": False, "error": "Bot not found"}, status=404)

            import aiohttp
            async with aiohttp.ClientSession() as http_session:
                try:
                    async with http_session.get(f"{father_url}/health", timeout=aiohttp.ClientTimeout(total=5)) as resp:
                        healthy = resp.status == 200
                        return web.json_response({
                            "success": True,
                            "bot_id": bot_id,
                            "healthy": healthy,
                            "father_url": father_url,
                        })
                except Exception as e:
                    return web.json_response({
                        "success": True,
                        "bot_id": bot_id,
                        "healthy": False,
                        "error": str(e),
                    })
    except Exception as e:
        logger.exception("api_bot_health exception")
        return web.json_response({"success": False, "error": str(e)}, status=500)


@require_api_key
async def api_restart_bot(request: web.Request) -> web.Response:
    """POST /api/bots/{bot_id}/restart - Restart child bota (šalje shutdown signal)."""
    bot_id = request.match_info["bot_id"]
    db_cfg = request.app["db_cfg"]
    sm = get_sessionmaker(db_cfg)

    try:
        async with sm() as session:
            fathers_result = await session.execute(text(
                'SELECT father_id, schema_name, port FROM godfather.father_registry WHERE is_active = true'
            ))
            fathers = {row.father_id: row for row in fathers_result}

            father_url = None
            for father_id, father in fathers.items():
                try:
                    result = await session.execute(text(
                        f'SELECT 1 FROM "{father.schema_name}".bot_registry WHERE bot_id = :bid'
                    ), {"bid": bot_id})
                    if result.first():
                        father_url = f"http://127.0.0.1:{father.port}"
                        break
                except Exception:
                    continue

            if not father_url:
                return web.json_response({"success": False, "error": "Bot not found"}, status=404)

            import aiohttp
            async with aiohttp.ClientSession() as http_session:
                try:
                    async with http_session.post(
                        f"{father_url}/shutdown",
                        json={"bot_id": bot_id},
                        timeout=aiohttp.ClientTimeout(total=10)
                    ) as resp:
                        if resp.status == 200:
                            return web.json_response({
                                "success": True,
                                "bot_id": bot_id,
                                "message": "Shutdown signal sent",
                            })
                        return web.json_response({
                            "success": False,
                            "error": f"Father returned {resp.status}",
                        }, status=resp.status)
                except Exception as e:
                    return web.json_response({
                        "success": False,
                        "error": str(e),
                    }, status=500)
    except Exception as e:
        logger.exception("api_restart_bot exception")
        return web.json_response({"success": False, "error": str(e)}, status=500)


@require_api_key
async def api_deactivate_bot(request: web.Request) -> web.Response:
    """DELETE /api/bots/{bot_id} - Deaktiviraj bota (ne briše iz baze, samo menja status)."""
    bot_id = request.match_info["bot_id"]
    db_cfg = request.app["db_cfg"]
    sm = get_sessionmaker(db_cfg)

    try:
        async with sm() as session:
            fathers_result = await session.execute(text(
                'SELECT father_id, schema_name FROM godfather.father_registry WHERE is_active = true'
            ))
            fathers = {row.father_id: row for row in fathers_result}

            updated = False
            for father_id, father in fathers.items():
                try:
                    result = await session.execute(text(
                        f'UPDATE "{father.schema_name}".bot_registry '
                        f'SET status = \'deactivated\', is_active = false, updated_at = NOW() '
                        f'WHERE bot_id = :bid AND status != \'deactivated\''
                    ), {"bid": bot_id})
                    if result.rowcount > 0:
                        updated = True
                        await session.commit()
                        break
                except Exception:
                    continue

            if not updated:
                return web.json_response({"success": False, "error": "Bot not found or already deactivated"}, status=404)

            return web.json_response({
                "success": True,
                "bot_id": bot_id,
                "message": "Bot deactivated",
            })
    except Exception as e:
        logger.exception("api_deactivate_bot exception")
        return web.json_response({"success": False, "error": str(e)}, status=500)


# Route registration
api_bot_routes = [
    web.post("/api/bot", api_create_bot),
    web.get("/api/bots", api_list_bots),
    web.get("/api/bots/{bot_id}", api_get_bot),
    web.get("/api/bots/{bot_id}/health", api_bot_health),
    web.post("/api/bots/{bot_id}/restart", api_restart_bot),
    web.delete("/api/bots/{bot_id}", api_deactivate_bot),
]
