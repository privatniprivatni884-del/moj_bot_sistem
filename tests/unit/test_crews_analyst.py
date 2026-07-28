from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.crews.godfather.analyst import run_analysis
from src.crews.models import StrategistDecision


@pytest.mark.asyncio
async def test_run_analysis_enriches_decision():
    mock_llm = MagicMock()
    mock_llm.generate.return_value = '{"additional_insight": "Potrebno je azurirati 12 botova"}'

    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=mock_llm):
        result = await run_analysis({
            "decision_type": "template_change",
            "summary": "Dodaj group_booking",
        })

    assert "enriched_analysis" in result
    assert result["original_type"] == "template_change"
