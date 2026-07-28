from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp_jinja2
import jinja2
import pytest
from aiohttp import web


@pytest.fixture(autouse=True)
def _set_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", "test-key")


@pytest.fixture
def app_with_jinja():
    app = web.Application()
    aiohttp_jinja2.setup(
        app,
        loader=jinja2.FileSystemLoader("src/godfather/templates"),
    )
    return app


class TestLoginRoute:
    async def test_get_login_returns_form(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        resp = await client.get("/login")
        assert resp.status == 200
        text = await resp.text()
        assert "Prijavi se" in text

    async def test_post_login_valid_key_sets_cookie(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        resp = await client.post("/login", data={"key": "test-key"}, allow_redirects=False)
        assert resp.status == 302
        assert "godfather_sid" in resp.headers.get("Set-Cookie", "")
        assert resp.headers.get("Location") == "/dashboard"

    async def test_post_login_invalid_key_shows_error(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        resp = await client.post("/login", data={"key": "wrong"}, allow_redirects=False)
        assert resp.status == 302
        assert "/login?error=1" in resp.headers.get("Location", "")


class TestAuthGuard:
    async def test_dashboard_redirects_to_login_when_not_auth(self, aiohttp_client):
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)
        resp = await client.get("/dashboard", allow_redirects=False)
        assert resp.status == 302
        assert "/login" in resp.headers.get("Location", "")

    async def test_logout_clears_cookie_and_redirects(self, aiohttp_client):
        from src.godfather.auth import create_session_cookie
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)
        login_resp = await client.post("/login", data={"key": "test-key"}, allow_redirects=False)
        cookies = login_resp.cookies
        resp = await client.get("/logout", cookies=cookies, allow_redirects=False)
        assert resp.status == 302
        assert "/login" in resp.headers.get("Location", "")


class TestRootRedirect:
    async def test_root_redirects_to_dashboard(self, aiohttp_client):
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)
        resp = await client.get("/", allow_redirects=False)
        assert resp.status == 302
        assert resp.headers.get("Location") == "/dashboard"


class TestFeatureImplement:
    async def test_requires_auth(self, aiohttp_client):
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)
        resp = await client.post("/features/1/implement", allow_redirects=False)
        assert resp.status == 302
        assert "/login" in resp.headers.get("Location", "")

    async def test_marks_implemented_with_valid_session(self, aiohttp_client):
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app["db_cfg"] = MagicMock()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)
        login_resp = await client.post("/login", data={"key": "test-key"}, allow_redirects=False)
        cookies = login_resp.cookies

        with patch("src.godfather.routes.web_ui.mark_feature_implemented",
                   AsyncMock(return_value={"success": True, "feature_id": 1, "is_implemented": True})):
            resp = await client.post("/features/1/implement", cookies=cookies)
            assert resp.status == 200
            data = await resp.json()
            assert data["success"] is True