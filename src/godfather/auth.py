from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
from functools import wraps
from typing import Any

from aiohttp import web


def _get_master_key() -> str:
    return os.environ.get("BOT_MASTER_KEY", "")


def _sign(data: str, key: str) -> str:
    return hmac.new(key.encode(), data.encode(), hashlib.sha256).hexdigest()


def create_session_cookie(response: web.Response, master_key: str) -> None:
    payload = json.dumps({"t": int(time.time()) + 2592000})
    sig = _sign(payload, master_key)
    cookie_val = f"{payload}.{sig}"
    response.set_cookie(
        "godfather_sid",
        cookie_val,
        max_age=2592000,
        httponly=True,
        samesite="Lax",
        path="/",
    )


def clear_session_cookie(response: web.Response) -> None:
    response.del_cookie("godfather_sid", path="/")


def verify_session_cookie(request: web.Request) -> bool:
    raw = request.cookies.get("godfather_sid", "")
    if not raw or "." not in raw:
        return False
    payload, sig = raw.rsplit(".", 1)
    master_key = _get_master_key()
    expected = _sign(payload, master_key)
    if not hmac.compare_digest(sig, expected):
        import logging
        logging.getLogger(__name__).warning(f"Cookie HMAC mismatch: raw={raw[:50]}..., expected={expected[:10]}..., got={sig[:10]}...")
        return False
    try:
        data = json.loads(payload)
        if isinstance(data, dict) and data.get("t", 0) > time.time():
            return True
    except (json.JSONDecodeError, TypeError):
        pass
    return False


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


def require_web_session(f):
    @wraps(f)
    async def wrapper(request: web.Request, *args: Any, **kwargs: Any) -> web.Response:
        if not verify_session_cookie(request):
            raise web.HTTPFound("/login")
        return await f(request, *args, **kwargs)

    return wrapper


def require_dashboard_auth(f):
    """Auth for SSE endpoint - accepts API key in header or query param.

    (debt-sweep Task 7b: izdvojeno iz web_ui.py — kućno size pravilo ≤400;
    potpis/telo NEPROMIJENJEN, behavior-preserving. U auth.py doselo jer su
    sve zavisnosti (_get_master_key, hmac, wraps, web) već ovde.)
    """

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
