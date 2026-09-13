"""Tests for optimizer evaluate API endpoint (SI-6/7-v1-1, §8)."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import make_mocked_request

import pytest


def _route_app():
    return {"db_cfg": MagicMock()}


async def test_evaluate_handler_200():
    """POST /optimizer/evaluate with valid input should return evaluation result."""
    from src.father.routes.optimizer import optimizer_evaluate_handler

    request = make_mocked_request(
        method="POST",
        path="/optimizer/evaluate",
        app=_route_app(),
    )
    request.json = AsyncMock(
        return_value={
            "variant_id": 1,
            "golden_set_name": "booking_v1",
            "variant_config": {
                "prompt_version_id": 5,
                "prompt_text": "You are a helpful assistant.",
                "model": "openai/gpt-oss-120b",
                "variant_type": "model",
            },
        }
    )

    with patch(
        "src.father.routes.optimizer.evaluate_variant",
        new=AsyncMock(
            return_value={
                "variant_id": 1,
                "golden_set": "booking_v1",
                "quality_score": 0.85,
                "latency_p99_ms": 1200,
                "passed": True,
                "min_quality_threshold": 0.7,
                "max_latency_threshold_ms": 5000,
                "details": [],
            }
        ),
    ):
        resp = await optimizer_evaluate_handler(request)

    assert resp.status == 200
    body = json.loads(resp.body)
    assert body["status"] == "ok"
    assert body["result"]["quality_score"] == 0.85
    assert body["result"]["passed"] is True


async def test_evaluate_handler_400_missing_variant_id():
    """POST /optimizer/evaluate without variant_id should return 400."""
    from src.father.routes.optimizer import optimizer_evaluate_handler

    request = make_mocked_request(
        method="POST",
        path="/optimizer/evaluate",
        app=_route_app(),
    )
    request.json = AsyncMock(return_value={"golden_set_name": "booking_v1"})

    resp = await optimizer_evaluate_handler(request)

    assert resp.status == 400
    body = json.loads(resp.body)
    assert body["status"] == "error"
    assert "variant_id" in body["error"]


async def test_evaluate_handler_400_missing_golden_set_name():
    """POST /optimizer/evaluate without golden_set_name should return 400."""
    from src.father.routes.optimizer import optimizer_evaluate_handler

    request = make_mocked_request(
        method="POST",
        path="/optimizer/evaluate",
        app=_route_app(),
    )
    request.json = AsyncMock(return_value={"variant_id": 1})

    resp = await optimizer_evaluate_handler(request)

    assert resp.status == 400
    body = json.loads(resp.body)
    assert body["status"] == "error"
    assert "golden_set_name" in body["error"]


async def test_evaluate_handler_404_invalid_golden_set():
    """POST /optimizer/evaluate with invalid golden set should return 404."""
    from src.father.routes.optimizer import optimizer_evaluate_handler

    request = make_mocked_request(
        method="POST",
        path="/optimizer/evaluate",
        app=_route_app(),
    )
    request.json = AsyncMock(
        return_value={
            "variant_id": 1,
            "golden_set_name": "nonexistent_set",
        }
    )

    with patch(
        "src.father.routes.optimizer.evaluate_variant",
        new=AsyncMock(side_effect=FileNotFoundError("Golden set not found: nonexistent_set")),
    ):
        resp = await optimizer_evaluate_handler(request)

    assert resp.status == 404
    body = json.loads(resp.body)
    assert body["status"] == "error"
    assert "not found" in body["error"]


async def test_evaluate_handler_500_on_error():
    """POST /optimizer/evaluate should return 500 on internal error."""
    from src.father.routes.optimizer import optimizer_evaluate_handler

    request = make_mocked_request(
        method="POST",
        path="/optimizer/evaluate",
        app=_route_app(),
    )
    request.json = AsyncMock(
        return_value={
            "variant_id": 1,
            "golden_set_name": "booking_v1",
        }
    )

    with patch(
        "src.father.routes.optimizer.evaluate_variant",
        new=AsyncMock(side_effect=RuntimeError("Internal error")),
    ):
        resp = await optimizer_evaluate_handler(request)

    assert resp.status == 500
    body = json.loads(resp.body)
    assert body["status"] == "error"
    assert "Internal error" in body["error"]