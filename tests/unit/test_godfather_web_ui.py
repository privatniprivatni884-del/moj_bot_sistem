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

        with patch(
            "src.godfather.routes.web_ui.mark_feature_implemented",
            AsyncMock(return_value={"success": True, "feature_id": 1, "is_implemented": True}),
        ):
            resp = await client.post("/features/1/implement", cookies=cookies)
            assert resp.status == 200
            data = await resp.json()
            assert data["success"] is True


async def _login_cookies(client) -> dict:
    resp = await client.post("/login", data={"key": "test-key"}, allow_redirects=False)
    return resp.cookies


class TestCreateBotPage:
    async def test_requires_auth(self, aiohttp_client):
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)
        resp = await client.get("/create-bot", allow_redirects=False)
        assert resp.status == 302
        assert "/login" in resp.headers.get("Location", "")

    async def test_renders_form_with_template_dropdown(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)
        resp = await client.get("/create-bot", cookies=cookies)
        assert resp.status == 200
        text = await resp.text()
        assert 'action="/create-bot"' in text
        assert 'name="template"' in text
        assert 'name="bot_id"' in text
        assert 'name="owner_telegram_id"' in text
        assert 'name="token"' in text
        assert 'name="hosting"' in text
        assert "frizer" in text


class TestCreateBotSubmit:
    async def test_calls_create_bot_and_redirects(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja["db_cfg"] = MagicMock()
        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)

        with patch(
            "src.services.bot_publisher.create_bot",
            AsyncMock(return_value={"success": True, "bot_id": "frizer-abc", "hosting": "client"}),
        ) as mock_create:
            resp = await client.post(
                "/create-bot",
                data={
                    "bot_id": "",
                    "token": "tok123",
                    "owner_telegram_id": "42",
                    "template": "frizer",
                    "hosting": "client",
                },
                cookies=cookies,
                allow_redirects=False,
            )
        assert resp.status == 302
        assert resp.headers.get("Location") == "/profile?bot_id=frizer-abc"
        mock_create.assert_awaited_once()

    async def test_submit_generates_bot_id_when_empty(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja["db_cfg"] = MagicMock()
        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)

        with (
            patch("src.services.bot_publisher.create_bot", AsyncMock(return_value={"success": True})) as mock_create,
            patch("src.services.bot_publisher.generate_bot_id", return_value="gen-123") as mock_gen,
        ):
            resp = await client.post(
                "/create-bot",
                data={
                    "bot_id": "",
                    "token": "tok",
                    "owner_telegram_id": "42",
                    "template": "frizer",
                    "hosting": "client",
                },
                cookies=cookies,
                allow_redirects=False,
            )
        assert resp.status == 302
        assert resp.headers.get("Location") == "/profile?bot_id=gen-123"
        mock_gen.assert_called_once()
        mock_create.assert_awaited_once()
        bot_id_arg = mock_create.await_args.args[0]
        assert bot_id_arg == "gen-123"

    async def test_submit_returns_400_on_service_error(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja["db_cfg"] = MagicMock()
        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)

        with patch(
            "src.services.bot_publisher.create_bot",
            AsyncMock(return_value={"success": False, "error": "bot_id već postoji", "code": 409}),
        ):
            resp = await client.post(
                "/create-bot",
                data={
                    "bot_id": "dup",
                    "token": "tok",
                    "owner_telegram_id": "42",
                    "template": "frizer",
                    "hosting": "client",
                },
                cookies=cookies,
                allow_redirects=False,
            )
        assert resp.status == 400
        assert "bot_id već postoji" in await resp.text()

    async def test_submit_returns_400_when_create_raises(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja["db_cfg"] = MagicMock()
        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)

        with patch(
            "src.services.bot_publisher.create_bot",
            AsyncMock(side_effect=RuntimeError("template nije pronadjen")),
        ):
            resp = await client.post(
                "/create-bot",
                data={
                    "bot_id": "",
                    "token": "tok",
                    "owner_telegram_id": "42",
                    "template": "los-template",
                    "hosting": "client",
                },
                cookies=cookies,
                allow_redirects=False,
            )
        assert resp.status == 400
        assert "Greška pri kreiranju bota" in await resp.text()


class TestPublishProfilePage:
    async def test_requires_auth(self, aiohttp_client):
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)
        resp = await client.get("/publish-profile", allow_redirects=False)
        assert resp.status == 302
        assert "/login" in resp.headers.get("Location", "")

    async def test_renders_form(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)
        resp = await client.get("/publish-profile", cookies=cookies)
        assert resp.status == 200
        text = await resp.text()
        assert 'action="/publish-profile"' in text
        assert 'name="bot_id"' in text
        assert 'name="template"' in text
        assert 'name="owner_telegram_id"' in text
        assert "Radnici" in text


class TestPublishProfileSubmit:
    async def test_calls_publish_profile_and_redirects(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja["db_cfg"] = MagicMock()
        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)

        with patch(
            "src.services.bot_publisher.publish_profile",
            AsyncMock(return_value={"services_created": 2, "owner": 42, "employees": ["Ana"]}),
        ) as mock_publish:
            resp = await client.post(
                "/publish-profile",
                data=[
                    ("bot_id", "frizer-abc"),
                    ("template", "frizer"),
                    ("owner_telegram_id", "42"),
                    ("telegram_id", "11"),
                    ("employee_name", "Ana"),
                    ("telegram_id", "22"),
                    ("employee_name", "Marko"),
                ],
                cookies=cookies,
                allow_redirects=False,
            )
        assert resp.status == 302
        assert "/profile?bot_id=frizer-abc" in resp.headers.get("Location", "")
        mock_publish.assert_awaited_once()
        employees_arg = mock_publish.await_args.args[3]
        assert employees_arg == [
            {"telegram_id": 11, "name": "Ana"},
            {"telegram_id": 22, "name": "Marko"},
        ]

    async def test_submit_ignores_empty_employee_rows(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja["db_cfg"] = MagicMock()
        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)

        with patch(
            "src.services.bot_publisher.publish_profile",
            AsyncMock(return_value={"services_created": 2, "owner": 42, "employees": ["Ana"]}),
        ) as mock_publish:
            resp = await client.post(
                "/publish-profile",
                data=[
                    ("bot_id", "frizer-abc"),
                    ("template", "frizer"),
                    ("owner_telegram_id", "42"),
                    ("telegram_id", "11"),
                    ("employee_name", "Ana"),
                    ("telegram_id", ""),
                    ("employee_name", ""),
                ],
                cookies=cookies,
                allow_redirects=False,
            )
        assert resp.status == 302
        employees_arg = mock_publish.await_args.args[3]
        assert employees_arg == [{"telegram_id": 11, "name": "Ana"}]

    async def test_submit_returns_400_on_service_error(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja["db_cfg"] = MagicMock()
        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)

        with patch(
            "src.services.bot_publisher.publish_profile",
            AsyncMock(return_value={"success": False, "error": "neispravan bot_id", "code": 400}),
        ):
            resp = await client.post(
                "/publish-profile",
                data=[
                    ("bot_id", "los-bot"),
                    ("template", "frizer"),
                    ("owner_telegram_id", "42"),
                ],
                cookies=cookies,
                allow_redirects=False,
            )
        assert resp.status == 400
        assert "neispravan bot_id" in await resp.text()

    async def test_submit_returns_400_when_publish_raises(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja["db_cfg"] = MagicMock()
        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)

        with patch(
            "src.services.bot_publisher.publish_profile",
            AsyncMock(side_effect=RuntimeError("schema ne postoji")),
        ):
            resp = await client.post(
                "/publish-profile",
                data=[
                    ("bot_id", "los-bot"),
                    ("template", "frizer"),
                    ("owner_telegram_id", "42"),
                ],
                cookies=cookies,
                allow_redirects=False,
            )
        assert resp.status == 400
        assert "Greška pri publikovanju profila." in await resp.text()


class TestProfileView:
    async def test_requires_auth(self, aiohttp_client):
        from src.godfather.routes.web_ui import routes as ui_routes

        app = web.Application()
        app.add_routes(ui_routes)
        client = await aiohttp_client(app)
        resp = await client.get("/profile", allow_redirects=False)
        assert resp.status == 302
        assert "/login" in resp.headers.get("Location", "")

    async def test_renders_profile_data(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja["db_cfg"] = MagicMock()
        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)

        with patch(
            "src.services.bot_publisher.get_profile",
            AsyncMock(
                return_value={
                    "owner": {"telegram_id": 42, "name": "Owner 42"},
                    "employees": ["Ana", "Marko"],
                    "services": [{"name": "Brada", "duration_minutes": 15, "price": 10.0}],
                }
            ),
        ) as mock_get:
            resp = await client.get("/profile?bot_id=frizer-abc", cookies=cookies)
        assert resp.status == 200
        text = await resp.text()
        assert "Owner 42" in text
        assert "Ana" in text
        assert "Marko" in text
        assert "Brada" in text
        mock_get.assert_awaited_once_with("frizer-abc", db_cfg=app_with_jinja["db_cfg"])

    async def test_renders_prompt_when_no_bot_id(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja["db_cfg"] = MagicMock()
        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)
        resp = await client.get("/profile", cookies=cookies)
        assert resp.status == 200
        text = await resp.text()
        assert 'name="bot_id"' in text

    async def test_renders_error_when_get_profile_raises(self, aiohttp_client, app_with_jinja):
        from src.godfather.routes.web_ui import routes as ui_routes

        app_with_jinja["db_cfg"] = MagicMock()
        app_with_jinja.add_routes(ui_routes)
        client = await aiohttp_client(app_with_jinja)
        cookies = await _login_cookies(client)

        with patch(
            "src.services.bot_publisher.get_profile",
            AsyncMock(side_effect=RuntimeError("schema ne postoji")),
        ):
            resp = await client.get("/profile?bot_id=los-bot", cookies=cookies)
        assert resp.status == 200
        text = await resp.text()
        assert "schema ne postoji" in text
