from __future__ import annotations

from unittest.mock import MagicMock, patch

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
    mock_llm.generate.return_value = (
        '{"action": "alert_client", "message": "Marko ima 2 otkazivanja", '
        '"client_name": "Marko", "severity": "warning"}'
    )

    with patch("src.crews.father.client_crew.father_get_llm", return_value=mock_llm):
        result = await analyze_clients(client_data)

    assert isinstance(result, ClientInsight)
    assert result.client_name == "Marko"
    assert result.severity == "warning"
