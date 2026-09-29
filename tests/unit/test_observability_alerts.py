# tests/unit/test_observability_alerts.py
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.father.observability.alerts import Alert, AlertNotifier


@pytest.mark.asyncio
async def test_send_logs_structured_line(caplog):
    notifier = AlertNotifier()
    with patch("src.father.observability.alerts.os.environ", {"ALERTMANAGER_WEBHOOK_URL": "", "SLACK_WEBHOOK_URL": ""}):
        with caplog.at_level("WARNING", logger="src.father.observability.alerts"):
            await notifier.send(Alert("TestAlert", "warning", "summary", {}, {}))
    assert any("TestAlert" in r.message for r in caplog.records)


@pytest.mark.asyncio
async def test_send_calls_alertmanager_when_configured():
    notifier = AlertNotifier()
    env = {
        "ALERTMANAGER_WEBHOOK_URL": "http://am:9093/api/v1/alerts",
        "SLACK_WEBHOOK_URL": "",
    }
    mock_post = AsyncMock()
    with patch("src.father.observability.alerts.os.environ", env):
        with patch("aiohttp.ClientSession.post", mock_post):
            await notifier.send(Alert("CircuitBreakerOpen", "critical", "cb open", {"cb": "llm"}, {}))
    mock_post.assert_called()
