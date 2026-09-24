"""Tests for optimizer_ops functions."""
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import src.database as database
from src.father.selfimprove.optimizer_ops import (
    RISK_BUDGETS,
    classify_risk,
    get_rollback_history,
    reject_proposal,
)


def test_risk_classification():
    assert classify_risk("prompt_tweak") == "low"
    assert classify_risk("few_shot") == "low"
    assert classify_risk("heuristic_threshold") == "medium"
    assert classify_risk("prompt_structure") == "high"
    assert classify_risk("model_config") == "high"
    assert classify_risk("code_change") == "high"


def test_budgets():
    assert RISK_BUDGETS == {"low": 3, "medium": 1, "high": 1}


class MockRow(SimpleNamespace):
    """Mock SQLAlchemy Row with attribute access."""
    pass


class MockSession:
    def __init__(self, store):
        self.store = store
        self.added = []
        self.committed = False
        self.call_count = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def get(self, model, ident):
        """Handle session.get() for primary key lookups."""
        key = f"{model.__tablename__}:{ident}"
        return self.store.get(key)

    async def execute(self, stmt):
        self.call_count += 1
        stmt_str = str(stmt).lower()

        # Count query for get_rollback_history (first call)
        if "func.count" in stmt_str or "count(" in stmt_str:
            return MagicMock(scalar=lambda: self.store.get("total_count", 0))

        # Select query for get_rollback_history with pagination (second call)
        if "union" in stmt_str or "manual" in stmt_str or "auto" in stmt_str:
            rows_data = self.store.get("rows", [])

            # Get pagination from store (set by test)
            page = self.store.get("_page", 1)
            limit = self.store.get("_limit", 20)
            offset = (page - 1) * limit

            paginated = rows_data[offset:]
            if limit:
                paginated = paginated[:limit]

            rows = [MockRow(**dict(zip(
                ["id", "type", "proposal_id", "variant_id", "target", "reason",
                 "rolled_back_at", "rolled_back_by"], r))) for r in paginated]

            return MagicMock(
                all=lambda: rows,
                scalars=lambda: MagicMock(all=lambda: rows),
            )

        return MagicMock(scalar_one_or_none=lambda: None, scalar=lambda: 0)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        self.committed = True


class MockSM:
    def __init__(self, store):
        self.store = store

    def __call__(self):
        return MockSession(self.store)


@pytest.fixture
def mock_store():
    return {}


@pytest.fixture(autouse=True)
def mock_database(monkeypatch, mock_store):
    monkeypatch.setattr(database, "get_sessionmaker", lambda cfg: MockSM(mock_store))
    return mock_store


@pytest.mark.asyncio
async def test_reject_proposal_sets_status_rejected(mock_store):
    from src.models.father.optimizer_models import OptimizerChangeProposal

    proposal = OptimizerChangeProposal(
        id=1,
        risk_level="low",
        change_type="prompt_tweak",
        target="test",
        proposed_value="new",
        status="pending",
        reasoning="original reasoning",
    )
    mock_store["f_optimizer_change_proposals:1"] = proposal

    result = await reject_proposal(None, 1, reviewed_by="test_user", reason="test rejection")

    assert result == {"ok": True, "proposal_id": 1, "status": "rejected"}
    assert proposal.status == "rejected"
    assert proposal.reviewed_by == "test_user"
    assert proposal.reviewed_at is not None


@pytest.mark.asyncio
async def test_reject_proposal_writes_reason_to_reasoning(mock_store):
    from src.models.father.optimizer_models import OptimizerChangeProposal

    proposal = OptimizerChangeProposal(
        id=2,
        risk_level="low",
        change_type="prompt_tweak",
        target="test",
        proposed_value="new",
        status="pending",
        reasoning="original reasoning",
    )
    mock_store["f_optimizer_change_proposals:2"] = proposal

    await reject_proposal(None, 2, reviewed_by="test_user", reason="test rejection reason")

    assert "Rejection reason: test rejection reason" in proposal.reasoning
    assert "original reasoning" in proposal.reasoning


@pytest.mark.asyncio
async def test_reject_proposal_returns_correct_shape(mock_store):
    from src.models.father.optimizer_models import OptimizerChangeProposal

    proposal = OptimizerChangeProposal(
        id=3,
        risk_level="low",
        change_type="prompt_tweak",
        target="test",
        proposed_value="new",
        status="pending",
    )
    mock_store["f_optimizer_change_proposals:3"] = proposal

    result = await reject_proposal(None, 3, reviewed_by="test_user")

    assert result["ok"] is True
    assert result["proposal_id"] == 3
    assert result["status"] == "rejected"


@pytest.mark.asyncio
async def test_get_rollback_history_pagination(mock_store):
    mock_rows = [
        (i, "manual", i, None, f"experiment:1:variant:{i}", f"reason {i}",
         datetime(2026, 9, i, 12, 0, 0, tzinfo=timezone.utc), "user")
        for i in range(1, 6)
    ]

    mock_store["rows"] = mock_rows
    mock_store["total_count"] = 5
    mock_store["_page"] = 1
    mock_store["_limit"] = 2

    result = await get_rollback_history(None, page=1, limit=2)

    assert result["page"] == 1
    assert result["limit"] == 2
    assert result["total"] == 5
    assert len(result["items"]) == 2


@pytest.mark.asyncio
async def test_get_rollback_history_filter_by_experiment_id(mock_store):
    mock_rows = [
        (1, "manual", 1, None, "experiment:1:variant:1", "reason",
         datetime(2026, 9, 1, 12, 0, 0, tzinfo=timezone.utc), "user"),
    ]

    mock_store["rows"] = mock_rows
    mock_store["total_count"] = 1

    result = await get_rollback_history(None, experiment_id=1)

    assert result["total"] == 1
    assert len(result["items"]) == 1
    assert result["items"][0]["experiment_id"] == 1


@pytest.mark.asyncio
async def test_get_rollback_history_filter_by_from_date(mock_store):
    mock_rows = [
        (2, "manual", 2, None, "experiment:1:variant:2", "reason",
         datetime(2026, 9, 15, 12, 0, 0, tzinfo=timezone.utc), "user"),
    ]

    mock_store["rows"] = mock_rows
    mock_store["total_count"] = 1

    from_date = datetime(2026, 9, 10, tzinfo=timezone.utc)
    result = await get_rollback_history(None, from_date=from_date)

    assert result["total"] == 1
    assert len(result["items"]) == 1
