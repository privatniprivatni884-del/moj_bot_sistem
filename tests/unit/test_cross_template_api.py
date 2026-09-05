"""Tests for cross-template API routes (SI-5 v2-4 Task 11)."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp.test_utils import make_mocked_request


@pytest.mark.asyncio
async def test_cross_template_results_handler_invokes_aggregation():
    from src.father.routes.cross_template_api import cross_template_results_handler
    request = make_mocked_request("GET", "/abtest/experiments/5/results/cross-template", app=MagicMock(), match_info={"id": "5"})
    with patch("src.father.routes.cross_template_api.aggregate_results_cross_template",
               new=AsyncMock(return_value={"source_template": {}, "target_templates": {}, "cross_template": {}})) as mock_agg:
        resp = await cross_template_results_handler(request)
        assert resp.status == 200
        assert mock_agg.await_count == 1


@pytest.mark.asyncio
async def test_retract_handler_invokes_service():
    from src.father.routes.cross_template_api import retract_handler
    request = make_mocked_request(
        "POST", "/abtest/experiments/5/bridges/2/retract",
        app=MagicMock(), match_info={"id": "5", "bridge_id": "2"}
    )
    request.json = AsyncMock(return_value={})
    with patch("src.father.routes.cross_template_api.retract_propagated_variant",
               new=AsyncMock(return_value={"status": "retracted", "retracted_count": 0})) as mock_retract:
        resp = await retract_handler(request)
        assert resp.status == 200
        assert mock_retract.await_count == 1
