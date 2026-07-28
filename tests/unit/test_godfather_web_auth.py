from __future__ import annotations

from unittest.mock import patch

import pytest
from aiohttp import web

from src.godfather.auth import create_session_cookie, verify_session_cookie
from src.godfather.auth import require_web_session


@pytest.fixture(autouse=True)
def _set_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", "test-secret-key")


class TestSessionCookie:
    async def test_create_and_verify_session(self, aiohttp_client):
        app = web.Application()

        async def set_cookie(request):
            resp = web.Response(text="ok")
            create_session_cookie(resp, "test-secret-key")
            return resp

        async def check_cookie(request):
            valid = verify_session_cookie(request)
            return web.json_response({"valid": valid})

        app.router.add_get("/set", set_cookie)
        app.router.add_get("/check", check_cookie)

        client = await aiohttp_client(app)
        set_resp = await client.get("/set")
        cookie_val = set_resp.headers.get("Set-Cookie", "")
        assert "godfather_sid" in cookie_val
        assert "Max-Age=2592000" in cookie_val

        check_resp = await client.get(
            "/check",
            cookies={"godfather_sid": set_resp.cookies["godfather_sid"].value},
        )
        data = await check_resp.json()
        assert data["valid"] is True

    async def test_invalid_cookie_returns_false(self, aiohttp_client):
        app = web.Application()

        async def check_cookie(request):
            valid = verify_session_cookie(request)
            return web.json_response({"valid": valid})

        app.router.add_get("/check", check_cookie)
        client = await aiohttp_client(app)
        resp = await client.get("/check", cookies={"godfather_sid": "fake"})
        data = await resp.json()
        assert data["valid"] is False


class TestRequireWebSession:
    async def test_redirects_to_login_when_no_cookie(self, aiohttp_client):
        app = web.Application()

        @require_web_session
        async def protected(request):
            return web.Response(text="protected")

        app.router.add_get("/protected", protected)
        client = await aiohttp_client(app)
        resp = await client.get("/protected", allow_redirects=False)
        assert resp.status == 302
        assert "/login" in resp.headers.get("Location", "")

    async def test_allows_access_with_valid_cookie(self, aiohttp_client):
        app = web.Application()

        @require_web_session
        async def protected(request):
            return web.Response(text="protected")

        async def set_and_access(request):
            resp = web.Response(text="protected")
            create_session_cookie(resp, "test-secret-key")
            return resp

        app.router.add_get("/protected", protected)
        app.router.add_get("/login-set", set_and_access)

        client = await aiohttp_client(app)
        login_resp = await client.get("/login-set")
        resp = await client.get(
            "/protected", cookies=login_resp.cookies
        )
        assert resp.status == 200
        text = await resp.text()
        assert text == "protected"
