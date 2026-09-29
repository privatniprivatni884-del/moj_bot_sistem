"""Tests for optimizer route handlers."""
import json
from datetime import datetime, timezone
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

# ===== Golden Set Metadata tests (v1-17) =====

@pytest.fixture(autouse=True)
def patch_golden_set_metadata(monkeypatch):
    """Patch golden_set_metadata service functions."""
    with patch("src.father.routes.golden_sets.list_golden_set_metadata", new_callable=AsyncMock) as mock_list, \
         patch("src.father.routes.golden_sets.create_golden_set_version", new_callable=AsyncMock) as mock_create, \
         patch("src.father.routes.golden_sets.get_golden_set_versions", new_callable=AsyncMock) as mock_versions, \
         patch("src.father.routes.golden_sets.get_golden_set_metadata", new_callable=AsyncMock) as mock_get, \
         patch("src.father.routes.golden_sets.update_golden_set_metadata", new_callable=AsyncMock) as mock_update, \
         patch("src.father.routes.golden_sets.deprecate_golden_set_version", new_callable=AsyncMock) as mock_deprecate:
        yield mock_list, mock_create, mock_versions, mock_get, mock_update, mock_deprecate


class MockGoldenSet:
    def __init__(self, id=1, name="test", version="1.0.0", description=None, tags=None, author="system", is_active=True, deprecated_at=None):
        self.id = id
        self.name = name
        self.version = version
        self.description = description
        self.tags = tags or {}
        self.author = author
        self.is_active = is_active
        self.deprecated_at = deprecated_at
        self.created_at = datetime(2026, 9, 1, 12, 0, 0, tzinfo=timezone.utc)
        self.updated_at = datetime(2026, 9, 1, 12, 0, 0, tzinfo=timezone.utc)


@pytest.mark.asyncio
async def test_golden_sets_list_endpoint(mock_request, patch_golden_set_metadata):
    mock_list, mock_create, mock_versions, mock_get, mock_update, mock_deprecate = patch_golden_set_metadata
    mock_list.return_value = [
        MockGoldenSet(id=1, name="test", version="1.0.0"),
        MockGoldenSet(id=2, name="test", version="2.0.0", is_active=False),
    ]

    mock_request.query = {"active_only": "true"}

    response = await optimizer.golden_sets_list_handler(mock_request)

    assert response.status == 200
    data = _get_json(response)
    assert data["status"] == "ok"
    assert len(data["golden_sets"]) == 2
    assert data["golden_sets"][0]["name"] == "test"
    assert data["golden_sets"][0]["version"] == "1.0.0"
    assert data["golden_sets"][0]["is_active"] is True


@pytest.mark.asyncio
async def test_golden_sets_create_endpoint(mock_request, patch_golden_set_metadata):
    mock_list, mock_create, mock_versions, mock_get, mock_update, mock_deprecate = patch_golden_set_metadata
    mock_create.return_value = MockGoldenSet(id=1, name="new_set", version="1.0.0", description="desc", tags={"tag": "val"}, author="author")

    mock_request.json.return_value = {"name": "new_set", "version": "1.0.0", "description": "desc", "tags": {"tag": "val"}, "author": "author"}

    response = await optimizer.golden_sets_create_handler(mock_request)

    assert response.status == 200
    data = _get_json(response)
    assert data["status"] == "ok"
    assert data["golden_set"]["name"] == "new_set"
    assert data["golden_set"]["version"] == "1.0.0"
    assert data["golden_set"]["author"] == "author"


@pytest.mark.asyncio
async def test_golden_sets_create_endpoint_missing_fields(mock_request, patch_golden_set_metadata):
    mock_request.json.return_value = {"name": "new_set"}

    response = await optimizer.golden_sets_create_handler(mock_request)

    assert response.status == 400
    data = _get_json(response)
    assert data["status"] == "error"
    assert "required" in data["error"].lower()


@pytest.mark.asyncio
async def test_golden_set_versions_endpoint(mock_request, patch_golden_set_metadata):
    mock_list, mock_create, mock_versions, mock_get, mock_update, mock_deprecate = patch_golden_set_metadata
    mock_versions.return_value = [
        MockGoldenSet(id=2, name="test", version="2.0.0"),
        MockGoldenSet(id=1, name="test", version="1.0.0"),
    ]

    mock_request.match_info = {"name": "test"}

    response = await optimizer.golden_set_versions_handler(mock_request)

    assert response.status == 200
    data = _get_json(response)
    assert data["status"] == "ok"
    assert data["name"] == "test"
    assert len(data["versions"]) == 2
    assert data["versions"][0]["version"] == "2.0.0"  # desc order
    assert data["versions"][1]["version"] == "1.0.0"


@pytest.mark.asyncio
async def test_golden_set_version_endpoint(mock_request, patch_golden_set_metadata):
    mock_list, mock_create, mock_versions, mock_get, mock_update, mock_deprecate = patch_golden_set_metadata
    mock_get.return_value = MockGoldenSet(id=1, name="test", version="1.0.0", description="desc")

    mock_request.match_info = {"name": "test", "version": "1.0.0"}

    response = await optimizer.golden_set_version_handler(mock_request)

    assert response.status == 200
    data = _get_json(response)
    assert data["status"] == "ok"
    assert data["golden_set"]["name"] == "test"
    assert data["golden_set"]["version"] == "1.0.0"
    assert data["golden_set"]["description"] == "desc"


@pytest.mark.asyncio
async def test_golden_set_version_endpoint_404(mock_request, patch_golden_set_metadata):
    mock_list, mock_create, mock_versions, mock_get, mock_update, mock_deprecate = patch_golden_set_metadata
    mock_get.return_value = None

    mock_request.match_info = {"name": "test", "version": "999.0.0"}

    response = await optimizer.golden_set_version_handler(mock_request)

    assert response.status == 404
    data = _get_json(response)
    assert data["status"] == "error"
    assert "not found" in data["error"].lower()


@pytest.mark.asyncio
async def test_golden_set_update_endpoint(mock_request, patch_golden_set_metadata):
    mock_list, mock_create, mock_versions, mock_get, mock_update, mock_deprecate = patch_golden_set_metadata
    mock_update.return_value = MockGoldenSet(id=1, name="test", version="1.0.0", description="updated", is_active=False)

    mock_request.match_info = {"name": "test", "version": "1.0.0"}
    mock_request.json.return_value = {"description": "updated", "is_active": False}

    response = await optimizer.golden_set_update_handler(mock_request)

    assert response.status == 200
    data = _get_json(response)
    assert data["status"] == "ok"
    assert data["golden_set"]["description"] == "updated"
    assert data["golden_set"]["is_active"] is False


@pytest.mark.asyncio
async def test_golden_set_deprecate_endpoint(mock_request, patch_golden_set_metadata):
    mock_list, mock_create, mock_versions, mock_get, mock_update, mock_deprecate = patch_golden_set_metadata
    deprecated_at = datetime(2026, 9, 15, 12, 0, 0, tzinfo=timezone.utc)
    mock_deprecate.return_value = MockGoldenSet(id=1, name="test", version="1.0.0", is_active=False, deprecated_at=deprecated_at)

    mock_request.match_info = {"name": "test", "version": "1.0.0"}

    response = await optimizer.golden_set_deprecate_handler(mock_request)

    assert response.status == 200
    data = _get_json(response)
    assert data["status"] == "ok"
    assert data["golden_set"]["is_active"] is False
    assert "2026-09-15T12:00:00" in data["golden_set"]["deprecated_at"]


@pytest.mark.asyncio
async def test_golden_set_deprecate_endpoint_404(mock_request, patch_golden_set_metadata):
    mock_list, mock_create, mock_versions, mock_get, mock_update, mock_deprecate = patch_golden_set_metadata
    mock_deprecate.return_value = None

    mock_request.match_info = {"name": "test", "version": "999.0.0"}

    response = await optimizer.golden_set_deprecate_handler(mock_request)

    assert response.status == 404
    data = _get_json(response)
    assert data["status"] == "error"
    assert "not found" in data["error"].lower()


@pytest.fixture
def patch_evaluate_variant_batch():
    """Patch evaluate_variant_batch in the routes module."""
    with patch("src.father.routes.optimizer.evaluate_variant_batch", new_callable=AsyncMock) as mock:
        yield mock


@pytest.mark.asyncio
async def test_batch_evaluate_endpoint_200(mock_request, patch_evaluate_variant_batch):
    mock_batch = patch_evaluate_variant_batch
    mock_batch.return_value = {
        "results": [{"variant_id": 1, "golden_set": "booking_v1", "quality_score": 0.9, "passed": True}],
        "errors": [],
        "aggregate": {"total": 1, "passed": 1, "failed": 0, "errors": 0, "mean_quality": 0.9},
        "execution_meta": {"total_duration_ms": 5, "golden_sets_executed_parallel": 1, "items_per_golden_set_sequential": True},
    }

    mock_request.json.return_value = {
        "items": [{"variant_id": 1, "golden_set_name": "booking_v1"}],
        "max_concurrent_golden_sets": 2,
    }

    response = await optimizer.optimizer_evaluate_batch_handler(mock_request)

    assert response.status == 200
    data = _get_json(response)
    assert data["status"] == "ok"
    assert "results" in data["result"]
    assert "errors" in data["result"]
    assert "aggregate" in data["result"]
    assert "execution_meta" in data["result"]
    mock_batch.assert_called_once()
    call_args = mock_batch.call_args[0]
    assert call_args[0] == [{"variant_id": 1, "golden_set_name": "booking_v1"}]
    assert call_args[1] == 2


@pytest.mark.asyncio
async def test_batch_evaluate_endpoint_missing_items_400(mock_request, patch_evaluate_variant_batch):
    mock_request.json.return_value = {"max_concurrent_golden_sets": 2}

    response = await optimizer.optimizer_evaluate_batch_handler(mock_request)

    assert response.status == 400
    data = _get_json(response)
    assert data["status"] == "error"
    assert "items" in data["error"].lower()


@pytest.mark.asyncio
async def test_batch_evaluate_endpoint_empty_items_400(mock_request, patch_evaluate_variant_batch):
    mock_request.json.return_value = {"items": []}

    response = await optimizer.optimizer_evaluate_batch_handler(mock_request)

    assert response.status == 400
    data = _get_json(response)
    assert data["status"] == "error"
    assert "items" in data["error"].lower()


@pytest.mark.asyncio
async def test_batch_evaluate_endpoint_too_many_items_400(mock_request, patch_evaluate_variant_batch):
    items = [{"variant_id": i, "golden_set_name": f"set_{i}"} for i in range(51)]
    mock_request.json.return_value = {"items": items}

    response = await optimizer.optimizer_evaluate_batch_handler(mock_request)

    assert response.status == 400
    data = _get_json(response)
    assert data["status"] == "error"


@pytest.mark.asyncio
async def test_batch_evaluate_endpoint_missing_variant_id_400(mock_request, patch_evaluate_variant_batch):
    mock_request.json.return_value = {"items": [{"golden_set_name": "booking_v1"}]}

    response = await optimizer.optimizer_evaluate_batch_handler(mock_request)

    assert response.status == 400
    data = _get_json(response)
    assert data["status"] == "error"
    assert "variant_id" in data["error"].lower()


@pytest.mark.asyncio
async def test_batch_evaluate_endpoint_invalid_max_concurrent_400(mock_request, patch_evaluate_variant_batch):
    mock_request.json.return_value = {
        "items": [{"variant_id": 1, "golden_set_name": "booking_v1"}],
        "max_concurrent_golden_sets": 0,
    }

    response = await optimizer.optimizer_evaluate_batch_handler(mock_request)

    assert response.status == 400
    data = _get_json(response)
    assert data["status"] == "error"
    assert "max_concurrent" in data["error"].lower()


@pytest.mark.asyncio
async def test_batch_evaluate_endpoint_service_error_500(mock_request, patch_evaluate_variant_batch):
    mock_batch = patch_evaluate_variant_batch
    mock_batch.side_effect = RuntimeError("boom")

    mock_request.json.return_value = {
        "items": [{"variant_id": 1, "golden_set_name": "booking_v1"}],
    }

    response = await optimizer.optimizer_evaluate_batch_handler(mock_request)

    assert response.status == 500
    data = _get_json(response)
    assert data["status"] == "error"


@pytest.fixture
def patch_force_approve(monkeypatch):
    """Patch force-approve service functions for route tests."""
    with patch("src.father.routes.optimizer.force_approve_proposal", new_callable=AsyncMock) as mock_approve, \
         patch("src.father.routes.optimizer.force_approve_rollback", new_callable=AsyncMock) as mock_rollback:
        yield mock_approve, mock_rollback


async def _post(mock_request, handler, body, proposal_id=None, variant_id=None):
    mock_request.json.return_value = body
    if proposal_id is not None:
        mock_request.match_info = {"proposal_id": str(proposal_id)}
    if variant_id is not None:
        mock_request.match_info = {"variant_id": str(variant_id)}
    return await handler(mock_request)


@pytest.mark.asyncio
async def test_force_approve_endpoint_success(mock_request, patch_force_approve):
    mock_approve, _ = patch_force_approve
    mock_approve.return_value = {
        "ok": True, "proposal_id": 1, "variant_id": 7, "status": "approved",
        "override": {"bypassed_gate": True, "custom_quality_score": None, "custom_latency_ms": None},
    }

    response = await _post(
        mock_request, optimizer.optimizer_force_approve_handler,
        {"reviewed_by": "human:nikola", "reason": "hotfix"}, proposal_id=1,
    )

    assert response.status == 200
    data = _get_json(response)
    assert data["status"] == "ok"
    assert data["result"]["variant_id"] == 7
    assert data["result"]["override"]["bypassed_gate"] is True
    mock_approve.assert_awaited_once()
    call_args = mock_approve.await_args.args
    call_kwargs = mock_approve.await_args.kwargs
    assert call_args[1] == 1
    assert call_kwargs["reviewed_by"] == "human:nikola"
    assert call_kwargs["reason"] == "hotfix"


@pytest.mark.asyncio
async def test_force_approve_endpoint_404(mock_request, patch_force_approve):
    from src.father.selfimprove.optimizer_ops import ProposalNotFoundError

    mock_approve, _ = patch_force_approve
    mock_approve.side_effect = ProposalNotFoundError("proposal 999 not found")

    response = await _post(
        mock_request, optimizer.optimizer_force_approve_handler,
        {"reviewed_by": "human:nikola", "reason": "test"}, proposal_id=999,
    )

    assert response.status == 404
    data = _get_json(response)
    assert data["status"] == "error"


@pytest.mark.asyncio
async def test_force_approve_endpoint_409(mock_request, patch_force_approve):
    from src.father.selfimprove.optimizer_ops import ProposalNotPendingError

    mock_approve, _ = patch_force_approve
    mock_approve.side_effect = ProposalNotPendingError("proposal 1 not pending")

    response = await _post(
        mock_request, optimizer.optimizer_force_approve_handler,
        {"reviewed_by": "human:nikola", "reason": "test"}, proposal_id=1,
    )

    assert response.status == 409
    data = _get_json(response)
    assert data["status"] == "error"


@pytest.mark.asyncio
async def test_force_approve_endpoint_missing_reviewed_by_400(mock_request, patch_force_approve):
    mock_approve, _ = patch_force_approve

    response = await _post(
        mock_request, optimizer.optimizer_force_approve_handler,
        {"reason": "test"}, proposal_id=1,
    )

    assert response.status == 400
    data = _get_json(response)
    assert data["status"] == "error"
    assert "reviewed_by" in data["error"].lower()
    mock_approve.assert_not_awaited()


@pytest.mark.asyncio
async def test_force_approve_endpoint_service_error_500(mock_request, patch_force_approve):
    mock_approve, _ = patch_force_approve
    mock_approve.side_effect = RuntimeError("boom")

    response = await _post(
        mock_request, optimizer.optimizer_force_approve_handler,
        {"reviewed_by": "human:nikola", "reason": "test"}, proposal_id=1,
    )

    assert response.status == 500
    data = _get_json(response)
    assert data["status"] == "error"


@pytest.mark.asyncio
async def test_force_approve_rollback_endpoint_success(mock_request, patch_force_approve):
    _, mock_rollback = patch_force_approve
    mock_rollback.return_value = {"ok": True, "variant_id": 10, "weight": 0.0}

    response = await _post(
        mock_request, optimizer.optimizer_force_approve_rollback_handler,
        {"reviewed_by": "human:nikola", "reason": "bad override"}, variant_id=10,
    )

    assert response.status == 200
    data = _get_json(response)
    assert data["status"] == "ok"
    assert data["result"]["weight"] == 0.0
    mock_rollback.assert_awaited_once()
    call_args = mock_rollback.await_args.args
    call_kwargs = mock_rollback.await_args.kwargs
    assert call_args[1] == 10
    assert call_kwargs["reason"] == "bad override"


@pytest.mark.asyncio
async def test_force_approve_rollback_endpoint_404(mock_request, patch_force_approve):
    from src.father.selfimprove.optimizer_ops import VariantNotFoundError

    _, mock_rollback = patch_force_approve
    mock_rollback.side_effect = VariantNotFoundError("Variant 999 not found")

    response = await _post(
        mock_request, optimizer.optimizer_force_approve_rollback_handler,
        {"reviewed_by": "human:nikola", "reason": "test"}, variant_id=999,
    )

    assert response.status == 404
    data = _get_json(response)
    assert data["status"] == "error"
