"""F6-8: stop_managed_fathers — SIGTERM cleanup verification."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.godfather import orchestrator as orch


def _proc_mock(alive: bool):
    p = AsyncMock()
    p.returncode = None if alive else 1
    p.terminate = MagicMock()
    p.kill = MagicMock()
    p.wait = AsyncMock(return_value=0)
    return p


@pytest.mark.asyncio
async def test_stop_managed_fathers_terminates_processes(monkeypatch):
    """stop_managed_fathers sends SIGTERM to managed father processes."""
    proc = _proc_mock(alive=True)

    async def fake_wait_for(coro, timeout=None):
        return await coro

    monkeypatch.setattr(orch.asyncio, "wait_for", fake_wait_for)
    rows = []
    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.commit = AsyncMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    session.execute = AsyncMock(return_value=result)
    ctx.__aenter__.return_value = session
    monkeypatch.setattr(orch, "get_sessionmaker", lambda cfg: sm)

    app = {"db_cfg": MagicMock(), "_father_procs": {"father2": proc}}
    await orch.stop_managed_fathers(app)
    proc.terminate.assert_called_once()
    proc.wait.assert_called_once()


@pytest.mark.asyncio
async def test_stop_managed_fathers_kills_after_timeout(monkeypatch):
    """stop_managed_fathers sends SIGKILL after 5s timeout."""
    proc = _proc_mock(alive=True)

    async def fake_wait_for(coro, timeout=None):
        raise asyncio.TimeoutError()

    monkeypatch.setattr(orch.asyncio, "wait_for", fake_wait_for)
    rows = []
    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.commit = AsyncMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    session.execute = AsyncMock(return_value=result)
    ctx.__aenter__.return_value = session
    monkeypatch.setattr(orch, "get_sessionmaker", lambda cfg: sm)

    app = {"db_cfg": MagicMock(), "_father_procs": {"father2": proc}}
    await orch.stop_managed_fathers(app)
    proc.terminate.assert_called_once()
    proc.kill.assert_called_once()


@pytest.mark.asyncio
async def test_stop_managed_fathers_updates_status_to_stopped(monkeypatch):
    """stop_managed_fathers updates FatherRegistry status to 'stopped'."""
    proc = _proc_mock(alive=False)  # already dead, no terminate/wait needed

    async def fake_wait_for(coro, timeout=None):
        return await coro

    monkeypatch.setattr(orch.asyncio, "wait_for", fake_wait_for)

    mock_father1 = MagicMock()
    mock_father1.father_id = "father1"
    mock_father1.status = "active"
    mock_father1.managed_by = "orchestrator"

    mock_father2 = MagicMock()
    mock_father2.father_id = "father2"
    mock_father2.status = "starting"
    mock_father2.managed_by = "orchestrator"

    rows = [mock_father1, mock_father2]

    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.commit = AsyncMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    session.execute = AsyncMock(return_value=result)
    ctx.__aenter__.return_value = session
    monkeypatch.setattr(orch, "get_sessionmaker", lambda cfg: sm)

    app = {"db_cfg": MagicMock(), "_father_procs": {}}
    await orch.stop_managed_fathers(app)

    assert mock_father1.status == "stopped"
    assert mock_father2.status == "stopped"
    session.commit.assert_called_once()
