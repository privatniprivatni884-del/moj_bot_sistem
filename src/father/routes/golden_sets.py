"""Golden-set API routes (SI-6 §11)."""
from __future__ import annotations

from aiohttp import web

from src.father.selfimprove.golden_set_metadata import (
    create_golden_set_version,
    deprecate_golden_set_version,
    get_golden_set_metadata,
    get_golden_set_versions,
    list_golden_set_metadata,
    update_golden_set_metadata,
)

__all__ = [
    "golden_sets_list_handler", "golden_sets_create_handler",
    "golden_set_versions_handler", "golden_set_version_handler",
    "golden_set_update_handler", "golden_set_deprecate_handler",
]


def _cfg(request):
    return request.app.get("db_cfg")


async def golden_sets_list_handler(request: web.Request) -> web.Response:
    """List all golden set metadata entries."""
    try:
        name = request.query.get("name")
        active_only = request.query.get("active_only", "true").lower() == "true"
        items = await list_golden_set_metadata(
            _cfg(request), name=name, active_only=active_only
        )
        return web.json_response({
            "status": "ok",
            "golden_sets": [{
                "id": g.id, "name": g.name, "version": g.version,
                "description": g.description, "tags": g.tags,
                "author": g.author, "is_active": g.is_active,
                "deprecated_at": g.deprecated_at.isoformat() if g.deprecated_at else None,
                "created_at": g.created_at.isoformat() if g.created_at else None,
            } for g in items]
        })
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def golden_sets_create_handler(request: web.Request) -> web.Response:
    """Create a new golden set version."""
    try:
        data = await request.json()
        name = data.get("name")
        version = data.get("version")
        description = data.get("description")
        tags = data.get("tags")
        author = data.get("author", "human")

        if not name or not version:
            return web.json_response({"status": "error", "error": "name and version are required"}, status=400)

        obj = await create_golden_set_version(
            _cfg(request), name, version, description, tags, author
        )
        return web.json_response({
            "status": "ok",
            "golden_set": {
                "id": obj.id, "name": obj.name, "version": obj.version,
                "description": obj.description, "tags": obj.tags,
                "author": obj.author, "is_active": obj.is_active,
            }
        })
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def golden_set_versions_handler(request: web.Request) -> web.Response:
    """List all versions for a golden set name."""
    try:
        name = request.match_info["name"]
        items = await get_golden_set_versions(_cfg(request), name)
        return web.json_response({
            "status": "ok",
            "name": name,
            "versions": [{
                "id": g.id, "version": g.version,
                "description": g.description, "tags": g.tags,
                "author": g.author, "is_active": g.is_active,
                "deprecated_at": g.deprecated_at.isoformat() if g.deprecated_at else None,
                "created_at": g.created_at.isoformat() if g.created_at else None,
            } for g in items]
        })
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def golden_set_version_handler(request: web.Request) -> web.Response:
    """Get a specific golden set version."""
    try:
        name = request.match_info["name"]
        version = request.match_info["version"]
        obj = await get_golden_set_metadata(_cfg(request), name, version)
        if obj is None:
            return web.json_response({"status": "error", "error": "not found"}, status=404)
        return web.json_response({
            "status": "ok",
            "golden_set": {
                "id": obj.id, "name": obj.name, "version": obj.version,
                "description": obj.description, "tags": obj.tags,
                "author": obj.author, "is_active": obj.is_active,
                "deprecated_at": obj.deprecated_at.isoformat() if obj.deprecated_at else None,
                "created_at": obj.created_at.isoformat() if obj.created_at else None,
            }
        })
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def golden_set_update_handler(request: web.Request) -> web.Response:
    """Update golden set metadata."""
    try:
        name = request.match_info["name"]
        version = request.match_info["version"]
        data = await request.json()
        obj = await update_golden_set_metadata(
            _cfg(request), name, version,
            description=data.get("description"),
            tags=data.get("tags"),
            is_active=data.get("is_active"),
        )
        if obj is None:
            return web.json_response({"status": "error", "error": "not found"}, status=404)
        return web.json_response({
            "status": "ok",
            "golden_set": {
                "id": obj.id, "name": obj.name, "version": obj.version,
                "description": obj.description, "tags": obj.tags,
                "author": obj.author, "is_active": obj.is_active,
                "deprecated_at": obj.deprecated_at.isoformat() if obj.deprecated_at else None,
            }
        })
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def golden_set_deprecate_handler(request: web.Request) -> web.Response:
    """Deprecate a golden set version."""
    try:
        name = request.match_info["name"]
        version = request.match_info["version"]
        obj = await deprecate_golden_set_version(_cfg(request), name, version)
        if obj is None:
            return web.json_response({"status": "error", "error": "not found"}, status=404)
        return web.json_response({
            "status": "ok",
            "golden_set": {
                "id": obj.id, "name": obj.name, "version": obj.version,
                "is_active": obj.is_active,
                "deprecated_at": obj.deprecated_at.isoformat() if obj.deprecated_at else None,
            }
        })
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
    except ValueError as e:
        return web.json_response({"status": "error", "error": str(e)}, status=400)
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
