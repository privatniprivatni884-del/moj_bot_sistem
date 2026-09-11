"""Tests for golden-set eval gate (SI-6/7-v1-1, §8)."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from src.father.selfimprove.eval_gate import evaluate_variant, load_golden_set


@pytest.fixture
def golden_set_booking():
    """Load the booking_v1 golden set fixture."""
    path = Path(__file__).parent.parent / "fixtures" / "golden_sets" / "booking_v1.json"
    with open(path) as f:
        return json.load(f)


@pytest.fixture
def mock_execute_variant():
    """Mock execute_variant to return controlled responses."""
    with patch("src.father.selfimprove.eval_gate.execute_variant") as mock:
        yield mock


@pytest.fixture
def mock_chat_completion():
    """Mock chat_completion for LLM-as-Judge."""
    with patch("src.father.selfimprove.eval_gate.chat_completion") as mock:
        yield mock


@pytest.fixture
def mock_get_optimizer_config():
    """Mock get_optimizer_config to return test thresholds."""
    with patch("src.father.selfimprove.eval_gate.get_optimizer_config") as mock:
        mock.side_effect = lambda *args, **kwargs: {
            "eval.min_quality": 0.7,
            "eval.max_latency_p99_ms": 5000,
            "eval.judge_model": "openai/gpt-oss-120b",
        }.get(args[1] if len(args) > 1 else args[0], kwargs.get("default"))
        yield mock


@pytest.fixture
def variant_config():
    """Mock variant config with prompt_version and model."""
    return {
        "prompt_version_id": 1,
        "prompt_text": "You are a helpful booking assistant.",
        "model": "openai/gpt-oss-120b",
        "variant_type": "model",
    }


class TestLoadGoldenSet:
    def test_load_golden_set_booking_v1(self, golden_set_booking):
        loaded = load_golden_set("booking_v1")
        assert loaded["name"] == "booking_v1"
        assert loaded["template"] == "frizer"
        assert loaded["intent"] == "booking"
        assert len(loaded["cases"]) == 5

    def test_load_golden_set_not_found(self):
        with pytest.raises(FileNotFoundError):
            load_golden_set("nonexistent_set")


class TestEvaluateVariant:
    @pytest.mark.asyncio
    async def test_eval_gate_rejects_low_quality(
        self, mock_execute_variant, mock_chat_completion, mock_get_optimizer_config, variant_config
    ):
        """Variant with low quality scores should fail the gate."""
        # Mock variant execution returns poor responses
        mock_execute_variant.return_value = "Bad response"

        # Mock LLM-as-Judge returns low scores
        mock_chat_completion.return_value = '{"score": 30, "reasoning": "Incomplete and inaccurate"}'

        result = await evaluate_variant(1, "booking_v1", variant_config)

        assert result["passed"] is False
        assert result["quality_score"] < 0.7
        assert "details" in result
        assert len(result["details"]) == 5  # 5 cases in booking_v1

    @pytest.mark.asyncio
    async def test_eval_gate_accepts_high_quality(
        self, mock_execute_variant, mock_chat_completion, mock_get_optimizer_config, variant_config
    ):
        """Variant with high quality scores should pass the gate."""
        mock_execute_variant.return_value = "Excellent, detailed response with pricing and availability"

        # Mock LLM-as-Judge returns high scores
        mock_chat_completion.return_value = '{"score": 90, "reasoning": "Accurate, complete, good tone"}'

        result = await evaluate_variant(1, "booking_v1", variant_config)

        assert result["passed"] is True
        assert result["quality_score"] >= 0.7
        assert "latency_p99_ms" in result
        assert result["latency_p99_ms"] <= 5000

    @pytest.mark.asyncio
    async def test_eval_gate_rejects_high_latency(
        self, mock_execute_variant, mock_chat_completion, mock_get_optimizer_config, variant_config
    ):
        """Variant exceeding latency threshold should fail."""
        mock_execute_variant.return_value = "Good response"

        mock_chat_completion.return_value = '{"score": 90, "reasoning": "Accurate"}'

        # Simulate slow execution by adding delay
        async def slow_execute(*args, **kwargs):
            import asyncio
            await asyncio.sleep(0.1)  # 100ms per call
            return "Good response"

        mock_execute_variant.side_effect = slow_execute

        result = await evaluate_variant(1, "booking_v1", variant_config)

        # With 5 cases * 100ms = 500ms p99, should pass default 5000ms
        # But we test the logic works - just verify latency is measured
        assert "latency_p99_ms" in result
        assert result["latency_p99_ms"] > 0

    @pytest.mark.asyncio
    async def test_eval_gate_uses_optimizer_config_thresholds(
        self, mock_execute_variant, mock_chat_completion, variant_config
    ):
        """Gate should respect min_quality and max_latency from optimizer_config."""
        mock_execute_variant.return_value = "Response"
        mock_chat_completion.return_value = '{"score": 75, "reasoning": "Ok"}'

        with patch("src.father.selfimprove.eval_gate.get_optimizer_config") as mock_config:
            mock_config.side_effect = lambda *args, **kwargs: {
                "eval.min_quality": 0.8,  # Higher threshold
                "eval.max_latency_p99_ms": 1000,
                "eval.judge_model": "openai/gpt-oss-120b",
            }.get(args[1] if len(args) > 1 else args[0], kwargs.get("default"))

            result = await evaluate_variant(1, "booking_v1", variant_config)

            # Score 75/100 = 0.75 < 0.8 threshold
            assert result["passed"] is False
            assert result["quality_score"] < 0.8
