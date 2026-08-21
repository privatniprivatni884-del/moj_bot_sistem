from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.services import godfather_forwarder as gf


class _Res:
    def __init__(self, rows=None, scalars=None):
        self._rows = rows or []
        self._scalars = scalars or []

    def all(self):
        return self._rows

    def scalars(self):
        s = MagicMock()
        s.all.return_value = self._scalars
        return s


def _fr():
    fr = MagicMock()
    fr.child_bot_id = "frizer-e123"
    fr.request_type = "cancel_deadline"
    fr.description = "d"
    fr.is_sent_to_godfather = False
    fr.id = 1
    return fr


def _app_with_db():
    app = MagicMock()
    app.get.return_value = MagicMock()
    return app


def _father_sm(session):
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    return MagicMock(return_value=cm)


@pytest.mark.asyncio
async def test_api_payload_contains_template():
    app = _app_with_db()
    payloads: list = []

    async def _post(url, key, data):
        payloads.append(data)
        return True

    session = MagicMock()
    session.commit = AsyncMock()
    session.execute = AsyncMock(
        side_effect=[
            _Res(rows=[("frizer-e123", "frizer")]),
            _Res(scalars=[_fr()]),
        ]
    )

    with (
        patch.object(gf, "_load_config", lambda a: None),
        patch.object(gf, "get_sessionmaker", return_value=_father_sm(session)),
        patch.object(gf, "post_feature_request", new=_post),
    ):
        results = await gf.forward_pending_feature_requests(app)

    assert results == [{"id": 1, "success": True, "method": "api"}]
    assert payloads[0]["template"] == "frizer"


@pytest.mark.asyncio
async def test_unknown_bot_gets_empty_template():
    app = _app_with_db()
    payloads: list = []

    async def _post(url, key, data):
        payloads.append(data)
        return True

    session = MagicMock()
    session.commit = AsyncMock()
    session.execute = AsyncMock(
        side_effect=[
            _Res(rows=[]),
            _Res(scalars=[_fr()]),
        ]
    )

    with (
        patch.object(gf, "_load_config", lambda a: None),
        patch.object(gf, "get_sessionmaker", return_value=_father_sm(session)),
        patch.object(gf, "post_feature_request", new=_post),
    ):
        await gf.forward_pending_feature_requests(app)

    assert payloads[0]["template"] == ""


@pytest.mark.asyncio
async def test_db_fallback_passes_template():
    app = _app_with_db()

    async def _post(url, key, data):
        return False

    session = MagicMock()
    session.commit = AsyncMock()
    session.execute = AsyncMock(
        side_effect=[
            _Res(rows=[("frizer-e123", "frizer")]),
            _Res(scalars=[_fr()]),
        ]
    )

    added: list = []
    gf_session = MagicMock()
    gf_session.add = added.append
    gf_session.commit = AsyncMock()
    gf_cm = AsyncMock()
    gf_cm.__aenter__.return_value = gf_session

    with (
        patch.object(gf, "_load_config", lambda a: None),
        patch.object(gf, "get_sessionmaker", return_value=_father_sm(session)),
        patch.object(gf, "post_feature_request", new=_post),
        patch.object(
            gf, "get_godfather_sessionmaker", return_value=MagicMock(return_value=gf_cm)
        ),
    ):
        results = await gf.forward_pending_feature_requests(app)

    assert results[0]["success"] is True
    assert added[0].template == "frizer"
