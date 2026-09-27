"""Main evaluation entry points."""

from __future__ import annotations

import asyncio
from typing import Any

from src.father.observability import metrics
from src.father.selfimprove.variant_executor import execute_variant

from .judge import _judge_response
from .loader import load_golden_set_with_fallback

__all__ = [
    "evaluate_variant",
    "evaluate_variant_batch",
]


async def evaluate_variant(
    db_cfg,
    variant_id: int,
    golden_set_name: str,
) -> dict[str, Any]:
    """Evaluate a single variant against a golden set."""
    golden_set = await load_golden_set_with_fallback(db_cfg, golden_set_name)
    template = golden_set.get("template", "*")
    intent = golden_set.get("intent", "*")

    results = []
    for case in golden_set["cases"]:
        try:
            variant_result = await execute_variant(
                db_cfg,
                variant_id=variant_id,
                prompt=case["input"],
                template=template,
                intent=intent,
            )
            model_output = variant_result.get("output", "")
            judge = await _judge_response(
                user_input=case["input"],
                model_output=model_output,
                expected_criteria=f"Intent: {case['expected_intent']}, Quality: {case['expected_quality']}",
            )
            results.append({
                "case_input": case["input"],
                "expected_intent": case["expected_intent"],
                "expected_quality": case["expected_quality"],
                "model_output": model_output,
                "score": judge.get("score", 0),
                "reasoning": judge.get("reasoning", ""),
            })
        except Exception as e:
            results.append({
                "case_input": case["input"],
                "error": str(e),
                "score": 0,
            })

    scores = [r["score"] for r in results if "score" in r]
    avg_score = sum(scores) / len(scores) if scores else 0
    passed = avg_score >= 70  # threshold

    # Emit metric
    try:
        metrics.llm_eval_score.observe(avg_score)
    except Exception:
        pass

    return {
        "variant_id": variant_id,
        "golden_set": golden_set_name,
        "average_score": avg_score,
        "passed": passed,
        "details": results,
    }


async def evaluate_variant_batch(
    db_cfg,
    variant_ids: list[int],
    golden_set_name: str,
) -> list[dict[str, Any]]:
    """Evaluate multiple variants against the same golden set."""
    return await asyncio.gather(*[
        evaluate_variant(db_cfg, vid, golden_set_name) for vid in variant_ids
    ])
