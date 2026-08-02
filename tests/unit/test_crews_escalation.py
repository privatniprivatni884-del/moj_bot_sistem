from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.father.escalation import EscalationManager
from src.crews.models import EscalationRequest, MentorInsight


@pytest.mark.asyncio
async def test_should_escalate_feature_request():
    manager = EscalationManager()
    insight = MentorInsight(
        action="escalate", message="3 bota traze group_booking", severity="warning"
    )
    assert manager.should_escalate(insight, {}) is True


@pytest.mark.asyncio
async def test_should_not_escalate_info():
    manager = EscalationManager()
    insight = MentorInsight(action="nothing", message="Sve ok", severity="info")
    assert manager.should_escalate(insight, {}) is False


@pytest.mark.asyncio
async def test_escalation_pushes_to_db():
    manager = EscalationManager()
    req = EscalationRequest(source_bot_id="bot-1", reason="test", severity="warning")

    db_cfg = MagicMock()
    with patch(
        "src.crews.father.escalation.save_escalation", new_callable=AsyncMock, return_value=1
    ):
        with patch("src.crews.father.escalation.log_decision_event", new_callable=AsyncMock):
            result = await manager.push(db_cfg, req)

    assert result == 1


@pytest.mark.asyncio
async def test_should_escalate_critical_severity():
    manager = EscalationManager()
    insight = MentorInsight(action="nothing", message="Sve kritično", severity="critical")
    assert manager.should_escalate(insight, {}) is True
