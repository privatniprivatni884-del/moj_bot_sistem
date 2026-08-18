from __future__ import annotations

from src.crews.godfather.config import godfather_get_llm
from src.father.groq_client import DEFAULT_GROQ_MODEL


def test_godfather_llm_defaults():
    llm = godfather_get_llm()
    assert llm is not None
    assert llm.model == DEFAULT_GROQ_MODEL


def test_godfather_llm_uses_env(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("GODFATHER_AI_MODEL", "llama3-8b-8192")
    llm = godfather_get_llm()
    assert llm.model == "llama3-8b-8192"
