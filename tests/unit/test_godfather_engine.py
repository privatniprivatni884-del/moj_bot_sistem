from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from src.godfather.routes import routes


@pytest.fixture(autouse=True)
def _set_test_master_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_MASTER_KEY", "test-key")


@pytest.fixture
def godfather_app():
    app = web.Application()
    app.add_routes(routes)
    return app


class TestGodfatherRoutes:
    async def test_health_returns_ok(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.get("/health")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        assert "db" in data
        assert "uptime_s" in data
        assert data["version"] == "0.1.0"

    async def test_health_method_not_allowed(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.post("/health")
        assert resp.status == 405


class TestGodfatherAppFactory:
    async def test_create_app_adds_routes(self):
        from src.bot.godfather import create_app

        app = create_app()
        assert len(app.router.routes()) > 0

    async def test_app_startup_and_shutdown(self):
        from src.models.godfather import GODFATHER_SCHEMA

        engine_mock = MagicMock()
        engine_mock.begin.return_value.__aenter__ = AsyncMock()
        engine_mock.begin.return_value.__aexit__ = AsyncMock()
        engine_mock.dispose = AsyncMock()

        db_cfg_mock = MagicMock()
        db_cfg_mock.url = "sqlite+aiosqlite://"

        with (
            patch("src.bot.godfather.get_engine", return_value=engine_mock),
            patch("src.bot.godfather._load_db_config", return_value=db_cfg_mock),
            patch("src.bot.godfather.init_schema", new_callable=AsyncMock) as mock_init_schema,
            patch(
                "src.bot.godfather.drop_recurring_rule_appointment_id",
                AsyncMock(),
            ) as mock_drop,
        ):
            from src.bot.godfather import create_app

            app = create_app()

            for handler in app.on_startup:
                if handler.__name__ == "_init_db":
                    await handler(app)

            mock_init_schema.assert_called_once()
            engine_mock.begin.assert_called_once()
            mock_drop.assert_awaited()
            assert mock_drop.await_args.args[1] == GODFATHER_SCHEMA

            for handler in app.on_cleanup:
                if handler.__name__ == "_close_db":
                    await handler(app)

            engine_mock.dispose.assert_called_once()

    async def test_background_tasks_start_and_stop(self):
        cfg_stub = SimpleNamespace(
            godfather=SimpleNamespace(token_encrypted="", owner_telegram_id=0)
        )
        with (
            patch("src.bot.godfather.get_engine"),
            patch("src.bot.godfather._load_db_config"),
            patch("src.bot.godfather.init_schema"),
            patch("src.bot.godfather.alerts_check_silent_fathers"),
            patch("src.bot.godfather.load_config", return_value=cfg_stub),
            patch("src.bot.godfather.health_loop", AsyncMock()) as mock_health_loop,
            patch("src.bot.godfather.stop_managed_fathers", AsyncMock()) as mock_stop_fathers,
        ):
            from src.bot.godfather import create_app

            app = create_app()

            for handler in app.on_startup:
                if handler.__name__ == "_start_background_tasks":
                    await handler(app)

            bg_tasks = app.get("_bg_tasks", [])
            assert len(bg_tasks) == 2  # silent_fathers + godfather_ai_loop
            assert isinstance(bg_tasks[0], asyncio.Task)
            assert not bg_tasks[0].done()
            
            # Health loop task is stored separately
            health_task = app.get("_health_loop_task")
            assert health_task is not None
            assert isinstance(health_task, asyncio.Task)
            assert not health_task.done()
            mock_health_loop.assert_called_once()

            for handler in app.on_cleanup:
                if handler.__name__ == "_cleanup_background_tasks":
                    await handler(app)

            assert bg_tasks[0].done()
            assert health_task.done() or health_task.cancelled()
            mock_stop_fathers.assert_awaited_once()

    async def test_telegram_bot_not_started_without_token(self):
        cfg_stub = SimpleNamespace(
            godfather=SimpleNamespace(token_encrypted="", owner_telegram_id=0)
        )
        with (
            patch("src.bot.godfather.get_engine"),
            patch("src.bot.godfather._load_db_config"),
            patch("src.bot.godfather.init_schema"),
            patch("src.bot.godfather.alerts_check_silent_fathers"),
            patch("src.bot.godfather.load_config", return_value=cfg_stub),
        ):
            from src.bot.godfather import create_app

            app = create_app()
            assert app.get("_telegram_token") is None
            assert app.get("_telegram_bot") is None

    async def test_create_app_registers_all_hooks(self):
        with (
            patch("src.bot.godfather.get_engine"),
            patch("src.bot.godfather._load_db_config"),
            patch("src.bot.godfather.init_schema"),
        ):
            from src.bot.godfather import create_app

            app = create_app()
            on_startup_names = {h.__name__ for h in app.on_startup if hasattr(h, "__name__")}
            on_cleanup_names = {h.__name__ for h in app.on_cleanup if hasattr(h, "__name__")}

            assert "_init_db" in on_startup_names
            assert "_start_background_tasks" in on_startup_names
            assert "_close_db" in on_cleanup_names
            assert "_cleanup_background_tasks" in on_cleanup_names

    async def test_silent_father_check_runs_one_iteration(self):
        app_mock = {"db_cfg": MagicMock()}

        from src.bot.godfather import _check_silent_fathers

        with (
            patch(
                "src.bot.godfather.alerts_check_silent_fathers", new_callable=AsyncMock
            ) as mock_check,
            patch("src.bot.godfather.SILENT_CHECK_INTERVAL", 0.01),
        ):
            task = asyncio.create_task(_check_silent_fathers(app_mock))
            await asyncio.sleep(0.05)
            task.cancel()
            await task

            mock_check.assert_awaited_with(app_mock)
            assert mock_check.await_count >= 1

    async def test_silent_father_check_skips_when_no_db(self):
        app_mock: dict = {}

        from src.bot.godfather import _check_silent_fathers

        with (
            patch(
                "src.bot.godfather.alerts_check_silent_fathers", new_callable=AsyncMock
            ) as mock_check,
            patch("src.bot.godfather.SILENT_CHECK_INTERVAL", 0.01),
        ):
            task = asyncio.create_task(_check_silent_fathers(app_mock))
            await asyncio.sleep(0.05)
            task.cancel()
            await task

            mock_check.assert_awaited_with(app_mock)
            assert mock_check.await_count >= 1


class TestRegisterFatherEndpoint:
    async def test_register_requires_auth(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.post("/api/register-father", json={})
        assert resp.status == 401

    async def test_register_missing_fields(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/register-father",
            json={"father_id": "", "api_key": ""},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 400
        data = await resp.json()
        assert "error" in data

    async def test_register_missing_api_key(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/register-father",
            json={"father_id": "father-1", "api_key": ""},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 400

    async def test_register_no_db(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/register-father",
            json={"father_id": "father-1", "api_key": "secret"},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 500

    async def test_register_creates_new_ok(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        godfather_app["db_engine"] = MagicMock()

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/register-father",
            json={"father_id": "father-1", "name": "Test Father", "api_key": "secret"},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "registered"
        assert data["father_id"] == "father-1"

    async def test_register_updates_existing_ok(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        from src.models.godfather import FatherRegistry

        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        godfather_app["db_engine"] = MagicMock()

        existing_father = FatherRegistry(
            father_id="father-1",
            name="Old Name",
            api_key_hash="oldhash",
            status="active",
            last_report_at=datetime.now(timezone.utc),
        )
        config_execute(session_mock, scalar_one_or_none=existing_father)

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/register-father",
            json={"father_id": "father-1", "name": "Updated Father", "api_key": "newsecret"},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 200
        assert existing_father.name == "Updated Father"


class TestSystemReportEndpoint:
    async def test_report_requires_auth(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.post("/api/system-report", json={})
        assert resp.status == 401

    async def test_report_missing_father_id(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/system-report",
            json={"father_id": ""},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 400

    async def test_report_father_not_registered(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        godfather_app["db_engine"] = MagicMock()
        config_execute(session_mock, scalar_one_or_none=None)

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/system-report",
            json={
                "father_id": "unknown",
                "total_bots": 5,
                "active_bots": 3,
                "total_appointments": 100,
                "total_revenue": 5000.0,
                "total_clients": 50,
            },
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 404

    async def test_report_success(self, aiohttp_client, godfather_app, mock_godfather_db_session):
        from src.models.godfather import FatherRegistry

        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        godfather_app["db_engine"] = MagicMock()

        existing_father = FatherRegistry(
            father_id="father-1",
            api_key_hash="hash",
            status="active",
        )
        config_execute(session_mock, scalar_one_or_none=existing_father, scalar_one=existing_father)

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/system-report",
            json={
                "father_id": "father-1",
                "total_bots": 10,
                "active_bots": 8,
                "total_appointments": 200,
                "total_revenue": 10000.0,
                "total_clients": 80,
                "trends": "upward",
            },
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "report_received"

    async def test_report_does_not_reread_closed_result(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        from sqlalchemy.exc import ResourceClosedError

        from src.models.godfather import FatherRegistry

        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        godfather_app["db_engine"] = MagicMock()

        existing_father = FatherRegistry(
            father_id="father-1",
            api_key_hash="hash",
            status="active",
        )
        config_execute(
            session_mock,
            scalar_one_or_none=existing_father,
        )
        session_mock.execute.return_value.scalar_one.side_effect = ResourceClosedError(
            "This result object is closed."
        )

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/system-report",
            json={
                "father_id": "father-1",
                "total_bots": 3,
                "active_bots": 2,
                "total_appointments": 10,
                "total_revenue": 100.0,
                "total_clients": 5,
            },
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 200
        assert existing_father.last_report_at is not None


class TestFeatureRequestEndpoint:
    async def test_feature_requires_auth(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.post("/api/feature-request", json={})
        assert resp.status == 401

    async def test_feature_missing_fields(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/feature-request",
            json={"father_id": "f1", "child_id": "", "request_type": ""},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 400

    async def test_feature_logs_success(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        godfather_app["db_engine"] = MagicMock()

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/feature-request",
            json={
                "father_id": "father-1",
                "child_id": "child-5",
                "request_type": "new_service",
                "description": "Need a plumber service type",
            },
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "logged"


class TestListFathersEndpoint:
    async def test_list_requires_auth(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.get("/api/fathers")
        assert resp.status == 401

    async def test_list_returns_empty(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        godfather_app["db_engine"] = MagicMock()
        config_execute(session_mock, all_=[])

        client = await aiohttp_client(godfather_app)
        resp = await client.get("/api/fathers", headers={"X-API-Key": "test-key"})
        assert resp.status == 200
        data = await resp.json()
        assert data["count"] == 0


class TestDashboardEndpoint:
    async def test_dashboard_requires_auth(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.get("/api/dashboard")
        assert resp.status == 401

    async def test_dashboard_returns_summary(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        godfather_app["db_engine"] = MagicMock()

        session_mock.scalar.side_effect = lambda *a, **kw: 10
        config_execute(session_mock, all_=[])

        client = await aiohttp_client(godfather_app)
        resp = await client.get("/api/dashboard", headers={"X-API-Key": "test-key"})
        assert resp.status == 200
        data = await resp.json()
        assert "total_fathers" in data
        assert "active_fathers" in data
        assert "total_appointments" in data


class TestCrossAnalyticsEndpoint:
    async def test_analytics_requires_auth(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.get("/api/cross-analytics")
        assert resp.status == 401

    async def test_analytics_invalid_days(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        godfather_app["db_engine"] = MagicMock()

        client = await aiohttp_client(godfather_app)
        resp = await client.get(
            "/api/cross-analytics?days=abc",
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 400

    async def test_analytics_returns_aggregated(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        godfather_app["db_engine"] = MagicMock()

        config_execute(session_mock, all_=[])

        client = await aiohttp_client(godfather_app)
        resp = await client.get(
            "/api/cross-analytics?days=14",
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["period_days"] == 14
        assert data["father_count"] == 0


class TestTemplatesEndpoint:
    async def test_list_templates(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.get("/api/templates", headers={"X-API-Key": "test-key"})
        assert resp.status == 200
        data = await resp.json()
        assert "templates" in data
        assert data["count"] >= 9

    async def test_template_detail_found(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.get("/api/templates/frizer", headers={"X-API-Key": "test-key"})
        assert resp.status == 200
        data = await resp.json()
        assert "bot" in data
        assert data["bot"]["template"] == "frizer"

    async def test_template_detail_not_found(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.get("/api/templates/nonexistent", headers={"X-API-Key": "test-key"})
        assert resp.status == 404

    async def test_propagate_requires_auth(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.post("/api/propagate-template", json={})
        assert resp.status == 401

    async def test_propagate_missing_template(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/propagate-template",
            json={"template": ""},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 400

    async def test_propagate_not_found(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/propagate-template",
            json={"template": "nonexistent"},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 404

    async def test_propagate_success(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock

        config_execute(session_mock, all_=[])

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/propagate-template",
            json={"template": "frizer"},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["success"]
        assert data["template"] == "frizer"


class TestFeatureRequestManagement:
    async def test_list_feature_requests(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        config_execute(session_mock, all_=[])

        client = await aiohttp_client(godfather_app)
        resp = await client.get("/api/feature-requests", headers={"X-API-Key": "test-key"})
        assert resp.status == 200
        data = await resp.json()
        assert "feature_requests" in data

    async def test_implement_feature_not_found(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        config_execute(session_mock, scalar_one_or_none=None)

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/feature-requests/999/implement",
            json={"implemented": True},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 404

    async def test_implement_feature_success(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        from src.models.godfather import FeatureRequestLog

        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock

        feature = FeatureRequestLog(
            father_bot_id="father-1",
            child_bot_id="child-1",
            request_type="new_service",
            description="test",
        )
        config_execute(session_mock, scalar_one_or_none=feature)

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/feature-requests/1/implement",
            json={"implemented": True},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["success"]
        assert data["is_implemented"]


class TestToggleFatherEndpoint:
    async def test_toggle_invalid_status(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/fathers/f1/toggle",
            json={"status": "invalid"},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 400

    async def test_toggle_not_found(self, aiohttp_client, godfather_app, mock_godfather_db_session):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        config_execute(session_mock, scalar_one_or_none=None)

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/fathers/unknown/toggle",
            json={"status": "inactive"},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 404

    async def test_toggle_success(self, aiohttp_client, godfather_app, mock_godfather_db_session):
        from src.models.godfather import FatherRegistry

        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock

        father = FatherRegistry(father_id="f1", api_key_hash="hash", status="active")
        config_execute(session_mock, scalar_one_or_none=father)

        client = await aiohttp_client(godfather_app)
        resp = await client.post(
            "/api/fathers/f1/toggle",
            json={"status": "suspended"},
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["new_status"] == "suspended"
        assert father.status == "suspended"
        assert not father.is_active


class TestSystemReportSummary:
    async def test_summary_requires_auth(self, aiohttp_client, godfather_app):
        client = await aiohttp_client(godfather_app)
        resp = await client.get("/api/system-reports/summary")
        assert resp.status == 401

    async def test_summary_invalid_days(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock

        client = await aiohttp_client(godfather_app)
        resp = await client.get(
            "/api/system-reports/summary?days=abc",
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 400

    async def test_summary_returns_data(
        self, aiohttp_client, godfather_app, mock_godfather_db_session
    ):
        db_cfg_mock, session_mock = mock_godfather_db_session
        godfather_app["db_cfg"] = db_cfg_mock
        session_mock.scalar.return_value = 0

        client = await aiohttp_client(godfather_app)
        resp = await client.get(
            "/api/system-reports/summary?days=30",
            headers={"X-API-Key": "test-key"},
        )
        assert resp.status == 200
        data = await resp.json()
        assert data["period_days"] == 30
        assert "total_reports" in data


@pytest.fixture
def mock_godfather_db_session():
    db_cfg_mock = MagicMock()
    db_cfg_mock.url = "sqlite+aiosqlite://"

    base_result = MagicMock()
    base_result.scalar_one_or_none.return_value = None
    base_result.scalar_one.return_value = None
    base_result.scalar.return_value = 0
    base_result.scalars.return_value = base_result
    base_result.all.return_value = []

    def make_result():
        r = MagicMock()
        r.scalar_one_or_none.return_value = None
        r.scalar_one.return_value = None
        r.scalar.return_value = 0
        r.scalars.return_value = r
        r.all.return_value = []
        return r

    session_mock = AsyncMock()
    session_mock.scalar.return_value = 0
    session_mock.execute.return_value = base_result
    session_mock.__aenter__ = AsyncMock(return_value=session_mock)
    session_mock.__aexit__ = AsyncMock(return_value=None)

    sm_mock = MagicMock()
    sm_mock.return_value.__aenter__ = AsyncMock(return_value=session_mock)
    sm_mock.return_value.__aexit__ = AsyncMock(return_value=None)

    with (
        patch("src.godfather.routes.bots.get_sessionmaker", return_value=sm_mock),
        patch("src.godfather.routes.settings.get_sessionmaker", return_value=sm_mock),
        patch("src.godfather.routes.auth.get_sessionmaker", return_value=sm_mock),
        patch("src.godfather.services_reports.get_sessionmaker", return_value=sm_mock),
        patch("src.godfather.services_templates.get_sessionmaker", return_value=sm_mock),
        patch(
            "src.godfather.feature_requests.get_sessionmaker", return_value=sm_mock
        ),
    ):
        yield db_cfg_mock, session_mock


def config_execute(session_mock, *, scalar_one_or_none=None, scalar_one=None, all_=None):
    result = MagicMock()
    result.scalar_one_or_none.return_value = scalar_one_or_none
    result.scalar_one.return_value = scalar_one
    result.scalar.return_value = 0
    s = MagicMock()
    s.all.return_value = all_ if all_ is not None else []
    result.scalars.return_value = s
    result.all.return_value = all_ if all_ is not None else []
    session_mock.execute.return_value = result


class TestGodfatherModels:
    def test_father_registry_creation(self):
        from datetime import datetime, timezone

        from src.models.godfather import FatherRegistry

        fr = FatherRegistry(
            father_id="father-1",
            name="Main Father",
            api_key_hash="abc123",
            status="active",
            last_report_at=datetime.now(timezone.utc),
        )
        assert fr.father_id == "father-1"
        assert fr.name == "Main Father"
        assert fr.api_key_hash == "abc123"
        assert fr.status == "active"

    def test_system_report_creation(self):
        from datetime import datetime, timezone

        from src.models.godfather import SystemReport

        sr = SystemReport(
            father_id="father-1",
            report_date=datetime.now(timezone.utc),
            total_bots=10,
            active_bots=8,
            total_appointments=200,
            total_revenue=10000.0,
            total_clients=80,
            trends="upward",
        )
        assert sr.father_id == "father-1"
        assert sr.total_bots == 10
        assert sr.total_appointments == 200

    def test_feature_request_log_creation(self):
        from src.models.godfather import FeatureRequestLog

        fr = FeatureRequestLog(
            father_bot_id="father-1",
            child_bot_id="child-5",
            request_type="new_service",
            description="Need a plumber service type",
        )
        assert fr.father_bot_id == "father-1"
        assert fr.child_bot_id == "child-5"
        assert fr.request_type == "new_service"
        assert not fr.is_implemented
