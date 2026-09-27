"""LLM-as-Judge evaluation logic."""

from __future__ import annotations

import json
from typing import Any

from src.father.groq_client import chat_completion

__all__ = [
    "_judge_response",
]

_JUDGE_PROMPT_TEMPLATE = """You are an expert evaluator. Compare the model output to the expected criteria.
Input: {user_input}
Model Output: {model_output}
Expected: {expected_criteria}
Score 0-100 for accuracy, completeness, and tone.
Return ONLY a JSON: {"score": <int>, "reasoning": "<brief>"}"""


async def _judge_response(
    user_input: str,
    model_output: str,
    expected_criteria: str,
) -> dict[str, Any]:
    """Call Groq to judge a single response."""
    prompt = _JUDGE_PROMPT_TEMPLATE.format(
        user_input=user_input,
        model_output=model_output,
        expected_criteria=expected_criteria,
    )
    response = await chat_completion(
        system="You are an expert evaluator. Return only valid JSON.",
        user=prompt,
        model="llama-3.1-8b-instant",
        temperature=0.0,
    )
    try:
        return json.loads(response)
    except json.JSONDecodeError:
        return {"score": 0, "reasoning": "Failed to parse judge response"}
