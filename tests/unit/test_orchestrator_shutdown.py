"""F6-8: stop_managed_fathers — graceful HTTP shutdown of father instances."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.godfather import orchestrator as orch
from src.godfather.orchestrator import health as health_mod


def _rows(*ports: int):
    return [MagicMock(status="active", port=port) for port in ports]


def _sm_with_rows(rows):
    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.commit = AsyncMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows
    session.execute = AsyncMock(return_value=result)
    ctx.__aenter__.return_value = session
    return sm, session


def _fake_aiohttp(posted: list[str], fail: bool = False):
    class _Response:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

    class _Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, timeout=None):
            if fail:
                raise OSError("connection refused")
            posted.append(url)
            return _Response()

    class _FakeAiohttp:
        @staticmethod
        def ClientTimeout(*args, **kwargs):  # noqa: N802 - imitira aiohttp API
            return None

        @staticmethod
        def ClientSession():  # noqa: N802 - imitira aiohttp API
            return _Session()

    return _FakeAiohttp


@pytest.mark.asyncio
async def test_stop_managed_fathers_posts_shutdown(monkeypatch):
    """stop_managed_fathers sends POST {url}/shutdown for every active father."""
    rows = _rows(8011, 8012)
    sm, session = _sm_with_rows(rows)
    monkeypatch.setattr(health_mod.database, "get_sessionmaker", lambda cfg: sm)

    posted: list[str] = []
    monkeypatch.setattr(health_mod, "aiohttp", _fake_aiohttp(posted))

    await orch.stop_managed_fathers({"db_cfg": MagicMock()})

    assert posted == [
        "http://127.0.0.1:8011/shutdown",
        "http://127.0.0.1:8012/shutdown",
    ]
    assert all(row.status == "stopped" for row in rows)
    assert all(row.is_active is False for row in rows)
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_stop_managed_fathers_survives_http_error(monkeypatch):
    """A failing HTTP call must not abort shutdown of the remaining fathers."""
    rows = _rows(8011)
    sm, session = _sm_with_rows(rows)
    monkeypatch.setattr(health_mod.database, "get_sessionmaker", lambda cfg: sm)

    posted: list[str] = []
    monkeypatch.setattr(health_mod, "aiohttp", _fake_aiohttp(posted, fail=True))

    await orch.stop_managed_fathers({"db_cfg": MagicMock()})

    assert posted == []  # poziv je pao, ali...
    assert rows[0].status == "stopped"  # ...red se i dalje označava kao ugašen
    assert rows[0].is_active is False
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_stop_managed_fathers_updates_status_to_stopped(monkeypatch):
    """stop_managed_fathers updates FatherRegistry status to 'stopped'."""
    mock_father1 = MagicMock()
    mock_father1.father_id = "father1"
    mock_father1.status = "active"
    mock_father1.managed_by = "orchestrator"
    mock_father1.port = 8011

    mock_father2 = MagicMock()
    mock_father2.father_id = "father2"
    mock_father2.status = "starting"
    mock_father2.managed_by = "orchestrator"
    mock_father2.port = 8012

    rows = [mock_father1, mock_father2]
    sm, session = _sm_with_rows(rows)
    monkeypatch.setattr(health_mod.database, "get_sessionmaker", lambda cfg: sm)
    monkeypatch.setattr(health_mod, "aiohttp", _fake_aiohttp([]))

    await orch.stop_managed_fathers({"db_cfg": MagicMock()})

    assert mock_father1.status == "stopped"
    assert mock_father2.status == "stopped"
    session.commit.assert_called_once()
