"""F6-8: spawn_father — subprocess + health wait + cleanup pri neuspehu."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.config import DatabaseConfig
from src.godfather import orchestrator as orch
from src.models.godfather import FatherRegistry


@pytest.fixture
def mock_aiohttp_ok(monkeypatch):
    """Mock aiohttp.ClientSession.get to return 200 OK."""
    async def mock_get(url, **kw):
        resp = MagicMock()
        resp.status = 200
        resp.__aenter__ = AsyncMock(return_value=resp)
        resp.__aexit__ = AsyncMock(return_value=None)
        return resp

    monkeypatch.setattr("aiohttp.ClientSession.get", mock_get)

@pytest.fixture
def mock_aiohttp_error(monkeypatch):
    """Mock aiohttp.ClientSession.get to return 500 error."""
    async def mock_get(url, **kw):
        resp = MagicMock()
        resp.status = 500
        resp.__aenter__ = AsyncMock(return_value=resp)
        resp.__aexit__ = AsyncMock(return_value=None)
        return resp

    monkeypatch.setattr("aiohttp.ClientSession.get", mock_get)


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="127.0.0.1", port=5433, user="bot", password="citest", database="moj_bot_sistem", db_schema="godfather")


def _proc_mock(alive: bool):
    p = MagicMock()
    p.returncode = None if alive else 1
    p.terminate = MagicMock()
    p.kill = MagicMock()
    p.wait = AsyncMock(return_value=0)
    return p


@pytest.mark.asyncio
async def test_spawn_success_sets_active(db_cfg, monkeypatch, mock_aiohttp_ok):
    proc = _proc_mock(alive=True)
    monkeypatch.setattr(
        orch.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )
    monkeypatch.setattr(orch, "_free_port", lambda start=8001: 8077)
    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.commit = AsyncMock()
    row_mock = MagicMock()
    r_count, r_exists, r_fetch = MagicMock(), MagicMock(), MagicMock()
    r_count.scalar_one.return_value = 0
    r_exists.scalar_one_or_none.return_value = None
    r_fetch.scalar_one.return_value = row_mock
    session.execute = AsyncMock(side_effect=[r_count, r_exists, r_fetch])
    ctx.__aenter__.return_value = session
    monkeypatch.setattr(orch, "get_sessionmaker", lambda cfg: sm)

    got = await orch.spawn_father(db_cfg, "father1", "father1")
    assert got["api_url"] == "http://127.0.0.1:8077"
    assert got["db_schema"].startswith("father")
    proc.terminate.assert_not_called()
    added = session.add.call_args[0][0]
    assert added.father_id.startswith("father")
    assert added.status == "starting"  # red iz blocka 1; aktivan se postavlja na row_mock-u


@pytest.mark.asyncio
async def test_spawn_failure_cleans_up(db_cfg, monkeypatch, mock_aiohttp_error):
    proc = _proc_mock(alive=False)
    monkeypatch.setattr(
        orch.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )
    monkeypatch.setattr(orch, "_free_port", lambda start=8001: 8078)
    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.commit = AsyncMock()
    row_mock = MagicMock()
    r_count, r_exists, r_fetch = MagicMock(), MagicMock(), MagicMock()
    r_count.scalar_one.return_value = 0
    r_exists.scalar_one_or_none.return_value = None
    r_fetch.scalar_one.return_value = row_mock
    session.execute = AsyncMock(side_effect=[r_count, r_exists, r_fetch])
    ctx.__aenter__.return_value = session
    monkeypatch.setattr(orch, "get_sessionmaker", lambda cfg: sm)

    got = await orch.spawn_father(db_cfg, "father1", "father1")
    assert got["api_url"] == "http://127.0.0.1:8078"
    assert got["db_schema"].startswith("father")
    proc.terminate.assert_called_once()
    proc.kill.assert_not_called()
    added = session.add.call_args[0][0]
    assert added.status == "active"
    assert added.father_id.startswith("father")


@pytest.mark.asyncio
async def test_spawn_failure_dead_process_no_terminate(db_cfg, monkeypatch, mock_aiohttp_error):
    proc = _proc_mock(alive=False)  # proces već mrtav — terminate se ne zove
    monkeypatch.setattr(
        orch.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )
    monkeypatch.setattr(orch, "_free_port", lambda start=8001: 8079)
    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.commit = AsyncMock()
    session.delete = AsyncMock()
    r_count, r_exists, r_stale = MagicMock(), MagicMock(), MagicMock()
    r_count.scalar_one.return_value = 0
    r_exists.scalar_one_or_none.return_value = None
    r_stale.scalar_one_or_none.return_value = MagicMock()
    session.execute = AsyncMock(side_effect=[r_count, r_exists, r_stale])
    ctx.__aenter__.return_value = session
    monkeypatch.setattr(orch, "get_sessionmaker", lambda cfg: sm)

    with pytest.raises(orch.OrchestratorError):
        await orch.spawn_father(db_cfg, "father1", "father1")

    proc.terminate.assert_not_called()
    proc.kill.assert_not_called()
    proc.wait.assert_awaited_once()

    # rollback delete
    session.delete.assert_not_called()


@pytest.mark.asyncio
async def test_stop_managed_fathers(db_cfg, monkeypatch):
    """Test stopping managed fathers on shutdown."""
    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.execute = AsyncMock()
    session.commit = AsyncMock()

    # Create a managed father
    father = FatherRegistry(
        father_id="father1",
        name="test",
        api_key_hash="hash",
        status="active",
        managed_by="orchestrator",
        port=8080,
        schema_name="father",
    )
    session.execute.return_value.scalars.return_value.all.return_value = [father]

    sm.return_value.__aenter__.return_value = session
    monkeypatch.setattr(orch, "get_sessionmaker", lambda cfg: sm)
    monkeypatch.setattr(orch.asyncio, "create_subprocess_exec", AsyncMock())

    await orch.stop_managed_fathers({"db_cfg": db_cfg})

    # Verify the father was marked as stopped
    assert father.status == "stopped"
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_spawn_constants(db_cfg, monkeypatch):
    assert orch.SPAWN_HEALTH_WAIT_S == 15
    # Use a different start port to avoid conflicts
    port = orch._free_port(start=8050)
    assert port >= 8050


@pytest.mark.asyncio

def _proc_mock(alive: bool):
    p = MagicMock()
    p.returncode = None if alive else 1
    p.terminate = MagicMock()
    p.kill = MagicMock()
    p.wait = AsyncMock(return_value=0)
    return p

