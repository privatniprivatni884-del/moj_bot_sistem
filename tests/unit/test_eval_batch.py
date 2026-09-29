"""Tests for evaluate_variant_batch (v1-19)."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from src.father.selfimprove.eval_gate import evaluate_variant_batch


@pytest.fixture
def golden_set_booking():
    """Load the booking_v1 golden set fixture."""
    path = Path(__file__).parent.parent / "fixtures" / "golden_sets" / "booking_v1.json"
    with open(path) as f:
        return json.load(f)


@pytest.fixture
def mock_execute_variant():
    """Mock execute_variant to return controlled responses."""
    with patch("src.father.selfimprove.eval_gate.evaluate.execute_variant") as mock:
        yield mock


@pytest.fixture
def mock_chat_completion():
    """Mock chat_completion for LLM-as-Judge."""
    with patch("src.father.selfimprove.eval_gate.judge.chat_completion") as mock:
        mock.return_value = '{"score": 90, "reasoning": "Accurate"}'
        yield mock


@pytest.fixture
def mock_load_golden_set_with_fallback(golden_set_booking):
    """Mock load_golden_set_with_fallback to return the booking fixture."""
    async def mock_loader(*args, **kwargs):
        return golden_set_booking
    with patch("src.father.selfimprove.eval_gate.evaluate.load_golden_set_with_fallback") as mock:
        mock.side_effect = mock_loader
        yield mock


@pytest.fixture
def mock_get_optimizer_config():
    """Mock get_optimizer_config to return test thresholds."""
    with patch("src.father.selfimprove.eval_gate.evaluate.get_optimizer_config") as mock, \
         patch("src.father.selfimprove.eval_gate.loader.get_optimizer_config") as loader_mock:
        mock.side_effect = loader_mock.side_effect = lambda *args, **kwargs: {
            "eval.min_quality": 0.7,
            "eval.max_latency_p99_ms": 5000,
            "eval.judge_model": "openai/gpt-oss-120b",
        }.get(args[1] if len(args) > 1 else args[0], kwargs.get("default"))
        yield mock


@pytest.fixture
def mock_resolve_version_id():
    """Patch resolve_golden_set_version_id to return a fixed version."""
    with patch("src.father.selfimprove.eval_gate.evaluate.resolve_golden_set_version_id") as mock:
        mock.return_value = 1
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


class TestEvaluateVariantBatch:
    @pytest.mark.asyncio
    async def test_batch_groups_by_golden_set_and_sequential(
        self, mock_execute_variant, mock_chat_completion, mock_get_optimizer_config,
        variant_config, mock_load_golden_set_with_fallback, mock_resolve_version_id
    ):
        """2 items same golden set -> one evaluation per item, 2 results."""
        items = [
            {"variant_id": 1, "golden_set_name": "booking_v1", "variant_config": variant_config},
            {"variant_id": 2, "golden_set_name": "booking_v1", "variant_config": variant_config},
        ]

        result = await evaluate_variant_batch(items, max_concurrent_golden_sets=2, db_cfg=None)

        assert len(result["results"]) == 2
        assert result["results"][0]["variant_id"] == 1
        assert result["results"][1]["variant_id"] == 2
        assert result["errors"] == []

    @pytest.mark.asyncio
    async def test_batch_parallel_across_golden_sets(
        self, mock_execute_variant, mock_chat_completion, mock_get_optimizer_config,
        variant_config, mock_load_golden_set_with_fallback, mock_resolve_version_id
    ):
        """2 items different golden sets, max_concurrent=2 -> both succeed."""
        items = [
            {"variant_id": 1, "golden_set_name": "booking_v1", "variant_config": variant_config},
            {"variant_id": 2, "golden_set_name": "other_set", "variant_config": variant_config},
        ]

        result = await evaluate_variant_batch(items, max_concurrent_golden_sets=2, db_cfg=None)

        assert len(result["results"]) == 2
        assert result["aggregate"]["passed"] == 2
        assert result["aggregate"]["errors"] == 0

    @pytest.mark.asyncio
    async def test_batch_partial_error_does_not_break_others(
        self, mock_execute_variant, mock_chat_completion, mock_get_optimizer_config,
        variant_config, mock_load_golden_set_with_fallback, mock_resolve_version_id
    ):
        """One item with missing golden set -> NOT_FOUND error, other still runs."""
        async def loader(name, *args, **kwargs):
            if name == "missing_set":
                raise FileNotFoundError(f"Golden set not found: {name}")
            import json as _json
            path = Path(__file__).parent.parent / "fixtures" / "golden_sets" / "booking_v1.json"
            with open(path) as f:
                return _json.load(f)

        mock_load_golden_set_with_fallback.side_effect = loader

        items = [
            {"variant_id": 1, "golden_set_name": "missing_set", "variant_config": variant_config},
            {"variant_id": 2, "golden_set_name": "booking_v1", "variant_config": variant_config},
        ]

        result = await evaluate_variant_batch(items, db_cfg=None)

        assert len(result["results"]) == 1
        assert result["results"][0]["variant_id"] == 2
        assert len(result["errors"]) == 1
        assert result["errors"][0]["variant_id"] == 1
        assert result["errors"][0]["error_type"] == "NOT_FOUND"
        assert result["aggregate"]["errors"] == 1

    @pytest.mark.asyncio
    async def test_batch_aggregate_only_from_successful(
        self, mock_execute_variant, mock_chat_completion, mock_get_optimizer_config,
        variant_config, mock_load_golden_set_with_fallback, mock_resolve_version_id
    ):
        """1 pass + 1 error -> aggregate counts only successful for mean_quality."""
        async def loader(name, *args, **kwargs):
            if name == "missing_set":
                raise FileNotFoundError(f"Golden set not found: {name}")
            import json as _json
            path = Path(__file__).parent.parent / "fixtures" / "golden_sets" / "booking_v1.json"
            with open(path) as f:
                return _json.load(f)

        mock_load_golden_set_with_fallback.side_effect = loader

        items = [
            {"variant_id": 1, "golden_set_name": "missing_set", "variant_config": variant_config},
            {"variant_id": 2, "golden_set_name": "booking_v1", "variant_config": variant_config},
        ]

        result = await evaluate_variant_batch(items, db_cfg=None)

        assert result["aggregate"]["total"] == 2
        assert result["aggregate"]["passed"] == 1
        assert result["aggregate"]["failed"] == 0
        assert result["aggregate"]["errors"] == 1
        assert result["aggregate"]["mean_quality"] == result["results"][0]["quality_score"]

    @pytest.mark.asyncio
    async def test_batch_aggregate_by_golden_set(
        self, mock_execute_variant, mock_chat_completion, mock_get_optimizer_config,
        variant_config, mock_load_golden_set_with_fallback, mock_resolve_version_id
    ):
        """Mixed golden sets -> per-set aggregation is correct."""
        items = [
            {"variant_id": 1, "golden_set_name": "booking_v1", "variant_config": variant_config},
            {"variant_id": 2, "golden_set_name": "booking_v1", "variant_config": variant_config},
            {"variant_id": 3, "golden_set_name": "other_set", "variant_config": variant_config},
        ]

        result = await evaluate_variant_batch(items, max_concurrent_golden_sets=2, db_cfg=None)

        by = result["aggregate"]["by_golden_set"]
        assert by["booking_v1"]["total"] == 2
        assert by["booking_v1"]["passed"] == 2
        assert by["booking_v1"]["errors"] == 0
        assert by["other_set"]["total"] == 1
        assert by["other_set"]["passed"] == 1

    @pytest.mark.asyncio
    async def test_batch_execution_meta(
        self, mock_execute_variant, mock_chat_completion, mock_get_optimizer_config,
        variant_config, mock_load_golden_set_with_fallback, mock_resolve_version_id
    ):
        """execution_meta reports parallel golden set count and sequential items."""
        items = [
            {"variant_id": 1, "golden_set_name": "booking_v1", "variant_config": variant_config},
            {"variant_id": 2, "golden_set_name": "booking_v1", "variant_config": variant_config},
            {"variant_id": 3, "golden_set_name": "other_set", "variant_config": variant_config},
        ]

        result = await evaluate_variant_batch(items, max_concurrent_golden_sets=2, db_cfg=None)

        meta = result["execution_meta"]
        assert isinstance(meta["total_duration_ms"], int)
        assert meta["golden_sets_executed_parallel"] == 2
        assert meta["items_per_golden_set_sequential"] is True

    @pytest.mark.asyncio
    async def test_batch_semaphore_limits_concurrency(
        self, variant_config
    ):
        """max_concurrent_golden_sets=1 -> at most one evaluation runs at a time."""
        items = [
            {"variant_id": 1, "golden_set_name": "booking_v1", "variant_config": variant_config},
            {"variant_id": 2, "golden_set_name": "other_set", "variant_config": variant_config},
        ]

        active = 0
        max_active = 0

        async def slow_eval(*args, **kwargs):
            nonlocal active, max_active
            active += 1
            max_active = max(max_active, active)
            await asyncio.sleep(0.1)
            active -= 1
            return {
                "variant_id": args[0],
                "golden_set": args[1],
                "golden_set_version_id": 1,
                "quality_score": 0.9,
                "latency_p99_ms": 100,
                "passed": True,
                "details": [],
            }

        with patch("src.father.selfimprove.eval_gate.evaluate.evaluate_variant", new=slow_eval):
            result = await evaluate_variant_batch(items, max_concurrent_golden_sets=1, db_cfg=None)

        assert max_active == 1
        assert len(result["results"]) == 2

    @pytest.mark.asyncio
    async def test_batch_empty_items_returns_empty_result(self):
        """Empty items list -> empty results/errors and zero aggregate."""
        result = await evaluate_variant_batch([], db_cfg=None)

        assert result["results"] == []
        assert result["errors"] == []
        assert result["aggregate"]["total"] == 0

    @pytest.mark.asyncio
    async def test_batch_passthrough_returns_golden_set_key(
        self, mock_execute_variant, mock_chat_completion, mock_get_optimizer_config,
        variant_config, mock_load_golden_set_with_fallback, mock_resolve_version_id
    ):
        """Result keeps 'golden_set' key (not renamed) per design decision A1."""
        items = [
            {"variant_id": 1, "golden_set_name": "booking_v1", "variant_config": variant_config},
        ]

        result = await evaluate_variant_batch(items, db_cfg=None)

        assert result["results"][0]["golden_set"] == "booking_v1"
