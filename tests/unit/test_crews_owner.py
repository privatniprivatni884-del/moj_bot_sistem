from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest

from src.crews.father.owner_crew import analyze_owner
from src.crews.models import MentorInsight


@pytest.mark.asyncio
async def test_analyze_owner_returns_insight():
    owner_data = {
        "id": 1,
        "business_name": "Salon Ana",
        "service_count": 0,
        "employee_count": 0,
    }
    mock_llm = MagicMock()
    mock_llm.generate.return_value = (
        '{"action": "ask_owner", "message": "Nemate usluga", "target": "owner", "severity": "warning"}'
    )

    with patch("src.crews.father.owner_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_owner(owner_data)

    assert isinstance(result, MentorInsight)
    assert result.action == "ask_owner"


@pytest.mark.asyncio
async def test_analyze_owner_empty_services():
    owner_data = {
        "id": 1,
        "business_name": "Novi Salon",
        "service_count": 0,
        "employee_count": 0,
    }
    mock_llm = MagicMock()
    mock_llm.generate.return_value = (
        '{"action": "alert", "message": "Vlasnik nema usluga", "target": "owner", "severity": "warning"}'
    )

    with patch("src.crews.father.owner_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_owner(owner_data)

    assert result.action == "alert"
    assert result.severity == "warning"
