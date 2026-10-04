from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from src.father.routes import routes


@pytest.fixture
def father_app():
    app = web.Application()
    app.add_routes(routes)
    return app


class TestFatherRoutes:
    async def test_health_returns_ok(self, aiohttp_client, father_app):
        client = await aiohttp_client(father_app)
        resp = await client.get("/health")
        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        assert "db" in data
        assert "uptime_s" in data
        assert data["version"] == "0.1.0"

    async def test_health_method_not_allowed(self, aiohttp_client, father_app):
        client = await aiohttp_client(father_app)
        resp = await client.post("/health")
        assert resp.status == 405


class TestFatherAppFactory:
    async def test_create_app_adds_routes(self):
        from src.bot.father import create_app

        app = create_app()
        assert len(app.router.routes()) > 0

    async def test_app_startup_and_shutdown(self):
        engine_mock = MagicMock()
        engine_mock.begin.return_value.__aenter__ = AsyncMock()
        engine_mock.begin.return_value.__aexit__ = AsyncMock()
        engine_mock.dispose = AsyncMock()

        db_cfg_mock = MagicMock()
        db_cfg_mock.url = "sqlite+aiosqlite://"

        # Create result mock with synchronous scalar_one_or_none (returns None = no existing row)
        result_mock = MagicMock()
        result_mock.scalar_one_or_none = MagicMock(return_value=None)

        # Create session mock with async execute
        session_mock = AsyncMock()
        session_mock.execute = AsyncMock(return_value=result_mock)

        # Create async context manager for session
        session_cm = AsyncMock()
        session_cm.__aenter__ = AsyncMock(return_value=session_mock)
        session_cm.__aexit__ = AsyncMock(return_value=False)

        # Create sessionmaker that returns the async context manager directly (not a coroutine)
        def mock_sessionmaker():
            return session_cm

        with (
            patch("src.bot.father.get_sessionmaker", return_value=mock_sessionmaker) as _,
            patch("src.bot.father.get_engine", return_value=engine_mock) as mock_get_engine,
            patch("src.bot.father.init_schema", return_value=None) as mock_init_schema,
            patch("src.bot.father._load_db_config", return_value=db_cfg_mock),
        ):
            from src.bot.father import create_app

            app = create_app()
            app.freeze()

            await app.startup()
            mock_get_engine.assert_called_once()
            mock_init_schema.assert_awaited_once()
            assert app.get("_bg_tasks") is not None

            await app.shutdown()
            await app.cleanup()
            engine_mock.dispose.assert_awaited_once()

    async def test_create_app_registers_all_hooks(self):
        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.bot.father.get_engine"),
            patch("src.bot.father._load_db_config"),
        ):
            from src.bot.father import create_app

            app = create_app()
            on_startup_names = {h.__name__ for h in app.on_startup if hasattr(h, "__name__")}
            on_cleanup_names = {h.__name__ for h in app.on_cleanup if hasattr(h, "__name__")}

            assert "_init_db" in on_startup_names
            assert "_start_background_tasks" in on_startup_names
            assert "_close_db" in on_cleanup_names
            assert "_stop_background_tasks" in on_cleanup_names

    async def test_background_tasks_start_and_stop(self):
        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.bot.father.get_engine"),
            patch("src.bot.father._load_db_config"),
        ):
            from src.bot.father import create_app

            app = create_app()

            for handler in app.on_startup:
                if handler.__name__ == "_start_background_tasks":
                    await handler(app)

            bg_tasks = app.get("_bg_tasks", [])
            assert len(bg_tasks) == 7
            assert all(isinstance(t, asyncio.Task) for t in bg_tasks)
            assert not any(t.done() for t in bg_tasks)

            for handler in app.on_cleanup:
                if handler.__name__ == "_stop_background_tasks":
                    await handler(app)

            assert all(t.done() for t in bg_tasks)

    async def test_background_tasks_exclude_crew_loop(self):
        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.bot.father.get_engine"),
            patch("src.bot.father._load_db_config"),
        ):
            from src.bot.father import create_app

            app = create_app()

            for handler in app.on_startup:
                if handler.__name__ == "_start_background_tasks":
                    await handler(app)

            bg_tasks = app.get("_bg_tasks", [])
            task_names = {t.get_coro().__qualname__ for t in bg_tasks}

            assert "_crew_loop" not in task_names
            assert task_names == {
                "_check_silent_bots",
                "supervisor_loop",
                "monthly_report_loop",
                "_feature_request_pull_loop",
                "_godfather_forward_loop",
                "ai_monitor_loop",
                "_daily_outcome_loop",
            }

            for handler in app.on_cleanup:
                if handler.__name__ == "_stop_background_tasks":
                    await handler(app)

    async def test_silent_bot_check_runs_one_iteration(self):
        scalars_result = MagicMock()
        scalars_result.all.return_value = []

        execute_result = MagicMock()
        execute_result.scalars.return_value = scalars_result

        session_mock = AsyncMock()
        session_mock.execute.return_value = execute_result

        sm_cm = AsyncMock()
        sm_cm.__aenter__.return_value = session_mock

        sm_mock = MagicMock()
        sm_mock.return_value = sm_cm

        app_mock = {"db_cfg": MagicMock()}

        from src.bot.father import _check_silent_bots

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.bot.father.get_sessionmaker", return_value=sm_mock),
            patch("src.bot.father.SILENT_CHECK_INTERVAL", 0.01),
        ):
            task = asyncio.create_task(_check_silent_bots(app_mock))
            await asyncio.sleep(0.05)
            task.cancel()
            await task

            session_mock.execute.assert_called()

    async def test_silent_bot_check_detects_never_reported(self):
        bot = MagicMock()
        bot.bot_id = "never-reported"
        bot.template = "default"
        bot.last_report_at = None

        scalars_result = MagicMock()
        scalars_result.all.return_value = [bot]

        execute_result = MagicMock()
        execute_result.scalars.return_value = scalars_result

        session_mock = AsyncMock()
        session_mock.execute.return_value = execute_result

        sm_cm = AsyncMock()
        sm_cm.__aenter__.return_value = session_mock

        sm_mock = MagicMock()
        sm_mock.return_value = sm_cm

        app_mock = {"db_cfg": MagicMock()}

        from src.bot.father import _check_silent_bots

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.bot.father.get_sessionmaker", return_value=sm_mock),
            patch("src.bot.father.SILENT_CHECK_INTERVAL", 0.01),
            patch("src.bot.father.logger.warning") as warning_mock,
        ):
            task = asyncio.create_task(_check_silent_bots(app_mock))
            await asyncio.sleep(0.05)
            task.cancel()
            await task

        stmt = session_mock.execute.call_args[0][0]
        sql = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        assert "last_report_at IS NULL" in sql
        assert "status = 'active'" in sql
        assert "is_active IS true" in sql
        assert any(
            "never-reported" in call.args[1] for call in warning_mock.call_args_list
        )

    async def test_silent_bot_check_skips_without_db(self):
        app_mock: dict = {}

        from src.bot.father import _check_silent_bots

        with patch("src.bot.father.SILENT_CHECK_INTERVAL", 0.01):
            task = asyncio.create_task(_check_silent_bots(app_mock))
            await asyncio.sleep(0.05)
            task.cancel()
            await task


class TestInitDb:
    def _make_engine(self, conn):
        engine_mock = MagicMock()
        engine_mock.begin.return_value.__aenter__ = AsyncMock(return_value=conn)
        engine_mock.begin.return_value.__aexit__ = AsyncMock()
        return engine_mock

    def _make_conn(self, scalar_values):
        conn = AsyncMock()
        conn.scalar = AsyncMock(side_effect=list(scalar_values))
        return conn

    def _make_app(self, conn):
        app = {
            "db_engine": self._make_engine(conn),
            "father_id": "test-father",
            "port": 8001,
            "schema": "father",
            "db_cfg": MagicMock(url="sqlite+aiosqlite://"),
        }
        drop_mock = AsyncMock()
        ctx = (
            patch("src.bot.father.init_schema", return_value=None),
            patch("src.bot.father.drop_recurring_rule_appointment_id", drop_mock),
            patch("src.bot.father.get_sessionmaker", return_value=lambda: AsyncMock(
                __aenter__=AsyncMock(return_value=AsyncMock(
                    execute=AsyncMock(return_value=MagicMock(scalar_one_or_none=MagicMock(return_value=None)))
                )),
                __aexit__=AsyncMock(return_value=False)
            )),
        )
        return app, ctx, drop_mock

    def _alter_texts(self, conn):
        return [c.args[0].text for c in conn.execute.call_args_list]

    async def test_init_db_creates_only_father_tables(self):
        from src.bot.father import _init_db
        from src.models.father import FATHER_SCHEMA

        conn = self._make_conn([1] * 5)
        app, ctx, drop_mock = self._make_app(conn)

        with ctx[0], ctx[1], ctx[2]:
            await _init_db(app)

        run_call = conn.run_sync.await_args_list[0]
        tables = run_call.kwargs["tables"]
        assert tables
        assert all(t.schema == FATHER_SCHEMA for t in tables)
        assert run_call.kwargs.get("checkfirst") is True
        drop_mock.assert_awaited()
        drop_mock.assert_awaited_with(conn, FATHER_SCHEMA)

    async def test_init_db_adds_missing_columns(self):
        from src.bot.father import _init_db

        conn = self._make_conn([None] * 10 + [1])
        app, ctx, drop_mock = self._make_app(conn)

        with ctx[0], ctx[1], ctx[2]:
            await _init_db(app)

        texts = self._alter_texts(conn)
        assert sum("ADD COLUMN" in t for t in texts) == 10
        assert any("last_event_at" in t for t in texts)
        assert any("processed" in t for t in texts)

    async def test_init_db_skips_existing_columns(self):
        from src.bot.father import _init_db

        conn = self._make_conn([1] * 11)
        app, ctx, drop_mock = self._make_app(conn)

        with ctx[0], ctx[1], ctx[2]:
            await _init_db(app)

        assert conn.execute.call_count == 0

    async def test_init_db_dedupes_and_adds_constraint_when_missing(self):
        from src.bot.father import _init_db

        # 11 columns (all exist = 1) + 1 constraint check (doesn't exist = None)
        conn = self._make_conn([1] * 11 + [None])
        app, ctx, drop_mock = self._make_app(conn)

        with ctx[0], ctx[1], ctx[2]:
            await _init_db(app)

        texts = self._alter_texts(conn)
        assert any("DELETE FROM" in t for t in texts)
        assert any(
            "ADD CONSTRAINT uq_bot_events_bot_id_event_key UNIQUE" in t for t in texts
        )

    async def test_init_db_skips_constraint_when_present(self):
        from src.bot.father import _init_db

        conn = self._make_conn([1] * 11)
        app, ctx, drop_mock = self._make_app(conn)

        with ctx[0], ctx[1], ctx[2]:
            await _init_db(app)

        texts = self._alter_texts(conn)
        assert not any("ADD CONSTRAINT" in t for t in texts)

    async def test_init_db_raises_when_no_father_tables(self):
        from src.bot.father import _init_db

        fake_base = MagicMock()
        fake_base.metadata.sorted_tables = []
        app = {"db_engine": MagicMock()}

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.bot.father.init_schema", return_value=None),
            patch("src.bot.father.Base", fake_base),
            patch("src.bot.father.drop_recurring_rule_appointment_id", AsyncMock()),
        ):
            with pytest.raises(RuntimeError):
                await _init_db(app)


class TestBotRegistry:
    @pytest.fixture
    def reg_app(self):
        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        return app

    async def test_register_requires_auth(self, aiohttp_client, reg_app):
        client = await aiohttp_client(reg_app)
        resp = await client.post("/api/register", json={"bot_id": "test"})
        assert resp.status == 401

    async def test_register_missing_fields(self, aiohttp_client, reg_app):
        client = await aiohttp_client(reg_app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/register",
                json={"bot_id": "test"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400
        data = await resp.json()
        assert "missing" in data.get("error", "")

    async def test_register_creates_new_bot(self, aiohttp_client, reg_app):
        bot_mock = MagicMock()
        bot_mock.bot_id = "test-bot"
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = None
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(reg_app)
            resp = await client.post(
                "/api/register",
                json={
                    "bot_id": "test-bot",
                    "token_encrypted": "enc123",
                    "owner_telegram_id": 5718409587,
                    "template": "frizer",
                },
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "registered"
        session.add.assert_called_once()

    async def test_register_updates_existing_bot(self, aiohttp_client, reg_app):
        existing = MagicMock()
        existing.bot_id = "test-bot"

        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = existing
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(reg_app)
            resp = await client.post(
                "/api/register",
                json={
                    "bot_id": "test-bot",
                    "token_encrypted": "new-enc",
                    "owner_telegram_id": 5718409587,
                    "template": "frizer",
                },
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "registered"
        assert existing.token_encrypted == "new-enc"
        session.add.assert_not_called()
        session.commit.assert_awaited_once()


class TestDailyReportEndpoint:
    @pytest.fixture
    def report_app(self):
        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        return app

    async def test_report_requires_auth(self, aiohttp_client, report_app):
        client = await aiohttp_client(report_app)
        resp = await client.post("/api/report", json={"bot_id": "test"})
        assert resp.status == 401

    async def test_report_missing_bot_id(self, aiohttp_client, report_app):
        client = await aiohttp_client(report_app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/report",
                json={},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400
        data = await resp.json()
        assert "missing bot_id" in data.get("error", "")

    async def test_report_bot_not_registered(self, aiohttp_client, report_app):
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = None
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(report_app)
            resp = await client.post(
                "/api/report",
                json={"bot_id": "unknown-bot"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 404
        data = await resp.json()
        assert "bot not registered" in data.get("error", "")

    async def test_report_success(self, aiohttp_client, report_app):
        existing_bot = MagicMock()
        existing_bot.bot_id = "test-bot"
        existing_bot.last_report_at = None

        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = existing_bot
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(report_app)
            resp = await client.post(
                "/api/report",
                json={
                    "bot_id": "test-bot",
                    "total_appointments": 10,
                    "new_clients": 3,
                    "revenue": 250.0,
                    "no_shows": 1,
                    "insights": "Dobar dan",
                },
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "report_received"
        session.add.assert_called_once()
        added_report = session.add.call_args[0][0]
        assert added_report.total_appointments == 10
        assert added_report.new_clients == 3
        assert added_report.revenue == 250.0
        assert added_report.no_shows == 1
        assert added_report.insights == "Dobar dan"
        assert existing_bot.last_report_at is not None
        session.commit.assert_awaited_once()


class TestAnalyticsAggregateEndpoint:
    @pytest.fixture
    def agg_app(self):
        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        return app

    async def test_aggregate_requires_auth(self, aiohttp_client, agg_app):
        client = await aiohttp_client(agg_app)
        resp = await client.post("/api/aggregate", json={"bot_id": "test"})
        assert resp.status == 401

    async def test_aggregate_invalid_period(self, aiohttp_client, agg_app):
        client = await aiohttp_client(agg_app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/aggregate",
                json={"bot_id": "test", "period": "invalid"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400
        data = await resp.json()
        assert "invalid" in data.get("error", "")

    async def test_aggregate_missing_bot_id(self, aiohttp_client, agg_app):
        client = await aiohttp_client(agg_app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/aggregate",
                json={"period": "daily"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400

    async def test_aggregate_bot_not_registered(self, aiohttp_client, agg_app):
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = None
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.analytics.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(agg_app)
            resp = await client.post(
                "/api/aggregate",
                json={
                    "bot_id": "unknown-bot",
                    "period": "daily",
                    "period_start": "2026-07-21T00:00:00+00:00",
                    "period_end": "2026-07-21T23:59:59+00:00",
                },
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 404

    async def test_aggregate_creates_new(self, aiohttp_client, agg_app):
        existing_bot = MagicMock()
        existing_bot.bot_id = "test-bot"

        session = AsyncMock()
        # first query (bot check) → returns bot, second query (existing agg) → None
        session.execute = AsyncMock(
            side_effect=[
                MagicMock(scalar_one_or_none=MagicMock(return_value=existing_bot)),
                MagicMock(scalar_one_or_none=MagicMock(return_value=None)),
            ]
        )
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.analytics.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(agg_app)
            resp = await client.post(
                "/api/aggregate",
                json={
                    "bot_id": "test-bot",
                    "period": "daily",
                    "period_start": "2026-07-21T00:00:00+00:00",
                    "period_end": "2026-07-21T23:59:59+00:00",
                    "total_appointments": 8,
                    "total_revenue": 320.0,
                    "unique_clients": 5,
                },
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "aggregate_saved"
        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert added.total_appointments == 8
        assert added.total_revenue == 320.0
        assert added.unique_clients == 5
        session.commit.assert_awaited_once()

    async def test_aggregate_updates_existing(self, aiohttp_client, agg_app):
        existing_bot = MagicMock()
        existing_bot.bot_id = "test-bot"

        existing_agg = MagicMock()
        existing_agg.total_appointments = 5
        existing_agg.total_revenue = 150.0
        existing_agg.unique_clients = 3

        session = AsyncMock()
        session.execute = AsyncMock(
            side_effect=[
                MagicMock(scalar_one_or_none=MagicMock(return_value=existing_bot)),
                MagicMock(scalar_one_or_none=MagicMock(return_value=existing_agg)),
            ]
        )
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.analytics.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(agg_app)
            resp = await client.post(
                "/api/aggregate",
                json={
                    "bot_id": "test-bot",
                    "period": "daily",
                    "period_start": "2026-07-21T00:00:00+00:00",
                    "period_end": "2026-07-21T23:59:59+00:00",
                    "total_appointments": 10,
                    "total_revenue": 400.0,
                    "unique_clients": 7,
                },
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "aggregate_saved"
        session.add.assert_not_called()
        assert existing_agg.total_appointments == 10
        assert existing_agg.total_revenue == 400.0
        assert existing_agg.unique_clients == 7
        session.commit.assert_awaited_once()

    async def test_aggregate_invalid_json(self, aiohttp_client, agg_app):
        client = await aiohttp_client(agg_app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/aggregate",
                data=b"not json",
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400
        data = await resp.json()
        assert "invalid json" in data.get("error", "")

    async def test_aggregate_no_db(self, aiohttp_client):
        app = web.Application()
        app.add_routes(routes)
        client = await aiohttp_client(app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/aggregate",
                json={
                    "bot_id": "test-bot",
                    "period": "daily",
                    "period_start": "2026-07-21T00:00:00+00:00",
                    "period_end": "2026-07-21T23:59:59+00:00",
                },
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 500
        data = await resp.json()
        assert "database not configured" in data.get("error", "")

    async def test_aggregate_invalid_dates(self, aiohttp_client, agg_app):
        client = await aiohttp_client(agg_app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/aggregate",
                json={
                    "bot_id": "test-bot",
                    "period": "daily",
                    "period_start": "not-a-date",
                    "period_end": "also-not-a-date",
                },
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400
        data = await resp.json()
        assert "invalid period_start/period_end" in data.get("error", "")


class TestEventEndpoint:
    @pytest.fixture
    def event_app(self):
        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        return app

    async def test_event_requires_auth(self, aiohttp_client, event_app):
        client = await aiohttp_client(event_app)
        resp = await client.post("/api/event", json={"bot_id": "test"})
        assert resp.status == 401

    async def test_event_missing_fields(self, aiohttp_client, event_app):
        client = await aiohttp_client(event_app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/event",
                json={"bot_id": "test"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400

    async def test_event_invalid_json(self, aiohttp_client, event_app):
        client = await aiohttp_client(event_app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/event",
                data=b"not json",
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400

    async def test_event_no_db(self, aiohttp_client):
        app = web.Application()
        app.add_routes(routes)
        client = await aiohttp_client(app)
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            resp = await client.post(
                "/api/event",
                json={"bot_id": "test", "event_type": "x"},
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 503

    async def test_event_success(self, aiohttp_client, event_app):
        session = AsyncMock()
        session.__aenter__.return_value = session
        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.events.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(event_app)
            resp = await client.post(
                "/api/event",
                json={
                    "bot_id": "test-bot",
                    "event_type": "appointment_booked",
                    "payload": {"service": "Sisanje", "date": "2026-08-01"},
                },
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "ok"
        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert added.bot_id == "test-bot"
        assert added.event_type == "appointment_booked"
        assert '"service"' in added.payload_json
        session.commit.assert_awaited_once()


class TestSilentBotsEndpoint:
    @pytest.fixture
    def silent_app(self):
        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        return app

    async def test_silent_bots_requires_auth(self, aiohttp_client, silent_app):
        client = await aiohttp_client(silent_app)
        resp = await client.get("/api/silent-bots")
        assert resp.status == 401

    async def test_silent_bots_returns_silent_bots(self, aiohttp_client, silent_app):
        old = datetime.now(timezone.utc) - timedelta(hours=48)

        def make_bot(bot_id, last_at, is_active=True):
            b = MagicMock()
            b.bot_id = bot_id
            b.template = "frizer"
            b.last_report_at = last_at
            b.owner_telegram_id = 12345
            b.status = "active"
            b.is_active = is_active
            return b

        silent_bot = make_bot("silent-bot", old)

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [silent_bot]

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(silent_app)
            resp = await client.get(
                "/api/silent-bots",
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["count"] == 1
        assert data["bots"][0]["bot_id"] == "silent-bot"

    async def test_silent_bots_empty(self, aiohttp_client, silent_app):
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = []

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(silent_app)
            resp = await client.get(
                "/api/silent-bots",
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["count"] == 0
        assert data["bots"] == []


class TestDashboardEndpoint:
    @pytest.fixture
    def dash_app(self):
        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        return app

    async def test_dashboard_requires_auth(self, aiohttp_client, dash_app):
        client = await aiohttp_client(dash_app)
        resp = await client.get("/api/dashboard")
        assert resp.status == 401

    async def test_dashboard_returns_summary(self, aiohttp_client, dash_app):
        session = AsyncMock()
        session.__aenter__.return_value = session
        # scalar calls: total_bots, active_bots, silent_bots, total_appointments, total_revenue
        session.scalar = AsyncMock(side_effect=[5, 4, 1, 120, 3200.0])

        recent_report = MagicMock()
        recent_report.bot_id = "test-bot"
        recent_report.created_at = datetime.now(timezone.utc)
        recent_report.total_appointments = 10
        recent_report.revenue = 250.0

        exec_result = MagicMock()
        exec_result.scalars.return_value.all.return_value = [recent_report]

        session.execute = AsyncMock(return_value=exec_result)

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(dash_app)
            resp = await client.get(
                "/api/dashboard",
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["total_bots"] == 5
        assert data["active_bots"] == 4
        assert data["inactive_bots"] == 1
        assert data["silent_bots"] == 1
        assert data["total_appointments"] == 120
        assert data["total_revenue"] == 3200.0
        assert len(data["recent_reports"]) == 1
        assert data["recent_reports"][0]["bot_id"] == "test-bot"


class TestBackupEndpoint:
    @pytest.fixture
    def backup_app(self):
        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        return app

    async def test_backup_requires_auth(self, aiohttp_client, backup_app):
        client = await aiohttp_client(backup_app)
        resp = await client.post("/api/backup")
        assert resp.status == 401

    async def test_backup_runs_for_all_bots(self, aiohttp_client, backup_app, tmp_path):
        bot1 = MagicMock()
        bot1.bot_id = "frizer-e276ed25"
        bot1.status = "active"
        bot1.is_active = True
        bot2 = MagicMock()
        bot2.bot_id = "second-bot"
        bot2.status = "active"
        bot2.is_active = True

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [bot1, bot2]

        sm = MagicMock(return_value=session)

        dummy = tmp_path / "backups" / "dummy.sql"
        dummy.parent.mkdir(parents=True)
        dummy.write_text("-- mock")

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch("src.father.routes.bots.backup_schema", return_value=dummy) as mock_bk,
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(backup_app)
            resp = await client.post(
                "/api/backup",
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["count"] == 3
        assert mock_bk.call_count == 3


class TestMonthlyReportEndpoint:
    @pytest.fixture
    def monthly_app(self):
        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        return app

    async def test_monthly_requires_auth(self, aiohttp_client, monthly_app):
        client = await aiohttp_client(monthly_app)
        resp = await client.get("/api/monthly-report?year=2026&month=7")
        assert resp.status == 401

    async def test_monthly_requires_params(self, aiohttp_client, monthly_app):
        with patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}):
            client = await aiohttp_client(monthly_app)
            resp = await client.get(
                "/api/monthly-report",
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 400

    async def test_monthly_returns_data(self, aiohttp_client, monthly_app):
        row1 = ("bot-1", 20, 500.0, 8, 2)
        row2 = ("bot-2", 15, 300.0, 5, 1)

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.all.return_value = [row1, row2]

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(monthly_app)
            resp = await client.get(
                "/api/monthly-report?year=2026&month=7",
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["year"] == 2026
        assert data["month"] == 7
        assert len(data["per_bot"]) == 2
        assert data["totals"]["total_appointments"] == 35
        assert data["totals"]["total_revenue"] == 800.0
        assert data["totals"]["new_clients"] == 13
        assert data["totals"]["no_shows"] == 3


class TestTakeoverEndpoint:
    @pytest.fixture
    def takeover_app(self):
        app = web.Application()
        app.add_routes(routes)
        app["db_cfg"] = MagicMock()
        return app

    async def test_takeover_requires_auth(self, aiohttp_client, takeover_app):
        client = await aiohttp_client(takeover_app)
        resp = await client.post("/api/takeover/test-bot")
        assert resp.status == 401

    async def test_takeover_bot_not_found(self, aiohttp_client, takeover_app):
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = None
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(takeover_app)
            resp = await client.post(
                "/api/takeover/unknown-bot",
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 404

    async def test_takeover_already_taken(self, aiohttp_client, takeover_app):
        bot = MagicMock()
        bot.status = "taken_over"

        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = bot
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(takeover_app)
            resp = await client.post(
                "/api/takeover/existing-bot",
                headers={"X-API-Key": "test-key"},
            )
        assert resp.status == 409

    async def test_takeover_success(self, aiohttp_client, takeover_app):
        bot = MagicMock()
        bot.status = "active"
        bot.token_encrypted = "enc:abc123"
        bot.owner_telegram_id = 5718409587
        bot.template = "frizer"

        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = bot
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        with (
            patch("src.bot.father.get_sessionmaker", return_value=AsyncMock()) as _,
            patch("src.father.routes.bots.get_sessionmaker", return_value=sm),
            patch.dict("os.environ", {"BOT_MASTER_KEY": "test-key"}),
        ):
            client = await aiohttp_client(takeover_app)
            resp = await client.post(
                "/api/takeover/test-bot",
                headers={"X-API-Key": "test-key"},
            )

        assert resp.status == 200
        data = await resp.json()
        assert data["status"] == "takeover_initiated"
        assert data["token_encrypted"] == "enc:abc123"
        assert data["owner_telegram_id"] == 5718409587
        assert data["template"] == "frizer"
        assert bot.status == "taken_over"
        session.commit.assert_awaited_once()


class TestFatherForwarderRoutes:
    async def test_forward_system_report_endpoint_requires_auth(self, aiohttp_client, father_app):
        client = await aiohttp_client(father_app)
        resp = await client.post("/api/forward/system-report")
        assert resp.status == 401

    async def test_forward_feature_requests_endpoint_requires_auth(
        self, aiohttp_client, father_app
    ):
        client = await aiohttp_client(father_app)
        resp = await client.post("/api/forward/feature-requests")
        assert resp.status == 401
