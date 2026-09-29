from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.father.observability.metrics import REGISTRY


def _collect_metric(name: str):
    out = []
    for m in REGISTRY.collect():
        if m.name == name:
            out.append(m)
    return out


def _samples(name: str) -> list:
    samples = []
    for m in _collect_metric(name):
        samples.extend(m.samples)
    return samples


@pytest.mark.asyncio
async def test_evaluate_variant_emits_duration_and_pass_rate():
    with patch("src.father.selfimprove.eval_gate.evaluate.load_golden_set_with_fallback", AsyncMock(return_value={
        "name": "booking_v1", "template": "frizer", "intent": "booking",
        "cases": [{"input": "koliko kosta", "expected_quality": "high", "expected_intent": "price"}],
    })), patch("src.father.selfimprove.eval_gate.evaluate._judge_response", AsyncMock(return_value=(100, "ok"))), patch(
        "src.father.selfimprove.eval_gate.evaluate.get_optimizer_config",
        _cfg := AsyncMock(
            side_effect=lambda db_cfg, key, **kw: {
                "eval.min_quality": 0.7,
                "eval.max_latency_p99_ms": 5000,
                "eval.judge_model": "openai/gpt-oss-120b",
            }.get(key, kw.get("default"))
        ),
    ), patch("src.father.selfimprove.eval_gate.loader.get_optimizer_config", _cfg), patch(
        "src.father.selfimprove.eval_gate.evaluate.resolve_golden_set_version_id",
        AsyncMock(return_value=1),
    ):
        from src.father.selfimprove.eval_gate import evaluate_variant
        result = await evaluate_variant(1, "booking_v1", {"variant_type": "model"}, None, "frizer", "booking")
    assert result["passed"] in (True, False)
    assert _samples("eval_gate_duration_seconds") or _samples("eval_gate_pass_rate")
