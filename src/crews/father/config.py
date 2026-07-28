from __future__ import annotations

import os


class FakeLLM:
    """Lightweight LLM wrapper (no crewai package due to Python 3.14)."""

    def __init__(self, model: str, api_key: str | None = None):
        self.model = model
        self.api_key = api_key or ""

    def generate(self, prompt: str) -> str:
        from groq import Groq

        client = Groq(api_key=self.api_key or os.environ.get("GROQ_API_KEY", ""))
        completion = client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        return completion.choices[0].message.content or ""


def father_get_llm() -> FakeLLM:
    model = os.environ.get("FATHER_AI_MODEL", "llama3-70b-8192")
    return FakeLLM(model=model)
