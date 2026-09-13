"""Tests for pre-deploy evaluation gate integration (SI-6/7-v1-1, §8)."""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.selfimprove.optimizer_ops import (
    approve_proposal,
    evaluate_and_gate_variant,
)
from src.models.father import ExperimentVariant, OptimizerChangeProposal, PromptVersion


@pytest.fixture
def mock_db_session():
    """Create a mock database session."""
    mock_session = AsyncMock()
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=False)
    mock_session.commit = AsyncMock()
    mock_session.refresh = AsyncMock()
    mock_session.add = MagicMock()

    with patch("src.database.get_sessionmaker") as mock_sm:
        mock_sm.return_value = lambda: mock_session
        yield mock_session


@pytest.fixture
def mock_variant():
    """Create a mock ExperimentVariant."""
    return SimpleNamespace(
        id=1,
        experiment_id=1,
        name="variant_a",
        weight=1.0,
        config={
            "prompt_version_id": 5,
            "prompt_text": "You are a helpful assistant.",
            "model": "openai/gpt-oss-120b",
            "variant_type": "model",
        },
        is_control=False,
    )


@pytest.fixture
def mock_proposal():
    """Create a mock OptimizerChangeProposal with golden_set."""
    return SimpleNamespace(
        id=1,
        risk_level="low",
        change_type="prompt_tweak",
        target="prompt_version",
        current_value="old prompt",
        proposed_value="new prompt",
        reasoning="test",
        expected_impact={"quality": 0.1},
        confidence=0.8,
        status="pending",
        parent_version_id=5,
        created_by="llm_analyst",
        reviewed_by=None,
        reviewed_at=None,
        golden_set="booking_v1",
    )


class TestEvaluateAndGateVariant:
    @pytest.mark.asyncio
    async def test_evaluate_and_gate_variant_pass(
        self, mock_db_session, mock_variant
    ):
        """Variant with good scores should pass gate, weight stays >0."""
        with patch("src.father.selfimprove.optimizer_ops.evaluate_variant") as mock_eval:
            mock_eval.return_value = {
                "variant_id": 1,
                "golden_set": "booking_v1",
                "quality_score": 0.85,
                "latency_p99_ms": 1200,
                "passed": True,
                "min_quality_threshold": 0.7,
                "max_latency_threshold_ms": 5000,
                "details": [],
            }

            # Mock session.get to return variant
            async def mock_get(model, id):
                if model == ExperimentVariant:
                    return mock_variant
                return None

            mock_db_session.get = mock_get

            result = await evaluate_and_gate_variant(None, 1, "booking_v1")

            assert result["passed"] is True
            assert result["result"]["quality_score"] == 0.85
            assert result["action"] == "accepted"
            # Weight should remain > 0
            assert mock_variant.weight == 1.0

    @pytest.mark.asyncio
    async def test_evaluate_and_gate_variant_fail(
        self, mock_db_session, mock_variant
    ):
        """Variant with low scores should fail gate, weight set to 0."""
        with patch("src.father.selfimprove.optimizer_ops.evaluate_variant") as mock_eval:
            mock_eval.return_value = {
                "variant_id": 1,
                "golden_set": "booking_v1",
                "quality_score": 0.45,
                "latency_p99_ms": 1200,
                "passed": False,
                "min_quality_threshold": 0.7,
                "max_latency_threshold_ms": 5000,
                "details": [],
            }

            async def mock_get(model, id):
                if model == ExperimentVariant:
                    return mock_variant
                return None

            mock_db_session.get = mock_get

            result = await evaluate_and_gate_variant(None, 1, "booking_v1")

            assert result["passed"] is False
            assert result["result"]["quality_score"] == 0.45
            assert result["action"] == "rejected"
            # Weight should be set to 0
            assert mock_variant.weight == 0.0

    @pytest.mark.asyncio
    async def test_evaluate_and_gate_variant_missing_golden_set(
        self, mock_db_session, mock_variant
    ):
        """Missing golden set should be handled gracefully."""
        with patch("src.father.selfimprove.optimizer_ops.evaluate_variant") as mock_eval:
            mock_eval.side_effect = FileNotFoundError("Golden set not found: nonexistent")

            async def mock_get(model, id):
                if model == ExperimentVariant:
                    return mock_variant
                return None

            mock_db_session.get = mock_get

            result = await evaluate_and_gate_variant(None, 1, "nonexistent")

            assert result["passed"] is False
            assert "error" in result
            assert "Golden set not found" in result["error"]
            assert result["action"] == "error"


class TestApproveProposalWithGoldenSet:
    @pytest.mark.asyncio
    async def test_approve_proposal_runs_eval_gate_on_golden_set(
        self, mock_db_session, mock_proposal, mock_variant
    ):
        """approve_proposal should call evaluate_and_gate_variant when golden_set is set."""
        with patch("src.father.selfimprove.optimizer_ops.evaluate_and_gate_variant") as mock_gate:
            mock_gate.return_value = {
                "passed": True,
                "result": {"quality_score": 0.85, "passed": True},
                "action": "accepted",
            }

            async def mock_get(model, id):
                if model == OptimizerChangeProposal:
                    return mock_proposal
                elif model == ExperimentVariant:
                    return mock_variant
                return None

            mock_db_session.get = mock_get

            # Mock the variant query to return the variant
            mock_result = MagicMock()
            mock_scalars = MagicMock()
            mock_scalars.first = MagicMock(return_value=mock_variant)
            mock_result.scalars = MagicMock(return_value=mock_scalars)
            mock_db_session.execute = AsyncMock(return_value=mock_result)

            with patch("src.father.selfimprove.optimizer_ops.get_optimizer_config") as mock_config:
                mock_config.side_effect = lambda *args, **kwargs: {
                    "eval.min_quality": 0.7,
                    "eval.max_latency_p99_ms": 5000,
                    "eval.judge_model": "openai/gpt-oss-120b",
                }.get(args[1] if len(args) > 1 else args[0], kwargs.get("default"))

                result = await approve_proposal(None, 1, reviewed_by="human")

                assert result["ok"] is True
                # Verify evaluate_and_gate_variant was called with the variant ID
                mock_gate.assert_called_once_with(None, mock_variant.id, "booking_v1")

    @pytest.mark.asyncio
    async def test_approve_proposal_rejects_on_eval_gate_fail(
        self, mock_db_session, mock_proposal, mock_variant
    ):
        """approve_proposal should reject proposal when eval gate fails."""
        with patch("src.father.selfimprove.optimizer_ops.evaluate_and_gate_variant") as mock_gate:
            mock_gate.return_value = {
                "passed": False,
                "result": {"quality_score": 0.45, "passed": False},
                "action": "rejected",
            }

            async def mock_get(model, id):
                if model == OptimizerChangeProposal:
                    return mock_proposal
                elif model == ExperimentVariant:
                    return mock_variant
                return None

            mock_db_session.get = mock_get

            # Mock the variant query to return the variant
            mock_result = MagicMock()
            mock_scalars = MagicMock()
            mock_scalars.first = MagicMock(return_value=mock_variant)
            mock_result.scalars = MagicMock(return_value=mock_scalars)
            mock_db_session.execute = AsyncMock(return_value=mock_result)

            with patch("src.father.selfimprove.optimizer_ops.get_optimizer_config") as mock_config:
                mock_config.side_effect = lambda *args, **kwargs: {
                    "eval.min_quality": 0.7,
                    "eval.max_latency_p99_ms": 5000,
                    "eval.judge_model": "openai/gpt-oss-120b",
                }.get(args[1] if len(args) > 1 else args[0], kwargs.get("default"))

                result = await approve_proposal(None, 1, reviewed_by="human")

                assert result["ok"] is True
                # Proposal status should be updated to rejected
                assert mock_proposal.status == "rejected"
                # The evaluate_and_gate_variant function should have been called
                mock_gate.assert_called_once_with(None, mock_variant.id, "booking_v1")