# tests/unit/test_botops_integration.py
from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_botops_setup_creates_components():
    """Test that setup_botops creates the expected components."""
    from aiohttp import web

    from src.bot.father import setup_botops
    from src.father.botops.health_check import HealthChecker
    from src.father.botops.model_router import ModelRouter

    # Create a mock app
    app = web.Application()
    app["db_cfg"] = None  # No database for unit test

    # Mock the config file loading
    with patch("pathlib.Path.exists", return_value=False), \
         patch("toml.load", return_value={}):
        await setup_botops(app)

    # Verify components were created
    assert "botops_model_router" in app
    assert "botops_health_checker" in app
    assert "botops_config" in app
    assert isinstance(app["botops_model_router"], ModelRouter)
    assert isinstance(app["botops_health_checker"], HealthChecker)


@pytest.mark.asyncio
async def test_botops_cleanup_stops_health_checker():
    """Test that cleanup_botops stops the health checker."""
    from aiohttp import web

    from src.bot.father import cleanup_botops
    from src.father.botops.health_check import HealthChecker

    # Create a mock app with a health checker
    app = web.Application()
    mock_health_checker = AsyncMock(spec=HealthChecker)
    app["botops_health_checker"] = mock_health_checker

    await cleanup_botops(app)

    mock_health_checker.stop.assert_called_once()
