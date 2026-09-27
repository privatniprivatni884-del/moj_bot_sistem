"""LLM-as-Judge evaluation logic."""

from __future__ import annotations

import json

from src.father.groq_client import chat_completion

__all__ = [
    "_judge_response",
]

# Braces are doubled so str.format() does not read them as replacement fields.
_JUDGE_PROMPT_TEMPLATE = """You are an expert evaluator. Compare the model output to the expected criteria.
Input: {user_input}
Model Output: {model_output}
Expected: {expected_criteria}
Score 0-100 for accuracy, completeness, and tone.
Return ONLY a JSON: {{"score": <int>, "reasoning": "<brief>"}}"""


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
