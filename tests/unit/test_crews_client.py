from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.father.client_crew import analyze_clients
from src.crews.models import ClientInsight


@pytest.mark.asyncio
async def test_analyze_clients_returns_insight():
    client_data = {
        "client_name": "Marko",
        "cancellations": 2,
        "no_shows": 1,
    }
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(
        return_value=(
            '{"action": "alert_client", "message": "Marko ima 2 otkazivanja", '
            '"client_name": "Marko", "severity": "warning"}'
        )
    )

    with patch("src.crews.father.client_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_clients(client_data)

    assert isinstance(result, ClientInsight)
    assert result.client_name == "Marko"
    assert result.severity == "warning"


@pytest.mark.asyncio
async def test_analyze_clients_with_cost_tracker():
    client_data = {
        "client_name": "Marko",
        "cancellations": 2,
        "no_shows": 1,
    }
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(
        return_value=(
            '{"action": "nothing", "message": "Sve OK", "client_name": "Marko", "severity": "info"}'
        )
    )
    mock_llm.last_usage = MagicMock(prompt_tokens=100, completion_tokens=50)
    mock_llm.model = "llama3-70b-8192"
    cost_tracker = AsyncMock()

    with (
        patch("src.crews.father.client_crew.father_get_llm", return_value=mock_llm),
        patch("src.crews.father.client_crew.estimate_cost", return_value=0.0001),
    ):
        result = await analyze_clients(client_data, cost_tracker=cost_tracker)

    assert result.action == "nothing"
    cost_tracker.log_call.assert_awaited_once_with(
        agent_role="client_crew",
        model="llama3-70b-8192",
        input_tokens=100,
        output_tokens=50,
        cost=0.0001,
        duration_ms=0,
    )


@pytest.mark.asyncio
async def test_analyze_clients_llm_error():
    client_data = {
        "client_name": "Marko",
        "cancellations": 2,
        "no_shows": 1,
    }
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(side_effect=Exception("LLM down"))

    with patch("src.crews.father.client_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_clients(client_data)

    assert isinstance(result, ClientInsight)
    assert result.action == "nothing"
    assert result.message == "Greska u analizi"
    assert result.client_name == "Marko"


@pytest.mark.asyncio
async def test_analyze_clients_empty_data():
    client_data = {}
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(
        return_value=(
            '{"action": "nothing", "message": "Sve OK", "client_name": "", "severity": "info"}'
        )
    )

    with patch("src.crews.father.client_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_clients(client_data)

    assert isinstance(result, ClientInsight)
    assert result.action == "nothing"
