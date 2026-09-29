from __future__ import annotations

from src.father.selfimprove.optimizer_config import (
    DEFAULT_AUTO_ROLLBACK_CONFIG,
    DEFAULT_EVAL_CONFIG,
)


def test_eval_config_has_required_keys():
    for key in ("min_quality", "max_latency_p99_ms", "judge_model"):
        assert key in DEFAULT_EVAL_CONFIG, f"missing eval.{key}"


def test_auto_rollback_config_has_required_keys():
    for key in ("enabled", "min_pulls", "sigma_multiplier", "check_interval_hours"):
        assert key in DEFAULT_AUTO_ROLLBACK_CONFIG, f"missing auto_rollback.{key}"
