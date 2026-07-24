from __future__ import annotations

import hmac
import os
from functools import wraps
from typing import Any

from aiohttp import web


def _get_master_key() -> str:
    return os.environ.get("BOT_MASTER_KEY", "")


def require_auth(f):
    @wraps(f)
    async def wrapper(request: web.Request, *args: Any, **kwargs: Any) -> web.Response:
        api_key = request.headers.get("X-API-Key", "")
        if not api_key:
            return web.json_response({"error": "unauthorized"}, status=401)
        master_key = _get_master_key()
        if not hmac.compare_digest(api_key, master_key):
            return web.json_response({"error": "unauthorized"}, status=401)
        return await f(request, *args, **kwargs)

    return wrapper
