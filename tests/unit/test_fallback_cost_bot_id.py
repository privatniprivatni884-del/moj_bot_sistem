from __future__ import annotations

import pytest
from sqlalchemy import select

from src.father.routes.fallback import _log_cost
from src.models.father import AiCostLog


@pytest.mark.asyncio
async def test_fallback_log_cost_persists_bot_id(sm, monkeypatch):
    async with sm() as session:
        await _log_cost(session, "gpt-test", 10, True, bot_id="BOT-123")
        row = (await session.execute(select(AiCostLog))).scalar_one()
        assert row.bot_id == "BOT-123"
        assert row.agent_role == "fallback"
        assert row.model == "gpt-test"
        assert row.duration_ms == 10
        assert row.success is True
        assert row.cost == 0.0
        assert row.input_tokens == 0
        assert row.output_tokens == 0
