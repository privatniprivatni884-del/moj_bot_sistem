from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.father.observability.pushgateway import push_job_metrics


@pytest.mark.asyncio
async def test_push_job_metrics_posts_when_configured():
    env = {"PUSHGATEWAY_URL": "http://pg:9091"}
    mock_put = AsyncMock()
    with patch("src.father.observability.pushgateway.os.environ", env):
        with patch("aiohttp.ClientSession.put", mock_put):
            await push_job_metrics("bandit_persist", True, 0.5)
    mock_put.assert_called()
    args = mock_put.call_args[0][0]
    assert "moj_bot_sistem" in args and "bandit_persist" in args


@pytest.mark.asyncio
async def test_push_job_metrics_noop_when_not_configured():
    env = {"PUSHGATEWAY_URL": ""}
    mock_put = AsyncMock()
    with patch("src.father.observability.pushgateway.os.environ", env):
        with patch("aiohttp.ClientSession.put", mock_put):
            await push_job_metrics("bandit_persist", True, 0.5)
    mock_put.assert_not_called()
