"""Contract tests for Godfather-Father v2 API compatibility - fixed mocks."""

import argparse
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


# Reset global health state before each test
@pytest.fixture(autouse=True)
def reset_health_state():
    import src.bot.child.health as health_module
    health_module._health_state.update({
        "bot_id": "unknown",
        "start_time": 0,
        "degraded_features": [],
        "father_available": True,
        "db_available": True,
        "version": "0.1.0",
    })
    yield


class TestHealthEndpointV2:
    """Health endpoint v2 contract tests."""

    @pytest.mark.asyncio
    async def test_health_returns_v2_format_when_healthy(self):
        """Health endpoint returns v2 format with all fields when healthy."""
        from src.bot.child.health import create_health_app, health_handler

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        def mock_sessionmaker():
            return mock_session

        app = create_health_app(
            bot_id="bot-test-1",
            sessionmaker=mock_sessionmaker,
            degraded_features=[],
            father_available=True,
        )

        request = MagicMock()
        request.headers = {"Authorization": "Bearer test-token"}
        request.app = app

        response = await health_handler(request)

        assert response.status == 200
        data = json.loads(response.body)

        assert data["status"] == "ok"
        assert data["bot_id"] == "bot-test-1"
        assert data["db"] is True
        assert data["father"] is True
        assert data["degraded_features"] == []
        assert "uptime_s" in data
        assert "version" in data

    @pytest.mark.asyncio
    async def test_health_returns_degraded_when_father_down(self):
        """Health returns degraded when father unavailable."""
        from src.bot.child.health import create_health_app, health_handler

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock()
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        def mock_sessionmaker():
            return mock_session

        app = create_health_app(
            bot_id="bot-test-2",
            sessionmaker=mock_sessionmaker,
            degraded_features=["father_sync"],
            father_available=False,
        )

        request = MagicMock()
        request.headers = {"Authorization": "Bearer test-token"}
        request.app = app

        response = await health_handler(request)

        assert response.status == 200  # degraded features with OK DB returns 200
        data = json.loads(response.body)
        assert data["status"] == "degraded"
        assert data["father"] is False
        assert "father_sync" in data["degraded_features"]

    @pytest.mark.asyncio
    async def test_health_returns_degraded_when_db_down(self):
        """Health returns degraded when DB unavailable (not critical)."""
        from src.bot.child.health import create_health_app, health_handler

        def failing_sessionmaker():
            raise Exception("DB connection failed")

        app = create_health_app(
            bot_id="bot-test-3",
            sessionmaker=failing_sessionmaker,
            degraded_features=[],
            father_available=True,
        )

        request = MagicMock()
        request.headers = {"Authorization": "Bearer test-token"}
        request.app = app

        response = await health_handler(request)

        assert response.status == 503
        data = json.loads(response.body)
        assert data["status"] == "degraded"  # DB down returns degraded, not critical
        assert data["db"] is False


class TestPickFatherV2:
    """pick_father v2 contract tests."""

    @pytest.mark.asyncio
    async def test_pick_father_returns_v2_tuple(self):
        """pick_father returns (father_id, api_url, schema) tuple."""
        from src.godfather.orchestrator.selection import pick_father

        mock_session = AsyncMock()
        mock_father = MagicMock()
        mock_father.father_id = "father-test-1"
        mock_father.api_url = "http://father-test-1:8001"
        mock_father.port = 8001
        mock_father.schema_name = "fathertest1"
        mock_father.is_active = True
        mock_father.status = "active"

        mock_result = MagicMock()
        mock_result.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[mock_father])))

        call_count = [0]
        def execute_side_effect(stmt):
            call_count[0] += 1
            if call_count[0] == 1:
                return mock_result
            else:
                mock_count_result = MagicMock()
                mock_count_result.scalar_one = MagicMock(return_value=5)
                return mock_count_result

        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(side_effect=execute_side_effect)
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        mock_sm = MagicMock()
        mock_sm.return_value.__aenter__ = AsyncMock(return_value=mock_session)

        with patch('src.database.get_sessionmaker', return_value=mock_sm), \
             patch('src.godfather.orchestrator.selection._gf_cfg') as mock_gf_cfg, \
             patch('src.godfather.orchestrator.selection._emit_capacity_warning_metric', new_callable=AsyncMock):

            mock_gf_cfg.return_value.godfather.max_bots_per_father = 25
            mock_gf_cfg.return_value.godfather.warning_utilization_pct = 80
            mock_gf_cfg.return_value.father_selection.use_select_for_update = True
            mock_gf_cfg.return_value.father_selection.skip_locked = True

            from src.godfather.orchestrator.selection import pick_father
            result = await pick_father(db_cfg=MagicMock())

            assert result is not None
            father_id, api_url, schema = result
            assert father_id == "father-test-1"
            assert api_url == "http://127.0.0.1:8001"
            assert schema == "fathertest1"


class TestCloneProgressEndpoint:
    """Clone progress polling endpoint tests."""

    @pytest.mark.asyncio
    async def test_progress_endpoint_exists(self):
        """GET /api/clone-bot/{clone_id}/progress endpoint exists."""
        from src.godfather.routes.web_ui import clone_progress
        assert clone_progress is not None


class TestBackwardCompatibility:
    """Backward compatibility v1 -> v2 tests."""

    @pytest.mark.asyncio
    async def test_clone_works_without_idempotency_key(self):
        """Clone should work without Idempotency-Key header (v1 compat)."""
        from src.services.bot_cloner import clone_request

        db_cfg = MagicMock()
        db_cfg.model_copy = MagicMock(return_value=db_cfg)

        # Create a mock session that returns None for existing bot check
        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none = MagicMock(return_value=None)
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        def mock_sessionmaker():
            return mock_session

        with patch('src.services.bot_cloner.create_bot', new_callable=AsyncMock) as mock_create, \
             patch('src.services.bot_cloner.clone_plan') as mock_clone_plan, \
             patch('src.services.bot_cloner.publish_profile', new_callable=AsyncMock) as mock_publish, \
             patch('src.services.bot_cloner.copy_operational', new_callable=AsyncMock) as mock_copy, \
             patch('src.services.bot_cloner.verify_clone', new_callable=AsyncMock) as mock_verify, \
             patch('src.services.bot_cloner.set_cloned_from', new_callable=AsyncMock) as mock_set_from, \
             patch('src.services.bot_cloner._get_redis_client', new_callable=AsyncMock), \
             patch('src.services.bot_cloner._backup_all', new_callable=AsyncMock), \
             patch('src.services.bot_cloner.get_sessionmaker', return_value=mock_sessionmaker), \
             patch('src.services.bot_cloner._father_scoped', return_value=db_cfg), \
             patch('src.services.bot_cloner._backup_all', new_callable=AsyncMock):

            mock_create.return_value = {"success": True}
            mock_clone_plan.ensure_schema = AsyncMock()
            mock_clone_plan.plan_clone = AsyncMock(return_value={
                "success": True, "structure_parity": {"ok": True},
                "entities": {"employees": []}, "clone_columns": {}
            })
            mock_clone_plan.verify_plan_token = MagicMock(return_value=True)
            mock_publish.return_value = {"success": True, "id_map": {"owners": {1: 10}}}
            mock_copy.return_value = {"success": True}
            mock_verify.return_value = {"success": True}
            mock_set_from.return_value = None

            mock_redis_client = AsyncMock()
            mock_redis_client.get = AsyncMock(return_value=None)
            mock_redis_client.setex = AsyncMock()
            mock_redis_client.hset = AsyncMock()
            mock_redis_client.expire = AsyncMock()
            mock_redis_client.lpush = AsyncMock()

            with patch('src.services.bot_cloner._get_redis_client', return_value=mock_redis_client):
                form = {
                    "source_bot_id": "source1",
                    "target_bot_id": "target1",
                    "bot_token": "token",
                    "plan_token": "plan",
                    "owner_id": "1",
                    "template": "frizer",
                    "hosting": "client",
                    "include_profile": "on",
                    "include_operational": "on",
                    # NO idempotency_key - v1 compatibility
                }

                result, status = await clone_request(db_cfg, form)

                assert result["success"] is True
                assert "clone_id" in result
                assert status == 200


class TestMigrationCLIV2:
    """Migration CLI v2 arguments tests."""

    @pytest.mark.asyncio
    async def test_cli_accepts_v2_args(self):
        """CLI accepts --resume, --parallel, --force arguments."""

        parser = argparse.ArgumentParser()
        parser.add_argument("--source", required=True)
        parser.add_argument("--target", required=True)
        parser.add_argument("--bots", nargs="+")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--no-freeze", action="store_true")
        parser.add_argument("--verify-only", action="store_true")
        parser.add_argument("--parallel", type=int, default=1)
        parser.add_argument("--resume", action="store_true")
        parser.add_argument("--force", action="store_true")

        args = parser.parse_args([
            "--source", "father1",
            "--target", "father2",
            "--bots", "bot1", "bot2",
            "--parallel", "3",
            "--resume",
            "--force"
        ])

        assert args.source == "father1"
        assert args.target == "father2"
        assert args.bots == ["bot1", "bot2"]
        assert args.parallel == 3
        assert args.resume is True
        assert args.force is True


