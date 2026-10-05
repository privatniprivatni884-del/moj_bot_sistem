"""F6-8: spawn_father — subprocess + health wait + cleanup pri neuspehu."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from src.godfather import orchestrator as orch


@pytest.fixture
def db_cfg():
    return SimpleNamespace(db_schema="godfather")


def _proc_mock(alive: bool):
    p = MagicMock()
    p.returncode = None if alive else 1
    p.terminate = MagicMock()
    p.kill = MagicMock()
    p.wait = AsyncMock(return_value=0)
    return p


@pytest.mark.asyncio
async def test_spawn_success_sets_active(db_cfg, monkeypatch):
    proc = _proc_mock(alive=True)
    monkeypatch.setattr(
        orch.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )

    async def fake_health_ok(url, **kw):
        return True

    monkeypatch.setattr(orch, "_wait_healthy", fake_health_ok)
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
    monkeypatch.setattr("src.database.get_sessionmaker", lambda cfg: sm)

    async def mock_wait_healthy(url, **kw):
        return True
    monkeypatch.setattr(orch, "_wait_healthy", mock_wait_healthy)

    got = await orch.spawn_father(db_cfg, "father1", "father")
    assert got["api_url"] == "http://127.0.0.1:8077"
    assert got["db_schema"].startswith("father")
    proc.terminate.assert_not_called()
    added = session.add.call_args[0][0]
    assert added.father_id.startswith("father")
    assert added.status == "starting"  # red iz blocka 1; aktivan se postavlja na row_mock-u
    assert row_mock.status == "active"
    assert added.managed_by == "orchestrator"


@pytest.mark.asyncio
async def test_spawn_failure_cleans_up(db_cfg, monkeypatch):
    proc = _proc_mock(alive=True)  # proces živ ali health nije prošao
    monkeypatch.setattr(
        orch.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )

    async def fake_health_no(url, **kw):
        return False

    monkeypatch.setattr(orch, "_wait_healthy", fake_health_no)
    monkeypatch.setattr(orch, "_free_port", lambda start=8001: 8078)
    deleted = []

    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.commit = AsyncMock()
    session.delete = AsyncMock(side_effect=lambda r: deleted.append(r))
    stale_row = MagicMock()
    r_count, r_exists, r_stale = MagicMock(), MagicMock(), MagicMock()
    r_count.scalar_one.return_value = 0
    r_exists.scalar_one_or_none.return_value = None
    r_stale.scalar_one_or_none.return_value = stale_row
    session.execute = AsyncMock(side_effect=[r_count, r_exists, r_stale])
    ctx.__aenter__.return_value = session
    monkeypatch.setattr("src.database.get_sessionmaker", lambda cfg: sm)

    with pytest.raises(orch.OrchestratorError):
        await orch.spawn_father(db_cfg, "father1", "father")
    proc.terminate.assert_called_once()
    assert deleted  # registar red obrisan


@pytest.mark.asyncio
async def test_stop_managed_fathers(db_cfg, monkeypatch):
    proc = _proc_mock(alive=True)

    async def fake_wait(coro=None, timeout=None):
        return None

    monkeypatch.setattr(orch.asyncio, "wait_for", fake_wait)
    rows = [MagicMock(status="active"), MagicMock(status="starting")]
    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.commit = AsyncMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    session.execute = AsyncMock(return_value=result)
    ctx.__aenter__.return_value = session
    monkeypatch.setattr("src.database.get_sessionmaker", lambda cfg: sm)

    app = {"db_cfg": db_cfg, "_father_procs": {"father2": proc}}
    await orch.stop_managed_fathers(app)
    proc.terminate.assert_called_once()
    assert app["_father_procs"] == {}
    assert rows[0].status == "stopped"
    assert rows[1].status == "stopped"  # dead/stopped filtrirani na SQL nivou


def test_free_port_skips_busy(monkeypatch):
    real_bind = __import__("socket").socket.bind

    busy = {8010}

    def fake_bind(self, addr):
        if addr[1] in busy:
            raise OSError("busy")
        return real_bind(self, addr)

    monkeypatch.setattr("socket.socket.bind", fake_bind)
    assert orch._free_port(start=8010) == 8011


def test_spawn_constants():
    assert orch.HEALTH_INTERVAL_S == 30
    assert orch.SPAWN_HEALTH_WAIT_S == 15


@pytest.mark.asyncio
async def test_spawn_failure_dead_process_no_terminate(db_cfg, monkeypatch):
    proc = _proc_mock(alive=False)  # proces već mrtav — terminate se ne zove
    monkeypatch.setattr(
        orch.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )

    async def fake_health_no(url, **kw):
        return False

    monkeypatch.setattr(orch, "_wait_healthy", fake_health_no)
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
    monkeypatch.setattr("src.database.get_sessionmaker", lambda cfg: sm)

    with pytest.raises(orch.OrchestratorError):
        await orch.spawn_father(db_cfg, "father1", "father")
    proc.terminate.assert_not_called()
