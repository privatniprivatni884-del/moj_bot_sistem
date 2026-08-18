from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import make_mocked_request


def _route_app() -> dict:
    return {"db_cfg": MagicMock()}


async def test_visit_metrics_returns_aggregated():
    from src.father.routes.visit_metrics import visit_metrics

    request = make_mocked_request(
        method="GET",
        path="/api/visit-metrics?start=2026-07-15&end=2026-07-20",
        headers={"X-API-Key": "valid-key"},
        app=_route_app(),
    )
    payload = {"per_bot": [], "totals": {"bots": 0, "visited_clients": 0, "visited_not_booked": 0}}
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
        patch("src.father.routes.visit_metrics.compute_visit_metrics", new=AsyncMock(return_value=payload)),
        patch("src.father.routes.visit_metrics.get_sessionmaker"),
    ):
        resp = await visit_metrics(request)
    assert resp.status == 200
    body = json.loads(resp.body)
    assert body["totals"]["visited_not_booked"] == 0
    assert body["start"] == "2026-07-15"
    assert body["end"] == "2026-07-20"


async def test_visit_metrics_invalid_date_400():
    from src.father.routes.visit_metrics import visit_metrics

    request = make_mocked_request(
        method="GET",
        path="/api/visit-metrics?start=nije-datum",
        headers={"X-API-Key": "valid-key"},
        app=_route_app(),
    )
    with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
        resp = await visit_metrics(request)
    assert resp.status == 400
    body = json.loads(resp.body)
    assert "invalid date" in body["error"]


async def test_visit_metrics_invalid_end_400():
    from src.father.routes.visit_metrics import visit_metrics

    request = make_mocked_request(
        method="GET",
        path="/api/visit-metrics?end=nije-datum",
        headers={"X-API-Key": "valid-key"},
        app=_route_app(),
    )
    with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
        resp = await visit_metrics(request)
    assert resp.status == 400
    body = json.loads(resp.body)
    assert "invalid date" in body["error"]


async def test_visit_metrics_end_before_start_400():
    from src.father.routes.visit_metrics import visit_metrics

    request = make_mocked_request(
        method="GET",
        path="/api/visit-metrics?start=2026-08-31&end=2026-08-01",
        headers={"X-API-Key": "valid-key"},
        app=_route_app(),
    )
    with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
        resp = await visit_metrics(request)
    assert resp.status == 400
    body = json.loads(resp.body)
    assert "end must be >= start" in body["error"]


async def test_visit_metrics_db_not_configured_500():
    from src.father.routes.visit_metrics import visit_metrics

    request = make_mocked_request(
        method="GET",
        path="/api/visit-metrics",
        headers={"X-API-Key": "valid-key"},
        app={},
    )
    with patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}):
        resp = await visit_metrics(request)
    assert resp.status == 500
