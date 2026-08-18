from __future__ import annotations

import os

from src.crews.father.config import FakeLLM
from src.father.groq_client import DEFAULT_GROQ_MODEL


def godfather_get_llm() -> FakeLLM:
    model = os.environ.get("GODFATHER_AI_MODEL", DEFAULT_GROQ_MODEL)
    return FakeLLM(model=model)
