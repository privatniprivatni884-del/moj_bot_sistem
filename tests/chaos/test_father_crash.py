"""Chaos tests for father crash scenarios - simplified."""

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestFatherCrashDuringClone:
    """Tests for clone behavior when father crashes."""

    @pytest.mark.asyncio
    async def test_clone_idempotency_on_father_restart(self):
        """After father restart, same idempotency key should return cached result."""
        from src.services.bot_cloner import clone_bot

        db_cfg = MagicMock()
        db_cfg.model_copy = MagicMock(return_value=db_cfg)

        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.scalar_one_or_none = MagicMock(return_value=None)
        mock_session.execute = AsyncMock(return_value=mock_result)
        mock_session.__aenter__ = AsyncMock(return_value=mock_session)
        mock_session.__aexit__ = AsyncMock(return_value=False)

        with patch('src.database.get_engine', return_value=MagicMock()), \
             patch('src.services.bot_cloner.create_bot', new_callable=AsyncMock) as mock_create, \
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
            cached_result = {"success": True, "clone_id": "clone-1"}
            mock_redis_client.get = AsyncMock(return_value=json.dumps(cached_result))
            mock_redis_client.setex = AsyncMock()
            mock_redis_client.hset = AsyncMock()
            mock_redis_client.expire = AsyncMock()
            mock_redis_client.lpush = AsyncMock()
            mock_redis.return_value = mock_redis_client

            result = await clone_bot(db_cfg, "source1", "target1", "token", "plan", 1, "template",
                                    idempotency_key="idem-recovery", clone_id="clone-1")

            assert result["success"] is True
            assert result["clone_id"] == "clone-1"  # Returns cached result


class TestFatherCrashDuringMigration:
    """Tests for migration behavior when father crashes."""

    @pytest.mark.asyncio
    async def test_migration_child_schema_connection_error(self):
        """Migration should handle connection errors gracefully."""
        from src.services.migration import migrate_child_schema

        db_cfg = MagicMock()

        with patch('src.services.migration.build_clone_plan') as mock_build:
            mock_build.side_effect = ConnectionError("Father unreachable")

            try:
                await migrate_child_schema(db_cfg, "src", "dst", "bot1", dry_run=False)
                assert False, "Should have raised"
            except ConnectionError:
                pass  # Expected
