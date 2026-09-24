"""Golden-set evaluation gate with LLM-as-Judge (SI-6/7-v1-1, §8)."""

from __future__ import annotations

import asyncio
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import jsonschema

from src.father.groq_client import chat_completion
from src.father.observability import metrics
from src.father.selfimprove.golden_set_metadata import resolve_golden_set_version_id
from src.father.selfimprove.optimizer_config import get_optimizer_config
from src.father.selfimprove.variant_executor import execute_variant

__all__ = [
    "evaluate_variant",
    "evaluate_variant_batch",
    "load_golden_set",
    "load_golden_set_with_fallback",
]

_GOLDEN_SETS_DIR = Path(__file__).parent.parent.parent.parent / "tests" / "fixtures" / "golden_sets"

GOLDEN_SET_SCHEMA = {
    "type": "object",
    "required": ["name", "template", "intent", "cases"],
    "properties": {
        "name": {"type": "string", "minLength": 1},
        "template": {"type": "string", "minLength": 1},
        "intent": {"type": "string", "minLength": 1},
        "cases": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["input", "expected_intent", "expected_quality"],
                "properties": {
                    "input": {"type": "string", "minLength": 1},
                    "expected_intent": {"type": "string", "minLength": 1},
                    "expected_quality": {"type": "string", "minLength": 1},
                },
                "additionalProperties": False,
            },
        },
    },
    "additionalProperties": False,
}

_JUDGE_PROMPT_TEMPLATE = """You are an expert evaluator. Compare the model output to the expected criteria.
Input: {user_input}
Model Output: {model_output}
Expected: {expected_criteria}
Score 0-100 for accuracy, completeness, and tone.
Return ONLY a JSON: {{\"score\": <int>, \"reasoning\": \"<brief>\"}}"""


def _validate_golden_set(data: dict) -> None:
    """Validate golden set against schema. Raises jsonschema.ValidationError on failure."""
    jsonschema.validate(instance=data, schema=GOLDEN_SET_SCHEMA)


def load_golden_set(name: str) -> dict:
    """Load a golden set JSON fixture by name (exact match, no fallback)."""
    path = _GOLDEN_SETS_DIR / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"Golden set not found: {path}")
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    _validate_golden_set(data)
    return data


async def _get_fallback_chain(db_cfg, template: str | None, intent: str | None) -> list[str]:
    """Build fallback chain from optimizer config."""
    require_exact = await get_optimizer_config(
        None, "eval.golden_set_require_exact_match", default=False
    )

    chain = []
    if name := f"template_{template}" if template else None:
        chain.append(name)
    if name := f"intent_{intent}" if intent else None:
        chain.append(name)
    chain.append("global_default")

    # If exact match required, only return the first (original) name
    if require_exact:
        return [c for c in chain if c != "global_default" or len(chain) == 1]
    return chain


async def load_golden_set_with_fallback(
    name: str,
    template: str | None = None,
    intent: str | None = None,
    db_cfg: Any = None,
) -> dict:
    """
    Load a golden set with fallback chain support.

    Tries exact name first, then falls back through:
    1. template_{template} (e.g., "frizer")
    2. intent_{intent} (e.g., "booking")
    3. global_default

    Controlled by optimizer config:
    - eval.golden_set_fallback_chain: list of template strings
    - eval.golden_set_require_exact_match: if True, no fallback
    """
    # Try exact match first
    try:
        return load_golden_set(name)
    except FileNotFoundError:
        pass

    # Check if exact match is required
    require_exact = await get_optimizer_config(
        None, "eval.golden_set_require_exact_match", default=False
    )
    if require_exact:
        raise FileNotFoundError(f"Golden set not found (exact match required): {name}")

    # Build fallback chain
    chain = []
    template_name = f"template_{template}" if template else None
    intent_name = f"intent_{intent}" if intent else None

    if template_name:
        chain.append(template_name)
    if intent_name:
        chain.append(intent_name)
    chain.append("global_default")

    # Try each candidate in fallback chain
    for candidate in chain:
        try:
            return load_golden_set(candidate)
        except FileNotFoundError:
            continue
        except jsonschema.ValidationError as e:
            raise ValueError(f"Golden set '{candidate}' failed schema validation: {e.message}")

    # Nothing found
    raise FileNotFoundError(f"Golden set not found: {name}. Tried fallback chain: {chain}")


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
    template: str | None = None,
    intent: str | None = None,
    golden_set_version_id: int | None = None,
) -> dict[str, Any]:
    """Evaluate a variant against a golden set using LLM-as-Judge.

    Args:
        variant_id: Experiment variant ID (used for logging/tracking)
        golden_set_name: Name of the golden set fixture (e.g., "booking_v1")
        variant_config: Dict with prompt_version_id, prompt_text, model, variant_type
        db_cfg: Database config for loading optimizer config
        template: Template name for fallback chain (e.g., "frizer")
        intent: Intent category for fallback chain (e.g., "booking")
        golden_set_version_id: Optional explicit golden set version ID.
            If not provided, latest active version for `golden_set_name` is used.

    Returns:
        Dict with quality_score (0-1), latency_p99_ms, passed (bool), details (list),
        golden_set_version_id (int) - the version ID used for evaluation
    """
    # Resolve golden set version ID
    resolved_version_id = await resolve_golden_set_version_id(db_cfg, golden_set_name, golden_set_version_id)

    golden_set = await load_golden_set_with_fallback(golden_set_name, template, intent)

    # Load thresholds from optimizer config
    min_quality = await get_optimizer_config(None, "eval.min_quality", default=0.7)
    max_latency_ms = await get_optimizer_config(None, "eval.max_latency_p99_ms", default=5000)
    judge_model = await get_optimizer_config(
        None, "eval.judge_model", default="openai/gpt-oss-120b"
    )

    # Resolve variant config
    config = variant_config or {}
    variant_type = config.get("variant_type", "model")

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
                model_output = await execute_variant(
                    "prompt", {"prompt": config.get("prompt_text", "")}, context=user_input
                )
            elif variant_type == "model":
                model_output = await execute_variant(
                    "model",
                    {"model": config.get("model", "openai/gpt-oss-120b"), "temperature": 0.1},
                    messages=(config.get("prompt_text", ""), user_input),
                )
            else:
                model_output = await execute_variant(variant_type, config, input_data=user_input)
        except Exception as e:
            model_output = f"ERROR: {e}"
        elapsed_ms = (time.perf_counter() - start) * 1000
        latencies.append(elapsed_ms)

        # LLM-as-Judge evaluation
        score, reasoning = await _judge_response(user_input, model_output, expected, judge_model)
        scores.append(score / 100.0)  # Normalize to 0-1

        details.append(
            {
                "input": user_input,
                "output": model_output,
                "expected": expected,
                "score": score,
                "reasoning": reasoning,
                "latency_ms": elapsed_ms,
            }
        )

    # Aggregate metrics
    quality_score = statistics.mean(scores) if scores else 0.0
    latency_p99_ms = (
        statistics.quantiles(latencies, n=100)[98]
        if len(latencies) >= 2
        else (latencies[0] if latencies else 0)
    )

    # Prometheus metrics (SI-6/7 v1-6)
    if metrics.metric_enabled():
        variant_label = str(variant_id)
        metrics.eval_gate_duration.labels(variant_id=variant_label, gate_type="judge").observe(latency_p99_ms / 1000.0)
        metrics.eval_gate_pass_rate.labels(variant_id=variant_label, gate_type="judge").set(quality_score)
        metrics.golden_set_coverage.labels(golden_set_name=golden_set_name).set(
            len(golden_set["cases"]) / max(1, len(golden_set["cases"]))
        )

    passed = (quality_score >= min_quality) and (latency_p99_ms <= max_latency_ms)

    return {
        "variant_id": variant_id,
        "golden_set": golden_set_name,
        "golden_set_version_id": resolved_version_id,
        "quality_score": round(quality_score, 4),
        "latency_p99_ms": round(latency_p99_ms, 2),
        "passed": passed,
        "min_quality_threshold": min_quality,
        "max_latency_threshold_ms": max_latency_ms,
        "details": details,
    }


async def evaluate_variant_batch(
    items: list[dict],
    max_concurrent_golden_sets: int = 3,
    db_cfg: Any = None,
) -> dict:
    """Evaluate multiple variants across golden sets (v1-19, spec §3.1).

    Items are grouped by ``golden_set_name``; groups run in parallel bounded
    by ``max_concurrent_golden_sets`` while items within a group run
    sequentially. Per-item failures are captured in ``errors`` and do not
    abort the rest of the batch.

    Args:
        items: List of per-item dicts with ``variant_id`` (required) and
            ``golden_set_name`` (required), plus optional ``golden_set_version_id``,
            ``variant_config``, ``template``, ``intent``.
        max_concurrent_golden_sets: Max number of golden sets evaluated in
            parallel (clamped to 1-10).
        db_cfg: Database config for loading optimizer config.

    Returns:
        Dict with ``results``, ``errors``, ``aggregate``, and ``execution_meta``.
    """
    max_concurrent = max(1, min(10, max_concurrent_golden_sets))
    total_items = len(items)
    if total_items == 0:
        return {
            "results": [],
            "errors": [],
            "aggregate": {
                "total": 0,
                "passed": 0,
                "failed": 0,
                "errors": 0,
                "mean_quality": 0.0,
                "p99_latency_ms": 0,
                "by_golden_set": {},
            },
            "execution_meta": {
                "total_duration_ms": 0,
                "golden_sets_executed_parallel": 0,
                "items_per_golden_set_sequential": True,
            },
        }

    start = time.perf_counter()

    # Group by golden set, preserving first-seen order and item order within group.
    grouped: dict[str, list[dict]] = defaultdict(list)
    for item in items:
        grouped[item["golden_set_name"]].append(item)
    group_names = list(grouped.keys())

    results: list[dict] = []
    errors: list[dict] = []
    semaphore = asyncio.Semaphore(max_concurrent)

    async def run_group(group_name: str) -> None:
        async with semaphore:
            for item in grouped[group_name]:
                try:
                    result = await evaluate_variant(
                        item["variant_id"],
                        item["golden_set_name"],
                        variant_config=item.get("variant_config"),
                        db_cfg=db_cfg,
                        template=item.get("template"),
                        intent=item.get("intent"),
                        golden_set_version_id=item.get("golden_set_version_id"),
                    )
                    results.append(result)
                except FileNotFoundError as e:
                    errors.append(
                        {
                            "variant_id": item["variant_id"],
                            "golden_set": group_name,
                            "error": str(e),
                            "error_type": "NOT_FOUND",
                        }
                    )
                except ValueError as e:
                    errors.append(
                        {
                            "variant_id": item["variant_id"],
                            "golden_set": group_name,
                            "error": str(e),
                            "error_type": "SCHEMA_INVALID",
                        }
                    )
                except Exception as e:
                    errors.append(
                        {
                            "variant_id": item["variant_id"],
                            "golden_set": group_name,
                            "error": str(e),
                            "error_type": "EVAL_ERROR",
                        }
                    )

    await asyncio.gather(*(run_group(name) for name in group_names))

    total_duration_ms = int((time.perf_counter() - start) * 1000)

    # Aggregate metrics from successful evaluations only.
    passed = sum(1 for r in results if r["passed"])
    failed = len(results) - passed
    mean_quality = (
        statistics.mean(r["quality_score"] for r in results) if results else 0.0
    )
    p99_latency_ms = max((r["latency_p99_ms"] for r in results), default=0)

    by_golden_set: dict[str, dict] = {}
    for name in group_names:
        group_results = [r for r in results if r["golden_set"] == name]
        group_errors = [e for e in errors if e["golden_set"] == name]
        group_passed = sum(1 for r in group_results if r["passed"])
        by_golden_set[name] = {
            "total": len(grouped[name]),
            "passed": group_passed,
            "failed": len(group_results) - group_passed,
            "errors": len(group_errors),
            "mean_quality": (
                statistics.mean(r["quality_score"] for r in group_results)
                if group_results
                else 0.0
            ),
        }

    return {
        "results": results,
        "errors": errors,
        "aggregate": {
            "total": total_items,
            "passed": passed,
            "failed": failed,
            "errors": len(errors),
            "mean_quality": round(mean_quality, 4),
            "p99_latency_ms": p99_latency_ms,
            "by_golden_set": by_golden_set,
        },
        "execution_meta": {
            "total_duration_ms": total_duration_ms,
            "golden_sets_executed_parallel": len(group_names),
            "items_per_golden_set_sequential": True,
        },
    }
