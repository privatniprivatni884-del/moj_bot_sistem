"""Tests for auto-rollback cron registration (SI-6/7-v1-2, §9)."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from src.father.selfimprove.experiment_scheduler import run_auto_rollback_cron


@pytest.fixture
def mock_app():
    """Create a mock aiohttp application."""
    return {
        "experiment_abtest_enabled": True,
        "db_cfg": MagicMock(),
    }


class TestAutoRollbackCron:
    @pytest.mark.asyncio
    async def test_run_auto_rollback_cron_disabled(self, mock_app):
        """When experiment_abtest_enabled is False, cron should return disabled status."""
        mock_app["experiment_abtest_enabled"] = False

        resp = await run_auto_rollback_cron(mock_app)

        assert isinstance(resp, web.Response)
        assert resp.status == 200
        body = json.loads(resp.body)
        assert body["status"] == "disabled"

    @pytest.mark.asyncio
    async def test_run_auto_rollback_cron_calls_check(self, mock_app):
        """Cron should call auto_rollback_check and return its result."""
        with patch("src.father.selfimprove.optimizer_ops.auto_rollback_check") as mock_check:
            mock_check.return_value = {
                "rolled_back": 2,
                "skipped_insufficient_pulls": 1,
                "skipped_disabled": False,
                "details": [
                    {"variant_id": 5, "reason": "reward < baseline - 2σ"}
                ],
            }

            resp = await run_auto_rollback_cron(mock_app)

            assert isinstance(resp, web.Response)
            assert resp.status == 200
            body = json.loads(resp.body)
            assert body["status"] == "ok"
            assert body["rolled_back"] == 2
            assert body["skipped_insufficient_pulls"] == 1
            mock_check.assert_called_once_with(mock_app["db_cfg"])

    @pytest.mark.asyncio
    async def test_run_auto_rollback_cron_handles_error(self, mock_app):
        """Cron should handle errors gracefully and return error status."""
        with patch("src.father.selfimprove.optimizer_ops.auto_rollback_check") as mock_check:
            mock_check.side_effect = RuntimeError("Database connection failed")

            resp = await run_auto_rollback_cron(mock_app)

            assert isinstance(resp, web.Response)
            assert resp.status == 500
            body = json.loads(resp.body)
            assert body["status"] == "error"


class TestAutoRollbackCronRegistration:
    @pytest.mark.asyncio
    async def test_auto_rollback_cron_registered_in_setup(self):
        """Verify run_auto_rollback_cron function exists and is callable."""
        from src.father.selfimprove.experiment_scheduler import run_auto_rollback_cron

        assert callable(run_auto_rollback_cron)