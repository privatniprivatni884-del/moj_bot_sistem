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
        try:
            self.store["last_stmt"] = str(stmt.compile(compile_kwargs={"literal_binds": True})).lower()
        except Exception:
            self.store["last_stmt"] = str(stmt).lower()
        stmt_str = str(stmt).lower()

        # Select query for variants by parent_version_id (force_approve)
        if "f_experiment_variants" in stmt_str and "select" in stmt_str:
            m = MagicMock()
            m.scalars.return_value.first.return_value = self.store.get("variant_by_parent")
            return m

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
        session = MockSession(self.store)
        self.store["_session"] = session
        return session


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


class TestForceApproveProposal:
    @pytest.mark.asyncio
    async def test_force_approve_pending_proposal_success(self, mock_store):
        from src.father.selfimprove.optimizer_ops import force_approve_proposal
        from src.models.father.experiment_models import ExperimentEvent, ExperimentVariant
        from src.models.father.optimizer_models import OptimizerChangeProposal

        proposal = OptimizerChangeProposal(
            id=1,
            risk_level="high",
            change_type="prompt_structure",
            target="test",
            proposed_value="new",
            status="pending",
            parent_version_id=5,
            golden_set="booking_v1",
        )
        variant = ExperimentVariant(
            id=7,
            name="variant-7",
            experiment_id=3,
            config={"prompt_version_id": 5},
            weight=0.5,
        )
        mock_store["f_optimizer_change_proposals:1"] = proposal
        mock_store["variant_by_parent"] = variant

        result = await force_approve_proposal(
            None, 1, reviewed_by="human:nikola", reason="hotfix",
            custom_quality_score=0.9, custom_latency_ms=800,
        )

        assert result["ok"] is True
        assert result["proposal_id"] == 1
        assert result["variant_id"] == 7
        assert result["status"] == "approved"
        assert result["override"] == {
            "bypassed_gate": True,
            "custom_quality_score": 0.9,
            "custom_latency_ms": 800,
        }
        assert proposal.status == "approved"
        assert proposal.reviewed_by == "human:nikola"
        assert proposal.reviewed_at is not None
        assert variant.weight == 1.0

        session = mock_store["_session"]
        assert len(session.added) == 1
        event = session.added[0]
        assert isinstance(event, ExperimentEvent)
        assert event.event_type == "force_approve"
        assert event.experiment_id == 3
        assert event.variant_id == 7
        assert event.payload["bypassed_gate"] is True
        assert event.payload["reason"] == "hotfix"
        assert event.payload["custom_quality_score"] == 0.9
        assert event.payload["custom_latency_ms"] == 800

    @pytest.mark.asyncio
    async def test_force_approve_custom_score_latency_optional(self, mock_store):
        from src.father.selfimprove.optimizer_ops import force_approve_proposal
        from src.models.father.experiment_models import ExperimentVariant
        from src.models.father.optimizer_models import OptimizerChangeProposal

        proposal = OptimizerChangeProposal(
            id=2,
            risk_level="low",
            change_type="prompt_tweak",
            target="test",
            proposed_value="new",
            status="pending",
            parent_version_id=6,
            golden_set="booking_v1",
        )
        variant = ExperimentVariant(
            id=8,
            name="variant-8",
            experiment_id=3,
            config={"prompt_version_id": 6},
            weight=0.5,
        )
        mock_store["f_optimizer_change_proposals:2"] = proposal
        mock_store["variant_by_parent"] = variant

        result = await force_approve_proposal(
            None, 2, reviewed_by="human:jane", reason="override"
        )

        assert result["override"]["custom_quality_score"] is None
        assert result["override"]["custom_latency_ms"] is None
        session = mock_store["_session"]
        event = session.added[0]
        assert event.payload["custom_quality_score"] is None
        assert event.payload["custom_latency_ms"] is None

    @pytest.mark.asyncio
    async def test_force_approve_proposal_not_found(self, mock_store):
        from src.father.selfimprove.optimizer_ops import force_approve_proposal

        with pytest.raises(ValueError) as exc_info:
            await force_approve_proposal(
                None, 999, reviewed_by="human:nikola", reason="test"
            )
        assert "999" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_force_approve_non_pending_409(self, mock_store):
        from src.father.selfimprove.optimizer_ops import force_approve_proposal
        from src.models.father.optimizer_models import OptimizerChangeProposal

        proposal = OptimizerChangeProposal(
            id=3,
            risk_level="low",
            change_type="prompt_tweak",
            target="test",
            proposed_value="new",
            status="approved",
            parent_version_id=5,
        )
        mock_store["f_optimizer_change_proposals:3"] = proposal

        with pytest.raises(ValueError) as exc_info:
            await force_approve_proposal(
                None, 3, reviewed_by="human:nikola", reason="test"
            )
        assert "not pending" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_force_approve_no_variant_still_approved(self, mock_store):
        from src.father.selfimprove.optimizer_ops import force_approve_proposal
        from src.models.father.optimizer_models import OptimizerChangeProposal

        proposal = OptimizerChangeProposal(
            id=4,
            risk_level="low",
            change_type="prompt_tweak",
            target="test",
            proposed_value="new",
            status="pending",
            parent_version_id=99,
            golden_set="booking_v1",
        )
        mock_store["f_optimizer_change_proposals:4"] = proposal
        mock_store["variant_by_parent"] = None

        result = await force_approve_proposal(
            None, 4, reviewed_by="human:nikola", reason="no-variant"
        )

        assert result["status"] == "approved"
        assert result["variant_id"] is None
        assert proposal.status == "approved"
        session = mock_store["_session"]
        assert session.added == []

    @pytest.mark.asyncio
    async def test_force_approve_rollback_deactivates(self, mock_store):
        from src.father.selfimprove.optimizer_ops import force_approve_rollback
        from src.models.father.experiment_models import ExperimentEvent, ExperimentVariant

        variant = ExperimentVariant(
            id=10,
            name="variant-10",
            experiment_id=3,
            config={"prompt_version_id": 1},
            weight=1.0,
        )
        mock_store["f_experiment_variants:10"] = variant

        result = await force_approve_rollback(
            None, 10, reviewed_by="human:nikola", reason="bad override"
        )

        assert result["ok"] is True
        assert result["variant_id"] == 10
        assert result["weight"] == 0.0
        assert variant.weight == 0.0

        session = mock_store["_session"]
        assert len(session.added) == 1
        event = session.added[0]
        assert isinstance(event, ExperimentEvent)
        assert event.event_type == "force_approve_rollback"
        assert event.variant_id == 10
        assert event.experiment_id == 3
        assert event.payload["reason"] == "bad override"

    @pytest.mark.asyncio
    async def test_force_approve_rollback_variant_not_found(self, mock_store):
        from src.father.selfimprove.optimizer_ops import force_approve_rollback

        with pytest.raises(ValueError) as exc_info:
            await force_approve_rollback(
                None, 999, reviewed_by="human:nikola", reason="test"
            )
        assert "999" in str(exc_info.value)


class TestRollbackHistoryForceApprove:
    @pytest.mark.asyncio
    async def test_get_rollback_history_includes_force_approve_rollback(self, mock_store):
        """AMANDMAN A2: source-2 filter includes force_approve_rollback events."""
        from src.father.selfimprove.optimizer_ops import get_rollback_history

        mock_rows = [
            (11, "auto", None, 10, None, "bad override",
             datetime(2026, 9, 20, 12, 0, 0, tzinfo=timezone.utc), "force_approve_rollback"),
        ]
        mock_store["rows"] = mock_rows
        mock_store["total_count"] = 1

        result = await get_rollback_history(None, page=1, limit=20)

        assert result["total"] == 1
        assert len(result["items"]) == 1
        assert result["items"][0]["variant_id"] == 10
        assert result["items"][0]["reason"] == "bad override"

        # The executed statement must filter on both event types (IN clause).
        last_stmt = str(mock_store["last_stmt"])
        assert "force_approve_rollback" in last_stmt
        assert "auto_rollback" in last_stmt
