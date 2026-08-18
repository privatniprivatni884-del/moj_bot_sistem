from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.father.config import estimate_cost, father_get_llm
from src.father.groq_client import DEFAULT_GROQ_MODEL


def test_father_llm_defaults():
    llm = father_get_llm()
    assert llm is not None
    assert llm.model == DEFAULT_GROQ_MODEL


def test_father_llm_uses_env(monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("FATHER_AI_MODEL", "llama3-8b-8192")
    llm = father_get_llm()
    assert llm.model == "llama3-8b-8192"


def test_estimate_cost_known_model():
    cost = estimate_cost("llama3-70b-8192", input_tokens=1000, output_tokens=500)
    expected = (1000 * 0.59 + 500 * 0.79) / 1_000_000
    assert abs(cost - expected) < 0.0001


def test_estimate_cost_unknown_model():
    cost = estimate_cost("unknown-model", input_tokens=1000, output_tokens=500)
    expected = (1000 * 0.59 + 500 * 0.79) / 1_000_000
    assert abs(cost - expected) < 0.0001


def test_estimate_cost_zero():
    assert estimate_cost("llama3-70b-8192", 0, 0) == 0.0


@pytest.mark.asyncio
async def test_fake_llm_stores_last_usage():
    mock_usage = MagicMock()
    mock_usage.prompt_tokens = 50
    mock_usage.completion_tokens = 30
    mock_completion = MagicMock()
    mock_completion.choices[0].message.content = '{"ok": true}'
    mock_completion.usage = mock_usage

    with patch("groq.AsyncGroq") as mock_groq:
        mock_client = mock_groq.return_value
        mock_client.chat.completions.create = AsyncMock(return_value=mock_completion)
        llm = father_get_llm()
        result = await llm.generate("test prompt")

    assert result == '{"ok": true}'
    assert llm.last_usage is not None
    assert llm.last_usage.prompt_tokens == 50
    assert llm.last_usage.completion_tokens == 30
