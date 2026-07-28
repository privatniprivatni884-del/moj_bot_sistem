from __future__ import annotations

import os

from src.crews.father.config import FakeLLM


def godfather_get_llm() -> FakeLLM:
    model = os.environ.get("GODFATHER_AI_MODEL", "llama3-70b-8192")
    return FakeLLM(model=model)
