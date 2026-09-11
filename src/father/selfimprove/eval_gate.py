"""Golden-set evaluation gate with LLM-as-Judge (SI-6/7-v1-1, §8)."""
from __future__ import annotations

import json
import statistics
import time
from pathlib import Path
from typing import Any

from src.father.groq_client import chat_completion
from src.father.selfimprove.optimizer_config import get_optimizer_config
from src.father.selfimprove.variant_executor import execute_variant

__all__ = ["evaluate_variant", "load_golden_set"]

_GOLDEN_SETS_DIR = Path(__file__).parent.parent.parent.parent / "tests" / "fixtures" / "golden_sets"

_JUDGE_PROMPT_TEMPLATE = """You are an expert evaluator. Compare the model output to the expected criteria.
Input: {user_input}
Model Output: {model_output}
Expected: {expected_criteria}
Score 0-100 for accuracy, completeness, and tone.
Return ONLY a JSON: {{\"score\": <int>, \"reasoning\": \"<brief>\"}}"""


def load_golden_set(name: str) -> dict:
    """Load a golden set JSON fixture by name."""
    path = _GOLDEN_SETS_DIR / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"Golden set not found: {path}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


async def _judge_response(
    user_input: str,
    model_output: str,
    expected_criteria: str,
    judge_model: str,
) -> tuple[int, str]:
    """Call LLM-as-Judge to score a single response."""
    prompt = _JUDGE_PROMPT_TEMPLATE.format(
        user_input=user_input,
        model_output=model_output,
        expected_criteria=expected_criteria,
    )
    try:
        response = await chat_completion(prompt, "", model=judge_model, temperature=0.0)
        data = json.loads(response.strip())
        return int(data.get("score", 0)), data.get("reasoning", "")
    except (json.JSONDecodeError, ValueError, KeyError):
        return 0, "Failed to parse judge response"


async def evaluate_variant(
    variant_id: int,
    golden_set_name: str,
    variant_config: dict[str, Any] | None = None,
    db_cfg: Any = None,
) -> dict[str, Any]:
    """Evaluate a variant against a golden set using LLM-as-Judge.

    Args:
        variant_id: Experiment variant ID (used for logging/tracking)
        golden_set_name: Name of the golden set fixture (e.g., "booking_v1")
        variant_config: Dict with prompt_version_id, prompt_text, model, variant_type
        db_cfg: Database config for loading optimizer config

    Returns:
        Dict with quality_score (0-1), latency_p99_ms, passed (bool), details (list)
    """
    golden_set = load_golden_set(golden_set_name)

    # Load thresholds from optimizer config
    min_quality = await get_optimizer_config(db_cfg, "eval.min_quality", default=0.7)
    max_latency_ms = await get_optimizer_config(db_cfg, "eval.max_latency_p99_ms", default=5000)
    judge_model = await get_optimizer_config(db_cfg, "eval.judge_model", default="openai/gpt-oss-120b")

    # Resolve variant config
    config = variant_config or {}
    prompt_text = config.get("prompt_text", "")
    model = config.get("model", "openai/gpt-oss-120b")
    variant_type = config.get("variant_type", "model")

    # Prepare executor config based on variant type
    if variant_type == "prompt":
        executor_config = {"prompt": prompt_text}
    elif variant_type == "model":
        executor_config = {"model": model, "temperature": 0.1}
    else:
        executor_config = config

    latencies = []
    scores = []
    details = []

    for case in golden_set["cases"]:
        user_input = case["input"]
        expected = case.get("expected_quality", case.get("expected_intent", ""))

        # Measure execution latency
        start = time.perf_counter()
        try:
            if variant_type == "prompt":
                model_output = await execute_variant("prompt", executor_config, context=user_input)
            elif variant_type == "model":
                model_output = await execute_variant("model", executor_config, messages=(prompt_text, user_input))
            else:
                model_output = await execute_variant(variant_type, executor_config, input_data=user_input)
        except Exception as e:
            model_output = f"ERROR: {e}"
        elapsed_ms = (time.perf_counter() - start) * 1000
        latencies.append(elapsed_ms)

        # LLM-as-Judge evaluation
        score, reasoning = await _judge_response(user_input, model_output, expected, judge_model)
        scores.append(score / 100.0)  # Normalize to 0-1

        details.append({
            "input": user_input,
            "output": model_output,
            "expected": expected,
            "score": score,
            "reasoning": reasoning,
            "latency_ms": elapsed_ms,
        })

    # Aggregate metrics
    quality_score = statistics.mean(scores) if scores else 0.0
    latency_p99_ms = statistics.quantiles(latencies, n=100)[98] if len(latencies) >= 2 else (latencies[0] if latencies else 0)

    passed = (quality_score >= min_quality) and (latency_p99_ms <= max_latency_ms)

    return {
        "variant_id": variant_id,
        "golden_set": golden_set_name,
        "quality_score": round(quality_score, 4),
        "latency_p99_ms": round(latency_p99_ms, 2),
        "passed": passed,
        "min_quality_threshold": min_quality,
        "max_latency_threshold_ms": max_latency_ms,
        "details": details,
    }
