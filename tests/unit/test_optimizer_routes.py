"""Tests for optimizer route handlers."""
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.routes import optimizer


@pytest.fixture
def mock_request():
    """Create a mock request with db_cfg."""
    request = MagicMock()
    request.app = {"db_cfg": None}
    request.match_info = {}
    request.query = {}
    request.json = AsyncMock()
    return request


@pytest.fixture(autouse=True)
def patch_optimizer_ops(monkeypatch):
    """Patch optimizer_ops functions."""
    with patch("src.father.routes.optimizer.reject_proposal", new_callable=AsyncMock) as mock_reject, \
         patch("src.father.routes.optimizer.get_rollback_history", new_callable=AsyncMock) as mock_history:
        yield mock_reject, mock_history


def _get_json(response):
    """Extract JSON from aiohttp Response or mock."""
    if hasattr(response, "json"):
        return response.json()
    if hasattr(response, "body"):
        body = response.body
        if isinstance(body, bytes):
            return json.loads(body.decode())
        if isinstance(body, str):
            return json.loads(body)
        return body
    return {}


@pytest.mark.asyncio
async def test_reject_proposal_endpoint_200(mock_request, patch_optimizer_ops):
    mock_reject, mock_history = patch_optimizer_ops
    mock_reject.return_value = {"ok": True, "proposal_id": 1, "status": "rejected"}

    mock_request.match_info = {"proposal_id": "1"}
    mock_request.json.return_value = {"reviewed_by": "test_user", "reason": "test reason"}

    response = await optimizer.optimizer_proposals_reject_handler(mock_request)

    assert response.status == 200
    data = _get_json(response)
    assert data["status"] == "ok"
    assert data["proposal_id"] == 1
    assert data["proposal_status"] == "rejected"


@pytest.mark.asyncio
async def test_reject_proposal_endpoint_404(mock_request, patch_optimizer_ops):
    mock_reject, mock_history = patch_optimizer_ops
    mock_reject.side_effect = ValueError("proposal 999 not found")

    mock_request.match_info = {"proposal_id": "999"}
    mock_request.json.return_value = {"reviewed_by": "test_user"}

    response = await optimizer.optimizer_proposals_reject_handler(mock_request)

    assert response.status == 400
    data = _get_json(response)
    assert data["status"] == "error"
    assert "not found" in data["error"].lower()


@pytest.mark.asyncio
async def test_rollback_history_endpoint_pagination(mock_request, patch_optimizer_ops):
    mock_reject, mock_history = patch_optimizer_ops
    mock_history.return_value = {
        "items": [
            {"id": 1, "type": "manual", "proposal_id": 1, "variant_id": None,
             "target": "experiment:1:variant:1", "reason": "test",
             "rolled_back_at": "2026-09-01T12:00:00+00:00", "rolled_back_by": "user",
             "experiment_id": 1},
            {"id": 2, "type": "auto", "proposal_id": None, "variant_id": 5,
             "target": None, "reason": "auto rollback",
             "rolled_back_at": "2026-09-02T12:00:00+00:00", "rolled_back_by": "auto_rollback_cron",
             "experiment_id": 1},
        ],
        "page": 1,
        "limit": 20,
        "total": 2,
    }

    mock_request.query = {"page": "1", "limit": "20"}

    response = await optimizer.optimizer_rollback_history_handler(mock_request)

    assert response.status == 200
    data = _get_json(response)
    assert data["status"] == "ok"
    assert data["page"] == 1
    assert data["limit"] == 20
    assert data["total"] == 2
    assert len(data["items"]) == 2


@pytest.mark.asyncio
async def test_rollback_history_endpoint_filters(mock_request, patch_optimizer_ops):
    mock_reject, mock_history = patch_optimizer_ops
    mock_history.return_value = {
        "items": [
            {"id": 1, "type": "manual", "proposal_id": 1, "variant_id": None,
             "target": "experiment:1:variant:1", "reason": "test",
             "rolled_back_at": "2026-09-01T12:00:00+00:00", "rolled_back_by": "user",
             "experiment_id": 1},
        ],
        "page": 1,
        "limit": 20,
        "total": 1,
    }

    # Test experiment_id filter
    mock_request.query = {"experiment_id": "1"}
    response = await optimizer.optimizer_rollback_history_handler(mock_request)
    assert response.status == 200
    data = _get_json(response)
    assert data["total"] == 1
    mock_history.assert_called_once()

    # Test from_date filter
    mock_history.reset_mock()
    mock_history.return_value = {"items": [], "page": 1, "limit": 20, "total": 0}
    mock_request.query = {"from_date": "2026-09-01T00:00:00"}
    response = await optimizer.optimizer_rollback_history_handler(mock_request)
    assert response.status == 200
    mock_history.assert_called_once()
    call_args = mock_history.call_args[1]
    assert call_args["experiment_id"] is None
    assert call_args["from_date"] is not None


@pytest.mark.asyncio
async def test_rollback_history_endpoint_invalid_experiment_id(mock_request, patch_optimizer_ops):
    mock_reject, mock_history = patch_optimizer_ops

    mock_request.query = {"experiment_id": "abc"}
    response = await optimizer.optimizer_rollback_history_handler(mock_request)
    assert response.status == 400
    data = _get_json(response)
    assert data["status"] == "error"
    assert "integer" in data["error"].lower()


@pytest.mark.asyncio
async def test_rollback_history_endpoint_invalid_from_date(mock_request, patch_optimizer_ops):
    mock_reject, mock_history = patch_optimizer_ops

    mock_request.query = {"from_date": "invalid"}
    response = await optimizer.optimizer_rollback_history_handler(mock_request)
    assert response.status == 400
    data = _get_json(response)
    assert data["status"] == "error"
    assert "iso" in data["error"].lower()
