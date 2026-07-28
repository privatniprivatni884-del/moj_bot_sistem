from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.crews.father.db import (
    get_clients_with_changes,
    get_owners_with_changes,
    save_decision,
    save_escalation,
    save_insight,
)
from src.crews.models import EscalationRequest, MentorInsight


@pytest.mark.asyncio
async def test_save_insight():
    db_cfg = MagicMock(spec=DatabaseConfig)
    insight = MentorInsight(action="ask_owner", message="Test poruka")

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        await save_insight(db_cfg, "test-bot", insight)

    session.add.assert_called_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_save_escalation():
    db_cfg = MagicMock(spec=DatabaseConfig)
    req = EscalationRequest(source_bot_id="bot-1", reason="test", severity="warning")

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        await save_escalation(db_cfg, req)

    session.add.assert_called_once()
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_get_owners_with_changes_returns_list():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.execute.return_value = MagicMock()
    session.execute.return_value.all.return_value = [
        (1, 12345, "Salon", "Europe/Belgrade", 3, 2)
    ]
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        results = await get_owners_with_changes(db_cfg)
    assert isinstance(results, list)
