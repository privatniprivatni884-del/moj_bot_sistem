from __future__ import annotations

import os

from src.father.groq_client import DEFAULT_GROQ_MODEL

GROQ_MODEL_PRICING: dict[str, tuple[float, float]] = {
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "llama-3.1-8b-instant": (0.05, 0.08),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    prices = GROQ_MODEL_PRICING.get(model, (0.59, 0.79))
    return (input_tokens * prices[0] + output_tokens * prices[1]) / 1_000_000


class FakeLLM:
    """Lightweight async LLM wrapper (no crewai package due to Python 3.14)."""

    def __init__(self, model: str, api_key: str | None = None):
        self.model = model
        self.api_key = api_key or ""
        self.last_usage = None

    async def generate(self, prompt: str) -> str:
        from groq import AsyncGroq

        client = AsyncGroq(api_key=self.api_key or os.environ.get("GROQ_API_KEY", ""))
        completion = await client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        self.last_usage = completion.usage
        return completion.choices[0].message.content or ""


def father_get_llm() -> FakeLLM:
    model = os.environ.get("FATHER_AI_MODEL", DEFAULT_GROQ_MODEL)
    return FakeLLM(model=model)


def father_ai_enabled() -> bool:
    return os.environ.get("FATHER_AI_ENABLED", "").lower() == "true"
