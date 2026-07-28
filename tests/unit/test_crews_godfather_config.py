from __future__ import annotations

from src.crews.godfather.config import godfather_get_llm


def test_godfather_llm_defaults():
    llm = godfather_get_llm()
    assert llm is not None
    assert "llama" in llm.model
