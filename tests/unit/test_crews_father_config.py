from __future__ import annotations

from src.crews.father.config import father_get_llm


def test_father_llm_defaults():
    llm = father_get_llm()
    assert llm is not None
    assert "llama" in llm.model


def test_father_llm_uses_env(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("FATHER_AI_MODEL", "llama3-8b-8192")
    llm = father_get_llm()
    assert llm.model == "llama3-8b-8192"
