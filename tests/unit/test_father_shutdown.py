# tests/unit/test_father_shutdown.py
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch


async def test_deregister_father_self_updates_registry():
    from src.bot.father import _deregister_father_self

    app = MagicMock()
    app.get.side_effect = lambda k: {
        "father_id": "father1",
        "port": 8001,
        "db_cfg": MagicMock()
    }.get(k)

    mock_session = AsyncMock()
    mock_sm_cm = AsyncMock()
    mock_sm_cm.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sm_cm.__aexit__ = AsyncMock(return_value=False)

    mock_sm = MagicMock()
    mock_sm.return_value = mock_sm_cm

    with patch('src.bot.father.get_sessionmaker', return_value=mock_sm):
        await _deregister_father_self(app)

    # Verify UPDATE executed
    mock_session.execute.assert_awaited_once()
    mock_session.commit.assert_awaited_once()


async def test_deregister_father_self_early_return_when_missing_config():
    from src.bot.father import _deregister_father_self

    app = MagicMock()
    app.get.return_value = None  # Missing father_id, port, db_cfg

    with patch('src.bot.father.get_sessionmaker') as mock_sm:
        await _deregister_father_self(app)

    mock_sm.assert_not_called()


async def test_on_shutdown_cancels_tasks():
    from src.bot.father import _on_shutdown

    app = MagicMock()

    # Mock background tasks
    async def mock_task():
        pass

    bg_task = asyncio.create_task(mock_task())
    bg_task.cancel = MagicMock()
    scheduler_task = asyncio.create_task(mock_task())
    scheduler_task.cancel = MagicMock()

    app.get.side_effect = lambda k, default=None: {
        "father_id": "father1",
        "port": 8001,
        "db_cfg": MagicMock(),
        "_bg_tasks": [bg_task],
        "_scheduler_tasks": [scheduler_task],
    }.get(k, default)

    mock_session = AsyncMock()
    mock_sm_cm = AsyncMock()
    mock_sm_cm.__aenter__ = AsyncMock(return_value=mock_session)
    mock_sm_cm.__aexit__ = AsyncMock(return_value=False)

    mock_sm = MagicMock()
    mock_sm.return_value = mock_sm_cm

    with patch('src.bot.father.get_sessionmaker', return_value=mock_sm):
        await _on_shutdown(app)

    # Verify tasks cancelled
    bg_task.cancel.assert_called_once()
    scheduler_task.cancel.assert_called_once()
