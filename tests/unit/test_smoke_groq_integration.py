"""Integration smoke test — verifies prompt templates + JSON parsing work end-to-end.

Calls real Groq API if available, otherwise uses a mock to verify the
code path (prompt formatting, JSON parsing, fallback handling).
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest

from src.crews.godfather.analyst import run_analysis
from src.crews.godfather.strategist_crew import analyze_escalation


def _check_groq_reachable() -> bool:
    """Return True if Groq API is reachable from this environment."""
    from dotenv import load_dotenv

    load_dotenv()
    import os

    from groq import Groq

    try:
        client = Groq(api_key=os.environ.get("GROQ_API_KEY", ""))
        client.chat.completions.create(
            model="llama-3.3-70b-versatile",
            messages=[{"role": "user", "content": "Say OK"}],
            max_tokens=5,
        )
        return True
    except Exception:
        return False


GROQ_REACHABLE = _check_groq_reachable()


@pytest.mark.asyncio
async def test_strategist_prompt_and_parsing():
    """Verify Groq API responds and returns valid StrategistDecision.

    If Groq is unreachable, mocks the LLM and verifies parsing code path.
    """
    escalation = {
        "decision_type": "no_show",
        "summary": "Klijent je zakazao termin za 15:00, ali niko nije dosao. "
        "Father predlaze da se klijentu ponudi novi termin.",
        "risk_level": "medium",
    }

    if not GROQ_REACHABLE:
        mock_json = json.dumps(
            {
                "decision": "approved",
                "summary": "Test zakljucak",
                "analysis": "Test analiza",
                "solution": "Test resenje",
                "alternatives": ["alt1"],
                "risks": [],
                "impact": "Test uticaj",
                "cost_estimate": "0",
            }
        )
        with patch("src.crews.godfather.strategist_crew.godfather_get_llm") as mock_get_llm:
            mock_llm = mock_get_llm.return_value
            mock_llm.generate = AsyncMock(return_value=mock_json)
            decision = await analyze_escalation(escalation)
    else:
        decision = await analyze_escalation(escalation)

    assert decision.decision in ("approved", "rejected", "need_human")
    assert decision.summary
    assert decision.analysis
    assert decision.solution
    print(f"\n=== Strategist decision ===\n{decision.model_dump_json(indent=2)}\n")


@pytest.mark.asyncio
async def test_analyst_prompt_and_parsing():
    """Verify Analyst prompt template and JSON enrichment work.

    If Groq is unreachable, mocks the LLM and verifies parsing code path.
    """
    escalation = {
        "decision_type": "cancelation",
        "summary": "Klijent je otkazao 3 termina uzastopno. "
        "Potencijalni gubitak ili nezadovoljstvo.",
    }

    if not GROQ_REACHABLE:
        mock_json = json.dumps({"sentiment": "negative", "risk": "high"})
        with patch("src.crews.godfather.analyst.godfather_get_llm") as mock_get_llm:
            mock_llm = mock_get_llm.return_value
            mock_llm.generate = AsyncMock(return_value=mock_json)
            result = await run_analysis(escalation)
    else:
        result = await run_analysis(escalation)

    assert result["original_type"] == "cancelation"
    assert result["enriched_analysis"]
    print(f"\n=== Analyst result ===\n{json.dumps(result, indent=2, ensure_ascii=False)}\n")
