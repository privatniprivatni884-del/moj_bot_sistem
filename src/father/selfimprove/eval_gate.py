"""Golden-set evaluation gate with LLM-as-Judge (SI-6/7-v1-1, §8).

This module re-exports from the eval_gate subpackage for backward compatibility.
"""

from __future__ import annotations

from src.father.selfimprove.eval_gate import (
    GOLDEN_SET_SCHEMA,
    _get_fallback_chain,
    _judge_response,
    _validate_golden_set,
    evaluate_variant,
    evaluate_variant_batch,
    load_golden_set,
    load_golden_set_with_fallback,
)

__all__ = [
    "evaluate_variant",
    "evaluate_variant_batch",
    "load_golden_set",
    "load_golden_set_with_fallback",
    "GOLDEN_SET_SCHEMA",
    "_validate_golden_set",
    "_get_fallback_chain",
    "_judge_response",
]
