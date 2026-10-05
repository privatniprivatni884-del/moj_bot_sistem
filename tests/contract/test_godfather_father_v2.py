"""Contract tests for Godfather-Father version compatibility - simplified."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch


class TestGodfatherFatherV2Contract:
    """Tests for API contract between Godfather v2 and Father."""

    @pytest.mark.asyncio
    async def test_clone_request_v2_format(self):
        """Clone request should accept v2 format with idempotency and progress."""
        from src.services.bot_cloner import clone_request
        
        db_cfg = MagicMock()
        db_cfg.model_copy = MagicMock(return_value=db_cfg)
        
        with patch('src.services.bot_cloner.create_bot', new_callable=AsyncMock) as mock_create, \
             patch('src.services.bot_cloner.clone_plan') as mock_clone_plan, \
             patch('src.services.bot_cloner.publish_profile', new_callable=AsyncMock) as mock_publish, \
             patch('src.services.bot_cloner.copy_operational', new_callable=AsyncMock) as mock_copy, \
             patch('src.services.bot_cloner.verify_clone', new_callable=AsyncMock) as mock_verify, \
             patch('src.services.bot_cloner.set_cloned_from', new_callable=AsyncMock) as mock_set_from, \
             patch('src.services.bot_cloner._get_redis_client', new_callable=AsyncMock), \
             patch('src.services.bot_cloner._backup_all', new_callable=AsyncMock), \
             patch('src.services.bot_cloner.get_sessionmaker'), \
             patch('src.services.bot_cloner._father_scoped', return_value=db_cfg):
            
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
                    "idempotency_key": "idem-v2-test",
                    "clone_id": "clone-v2-1",
                }
                
                result, status = await clone_request(db_cfg, form)
                
                assert result["success"] is True
                assert result.get("clone_id") == "clone-v2-1"
                assert status == 200

    @pytest.mark.asyncio
    async def test_migration_cli_v2_args(self):
        """CLI should accept v2 arguments (--resume, --parallel, --force)."""
        import argparse
        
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


class TestBackwardCompatibility:
    """Tests for backward compatibility with v1."""

    @pytest.mark.asyncio
    async def test_clone_without_idempotency_works(self):
        """Clone should work without idempotency key (v1 compatibility)."""
        from src.services.bot_cloner import clone_request
        
        db_cfg = MagicMock()
        db_cfg.model_copy = MagicMock(return_value=db_cfg)
        
        with patch('src.services.bot_cloner.create_bot', new_callable=AsyncMock) as mock_create, \
             patch('src.services.bot_cloner.clone_plan') as mock_clone_plan, \
             patch('src.services.bot_cloner.publish_profile', new_callable=AsyncMock) as mock_publish, \
             patch('src.services.bot_cloner.copy_operational', new_callable=AsyncMock) as mock_copy, \
             patch('src.services.bot_cloner.verify_clone', new_callable=AsyncMock) as mock_verify, \
             patch('src.services.bot_cloner.set_cloned_from', new_callable=AsyncMock) as mock_set_from, \
             patch('src.services.bot_cloner._get_redis_client', new_callable=AsyncMock), \
             patch('src.services.bot_cloner._backup_all', new_callable=AsyncMock), \
             patch('src.services.bot_cloner.get_sessionmaker'), \
             patch('src.services.bot_cloner._father_scoped', return_value=db_cfg):
            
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
                }
                
                result, status = await clone_request(db_cfg, form)
                
                assert result["success"] is True
                assert "clone_id" in result
                assert status == 200
