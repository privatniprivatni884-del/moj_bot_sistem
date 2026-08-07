from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.godfather.analyst import run_analysis


@pytest.mark.asyncio
async def test_run_analysis_enriches_decision():
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(return_value='{"additional_insight": "Potrebno je azurirati 12 botova"}')

    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=mock_llm):
        result = await run_analysis(
            {
                "decision_type": "template_change",
                "summary": "Dodaj group_booking",
            }
        )

    assert "enriched_analysis" in result
    assert result["original_type"] == "template_change"


@pytest.mark.asyncio
async def test_run_analysis_with_cost_tracker():
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(return_value='{"additional_insight": "Potrebno je azurirati 12 botova"}')
    mock_llm.last_usage = MagicMock(prompt_tokens=100, completion_tokens=50)
    mock_llm.model = "llama3-70b-8192"
    cost_tracker = AsyncMock()

    with (
        patch("src.crews.godfather.analyst.godfather_get_llm", return_value=mock_llm),
        patch("src.crews.godfather.analyst.estimate_cost", return_value=0.0001),
    ):
        result = await run_analysis(
            {"decision_type": "template_change", "summary": "Dodaj group_booking"},
            cost_tracker=cost_tracker,
        )

    assert result["enriched_analysis"]["additional_insight"] == "Potrebno je azurirati 12 botova"
    cost_tracker.log_call.assert_awaited_once_with(
        agent_role="analyst",
        model="llama3-70b-8192",
        input_tokens=100,
        output_tokens=50,
        cost=0.0001,
        duration_ms=0,
    )


@pytest.mark.asyncio
async def test_run_analysis_llm_error():
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(side_effect=Exception("LLM down"))

    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=mock_llm):
        result = await run_analysis(
            {
                "decision_type": "template_change",
                "summary": "Dodaj group_booking",
            }
        )

    assert result["enriched_analysis"] == {"additional_insight": "Greska u analizi"}
    assert result["original_type"] == "template_change"


@pytest.mark.asyncio
async def test_run_analysis_invalid_json():
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(return_value="not json")

    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=mock_llm):
        result = await run_analysis(
            {
                "decision_type": "template_change",
                "summary": "Dodaj group_booking",
            }
        )

    assert result["enriched_analysis"] == {"additional_insight": "Greska u analizi"}
