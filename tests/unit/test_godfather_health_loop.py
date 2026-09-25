from __future__ import annotations

import pytest
from unittest.mock import AsyncMock, MagicMock, patch
from aiohttp import web
from aiohttp.test_utils import TestServer, TestClient

from src.bot.godfather import create_app


@pytest.fixture
def mock_db():
    """Mock database initialization."""
    with patch("src.bot.godfather._init_db", AsyncMock()) as mock_init_db:
        with patch("src.bot.godfather._close_db", AsyncMock()):
            with patch("src.bot.godfather._init_db_sync") as mock_init_db_sync:
                mock_init_db_sync.return_value = None
                yield mock_init_db


@pytest.mark.asyncio
async def test_health_loop_started_on_app_startup(mock_db):
    """health_loop starts as background task on app startup."""
    with patch("src.bot.godfather.health_loop", AsyncMock()) as mock_loop:
        app = create_app()
        # Simulate startup
        for coro in app.on_startup:
            await coro(app)
        
        mock_loop.assert_called_once()
        # Verify task was created and stored


@pytest.mark.asyncio
async def test_health_loop_stopped_on_app_shutdown(mock_db):
    """health_loop cancelled on app shutdown."""
    with patch("src.bot.godfather.health_loop", AsyncMock()) as mock_loop:
        with patch("src.bot.godfather.stop_managed_fathers", AsyncMock()):
            app = create_app()
            for coro in app.on_startup:
                await coro(app)
            
            task = app.get("_health_loop_task")
            assert task is not None
            
            for coro in app.on_cleanup:
                await coro(app)
            
            # Task should be cancelled
            assert task.cancelled() or task.done()


@pytest.mark.asyncio
async def test_stop_managed_fathers_called_on_shutdown(mock_db):
    """stop_managed_fathers called on app shutdown."""
    with patch("src.bot.godfather.stop_managed_fathers", AsyncMock()) as mock_stop:
        app = create_app()
        for coro in app.on_startup:
            await coro(app)
        
        for coro in app.on_cleanup:
            await coro(app)
        
        mock_stop.assert_called_once()
