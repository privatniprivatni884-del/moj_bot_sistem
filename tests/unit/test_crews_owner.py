from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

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
    mock_llm.generate = AsyncMock(return_value='{"action": "ask_owner", "message": "Nemate usluga", "target": "owner", "severity": "warning"}')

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
    mock_llm.generate = AsyncMock(return_value='{"action": "alert", "message": "Vlasnik nema usluga", "target": "owner", "severity": "warning"}')

    with patch("src.crews.father.owner_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_owner(owner_data)

    assert result.action == "alert"
    assert result.severity == "warning"


@pytest.mark.asyncio
async def test_analyze_owner_with_cost_tracker():
    owner_data = {
        "business_name": "Salon Ana",
        "service_count": 5,
        "employee_count": 3,
    }
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(
        return_value='{"action": "nothing", "message": "Sve OK", "target": "owner", "severity": "info"}'
    )
    mock_llm.last_usage = MagicMock(prompt_tokens=100, completion_tokens=50)
    mock_llm.model = "llama3-70b-8192"
    cost_tracker = AsyncMock()

    with (
        patch("src.crews.father.owner_crew.father_get_llm", return_value=mock_llm),
        patch("src.crews.father.owner_crew.estimate_cost", return_value=0.0001),
    ):
        result = await analyze_owner(owner_data, cost_tracker=cost_tracker)

    assert result.action == "nothing"
    cost_tracker.log_call.assert_awaited_once_with(
        agent_role="owner_crew",
        model="llama3-70b-8192",
        input_tokens=100,
        output_tokens=50,
        cost=0.0001,
        duration_ms=0,
    )


@pytest.mark.asyncio
async def test_analyze_owner_llm_error():
    owner_data = {
        "business_name": "Salon Ana",
        "service_count": 5,
        "employee_count": 3,
    }
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(side_effect=Exception("LLM down"))

    with patch("src.crews.father.owner_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_owner(owner_data)

    assert isinstance(result, MentorInsight)
    assert result.action == "nothing"
    assert result.message == "Greska u analizi"


@pytest.mark.asyncio
async def test_analyze_owner_empty_data():
    owner_data = {}
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(
        return_value='{"action": "nothing", "message": "Sve OK", "target": "owner", "severity": "info"}'
    )

    with patch("src.crews.father.owner_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_owner(owner_data)

    assert isinstance(result, MentorInsight)
    assert result.action == "nothing"
