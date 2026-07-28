from __future__ import annotations

import os

from src.crews.father.config import FakeLLM


def godfather_get_llm() -> FakeLLM:
    model = os.environ.get("GODFATHER_AI_MODEL", "llama-3.3-70b-versatile")
    return FakeLLM(model=model)
