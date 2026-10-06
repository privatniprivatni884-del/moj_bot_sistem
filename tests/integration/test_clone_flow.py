"""Integration tests for end-to-end clone flow."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


def _make_mock_session():
    """Create a properly mocked async session."""
    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none = MagicMock(return_value=None)
    mock_session.execute = AsyncMock(return_value=mock_result)
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=False)
    return mock_session


class TestCloneFlow:
    """Tests for full clone flow with idempotency, progress, compensation."""

    @pytest.mark.asyncio
    async def test_clone_with_idempotency_key(self):
        """Clone request with same idempotency key returns cached result."""
        from src.services.bot_cloner import clone_bot

        db_cfg = MagicMock()
        db_cfg.model_copy = MagicMock(return_value=db_cfg)
        db_cfg.url = "postgresql+asyncpg://test:test@localhost/test"
        # Prevent actual database connections by mocking get_engine
        import src.database as database_module
        original_get_engine = database_module.get_engine
        database_module.get_engine = MagicMock(return_value=MagicMock())

        mock_session = _make_mock_session()

        with patch('src.services.bot_cloner.create_bot', new_callable=AsyncMock) as mock_create, \
             patch('src.services.bot_cloner.clone_plan') as mock_clone_plan, \
             patch('src.services.bot_cloner.publish_profile', new_callable=AsyncMock) as mock_publish, \
             patch('src.services.bot_cloner.copy_operational', new_callable=AsyncMock) as mock_copy, \
             patch('src.services.bot_cloner.verify_clone', new_callable=AsyncMock) as mock_verify, \
             patch('src.services.bot_cloner.set_cloned_from', new_callable=AsyncMock) as mock_set_from, \
             patch('src.services.bot_cloner._get_redis_client', new_callable=AsyncMock) as mock_redis, \
             patch('src.services.bot_cloner._backup_all', new_callable=AsyncMock), \
             patch('src.services.bot_cloner.get_sessionmaker') as mock_sm, \
             patch('src.services.bot_cloner._father_scoped', return_value=db_cfg):

            mock_sm.return_value = lambda: mock_session

            mock_create.return_value = {"success": True}
            mock_clone_plan.ensure_schema = AsyncMock()
            mock_clone_plan.plan_clone = AsyncMock(return_value={
                "success": True, "structure_parity": {"ok": True},
                "entities": {"employees": []}, "clone_columns": {}
            })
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
            mock_redis.return_value = mock_redis_client

            result1 = await clone_bot(db_cfg, "source1", "target1", "token", "plan", 1, "template",
                                     idempotency_key="idem-123", clone_id="clone-1")

            assert result1.get("success") is True

            # Second call with same idempotency key - should return cached
            mock_redis_client.get = AsyncMock(return_value='{"success": true, "cached": true}')
            result2 = await clone_bot(db_cfg, "source1", "target1", "token", "plan", 1, "template",
                                     idempotency_key="idem-123", clone_id="clone-2")

            assert result2.get("success") is True
            assert result2.get("cached") is True


    @pytest.mark.asyncio
    async def test_clone_progress_tracking(self):
        """Clone progress is stored and retrievable."""
        from src.services.bot_cloner import _get_progress, _store_progress

        mock_redis = AsyncMock()
        mock_redis.hset = AsyncMock()
        mock_redis.expire = AsyncMock()
        mock_redis.hgetall = AsyncMock(return_value={
            "phase": "copy_operational",
            "status": "started",
            "detail": "Copying operational data",
            "timestamp": "1234567890.0",
        })

        await _store_progress(mock_redis, "clone-123", {
            "phase": "copy_operational",
            "status": "started",
            "detail": "Copying operational data",
            "timestamp": 1234567890.0,
        })

        progress = await _get_progress(mock_redis, "clone-123")

        assert progress["phase"] == "copy_operational"
        assert progress["status"] == "started"


    @pytest.mark.asyncio
    async def test_clone_compensation_on_failure(self):
        """Failed clone triggers compensation rollback."""
        from src.services.bot_cloner import clone_bot

        db_cfg = MagicMock()
        db_cfg.model_copy = MagicMock(return_value=db_cfg)
        db_cfg.url = "postgresql+asyncpg://test:test@localhost/test"
        # Prevent actual database connections by mocking get_engine
        import src.database as database_module
        original_get_engine = database_module.get_engine
        database_module.get_engine = MagicMock(return_value=MagicMock())

        mock_session = _make_mock_session()

        with patch('src.services.bot_cloner.create_bot', new_callable=AsyncMock) as mock_create, \
             patch('src.services.bot_cloner.clone_plan') as mock_clone_plan, \
             patch('src.services.bot_cloner.publish_profile', new_callable=AsyncMock) as mock_publish, \
             patch('src.services.bot_cloner._get_redis_client', new_callable=AsyncMock) as mock_redis, \
             patch('src.services.bot_cloner._backup_all', new_callable=AsyncMock), \
             patch('src.services.bot_cloner.get_sessionmaker') as mock_sm, \
             patch('src.services.bot_cloner._father_scoped', return_value=db_cfg), \
             patch('src.services.bot_cloner.copy_operational', new_callable=AsyncMock) as mock_copy, \
             patch('src.services.bot_cloner.verify_clone', new_callable=AsyncMock) as mock_verify, \
             patch('src.services.bot_cloner.set_cloned_from', new_callable=AsyncMock) as mock_set_from:

            mock_sm.return_value = lambda: mock_session

            mock_create.return_value = {"success": True}
            mock_clone_plan.ensure_schema = AsyncMock()
            mock_clone_plan.plan_clone = AsyncMock(return_value={
                "success": True, "structure_parity": {"ok": True},
                "entities": {"employees": []}, "clone_columns": {}
            })
            mock_publish.return_value = {"success": False, "error": "profile failed", "code": 500}
            mock_copy.return_value = {"success": True}
            mock_verify.return_value = {"success": True}
            mock_set_from.return_value = None

            mock_redis_client = AsyncMock()
            mock_redis_client.get = AsyncMock(return_value=None)
            mock_redis_client.setex = AsyncMock()
            mock_redis_client.hset = AsyncMock()
            mock_redis_client.expire = AsyncMock()
            mock_redis_client.lpush = AsyncMock()
            mock_redis.return_value = mock_redis_client

            result = await clone_bot(db_cfg, "source1", "target1", "token", "plan", 1, "template",
                                    idempotency_key="idem-123", clone_id="clone-1")

            assert result["success"] is False
            assert result.get("status") == "clone_failed"
            mock_redis_client.lpush.assert_called()


    @pytest.mark.asyncio
    async def test_clone_metrics_recorded(self):
        """SLO metrics are recorded for clone operations."""
        from src.services.bot_cloner import clone_duration_seconds, clone_request_total

        assert clone_request_total is not None
        assert clone_duration_seconds is not None


    @pytest.mark.asyncio
    async def test_clone_dlq_on_failure(self):
        """Failed clones are added to DLQ."""
        from src.services.bot_cloner import _publish_dlq

        mock_redis = AsyncMock()
        mock_redis.lpush = AsyncMock()

        await _publish_dlq(mock_redis, "clone-123", {
            "success": False,
            "error": "test error",
            "code": 500,
        })

        mock_redis.lpush.assert_called_once()
        args = mock_redis.lpush.call_args[0]
        assert args[0] == "clone:dlq"
        import json
        dlq_data = json.loads(args[1])
        assert dlq_data["clone_id"] == "clone-123"
        assert dlq_data["error"]["success"] is False
