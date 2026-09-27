"""Golden-set evaluation gate with LLM-as-Judge (SI-6/7-v1-1, §8)."""

from __future__ import annotations

from .evaluate import evaluate_variant, evaluate_variant_batch
from .judge import _judge_response
from .loader import _get_fallback_chain, load_golden_set, load_golden_set_with_fallback
from .schema import GOLDEN_SET_SCHEMA, _validate_golden_set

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
