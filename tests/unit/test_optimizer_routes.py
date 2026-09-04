"""Tests for optimizer API routes (SI-6 §11).

Uses the repo-standard make_mocked_request pattern (not AioHTTPTestCase).
"""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import make_mocked_request


def _route_app() -> dict:
    return {"db_cfg": MagicMock()}


async def test_status_handler_200():
    from src.father.routes.optimizer import optimizer_status_handler

    request = make_mocked_request(
        method="GET",
        path="/optimizer/status",
        app=_route_app(),
    )
    config = {
        "weights": {"quality": 0.5, "latency": 0.2, "cost": 0.3},
        "budgets": {"max_cost": 0.10},
        "fallback_chain": ["gpt-4"],
        "prompt_version": {"version_id": 1},
    }
    with patch(
        "src.father.routes.optimizer.resolve_optimizer_config",
        new=AsyncMock(return_value=config),
    ):
        resp = await optimizer_status_handler(request)
    assert resp.status == 200
    body = json.loads(resp.body)
    assert body["status"] == "ok"
    assert body["config"]["weights"]["quality"] == 0.5


async def test_status_handler_500_on_error():
    from src.father.routes.optimizer import optimizer_status_handler

    request = make_mocked_request(
        method="GET",
        path="/optimizer/status",
        app=_route_app(),
    )
    with patch(
        "src.father.routes.optimizer.resolve_optimizer_config",
        new=AsyncMock(side_effect=RuntimeError("db down")),
    ):
        resp = await optimizer_status_handler(request)
    assert resp.status == 500
    body = json.loads(resp.body)
    assert body["status"] == "error"
    assert "db down" in body["error"]


async def test_override_handler_200():
    from src.father.routes.optimizer import optimizer_override_handler

    request = make_mocked_request(
        method="POST",
        path="/optimizer/override",
        app=_route_app(),
    )
    request.json = AsyncMock(return_value={"key": "reward_weights", "value": {"quality": 0.8}, "scope": "template", "scope_value": "faq"})
    with patch(
        "src.father.routes.optimizer.set_optimizer_config",
        new=AsyncMock(),
    ):
        resp = await optimizer_override_handler(request)
    assert resp.status == 200
    body = json.loads(resp.body)
    assert body["status"] == "ok"


async def test_override_handler_400_missing_key():
    from src.father.routes.optimizer import optimizer_override_handler

    request = make_mocked_request(
        method="POST",
        path="/optimizer/override",
        app=_route_app(),
    )
    request.json = AsyncMock(return_value={"value": 0.5})
    resp = await optimizer_override_handler(request)
    assert resp.status == 400
    body = json.loads(resp.body)
    assert body["status"] == "error"
    assert "key is required" in body["error"]


async def test_proposals_handler_200():
    from src.father.routes.optimizer import optimizer_proposals_handler

    request = make_mocked_request(
        method="GET",
        path="/optimizer/proposals",
        app=_route_app(),
    )
    proposal = MagicMock()
    proposal.id = 1
    proposal.risk_level = "low"
    proposal.change_type = "weight"
    proposal.target = "reward_weights"
    proposal.proposed_value = {"quality": 0.7}
    proposal.status = "pending"
    with patch(
        "src.father.routes.optimizer.list_pending_proposals",
        new=AsyncMock(return_value=[proposal]),
    ):
        resp = await optimizer_proposals_handler(request)
    assert resp.status == 200
    body = json.loads(resp.body)
    assert body["status"] == "ok"
    assert len(body["proposals"]) == 1
    assert body["proposals"][0]["id"] == 1


async def test_approve_handler_200():
    from src.father.routes.optimizer import optimizer_proposals_approve_handler

    request = make_mocked_request(
        method="POST",
        path="/optimizer/proposals/42/approve",
        match_info={"proposal_id": "42"},
        app=_route_app(),
    )
    request.json = AsyncMock(return_value={"reviewed_by": "admin"})
    with patch(
        "src.father.routes.optimizer.approve_proposal",
        new=AsyncMock(),
    ):
        resp = await optimizer_proposals_approve_handler(request)
    assert resp.status == 200
    body = json.loads(resp.body)
    assert body["status"] == "ok"


async def test_approve_handler_400_bad_id():
    from src.father.routes.optimizer import optimizer_proposals_approve_handler

    request = make_mocked_request(
        method="POST",
        path="/optimizer/proposals/notanumber/approve",
        match_info={"proposal_id": "notanumber"},
        app=_route_app(),
    )
    request.json = AsyncMock(return_value={})
    resp = await optimizer_proposals_approve_handler(request)
    assert resp.status == 400
    body = json.loads(resp.body)
    assert body["status"] == "error"


async def test_rollback_handler_200():
    from src.father.routes.optimizer import optimizer_rollback_handler

    request = make_mocked_request(
        method="POST",
        path="/optimizer/rollback/7",
        match_info={"variant_id": "7"},
        app=_route_app(),
    )
    resp = await optimizer_rollback_handler(request)
    assert resp.status == 200
    body = json.loads(resp.body)
    assert body["status"] == "ok"
    assert body["variant_id"] == 7


async def test_metrics_handler_200_text():
    from src.father.routes.optimizer import optimizer_metrics_handler

    request = make_mocked_request(
        method="GET",
        path="/optimizer/metrics",
        app=_route_app(),
    )
    resp = await optimizer_metrics_handler(request)
    assert resp.status == 200
    assert resp.content_type == "text/plain"
    assert "optimizer_reward_mean" in resp.text


async def test_roi_handler_200_json():
    from src.father.routes.optimizer import optimizer_roi_handler

    request = make_mocked_request(
        method="GET",
        path="/optimizer/roi",
        app=_route_app(),
    )
    resp = await optimizer_roi_handler(request)
    assert resp.status == 200
    body = json.loads(resp.body)
    assert "roi" in body
    assert body["savings"] == 127.45
    assert body["overhead"] == 15.0
    assert isinstance(body["roi"], float)
