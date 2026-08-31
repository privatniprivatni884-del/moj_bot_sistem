from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.config import DatabaseConfig
from src.crews.godfather.db import get_pending_escalations
from src.models.father import AiDecision, AiCostLog


@pytest.fixture
async def sm():
    from src.models.base import Base

    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        yield _sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.mark.asyncio
async def test_pending_escalations_include_bot_id(sm, monkeypatch):
    async with sm() as session:
        dec = AiDecision(
            decision_type="content_gap",
            status="pending",
            escalated_to="godfather",
            summary="test escalation",
            details=json.dumps({"source_bot_id": "BOT-123", "gap_type": "service", "name": "test"}),
            risk_level="info",
        )
        session.add(dec)
        await session.commit()

    db_cfg = MagicMock(spec=DatabaseConfig)
    monkeypatch.setattr("src.crews.godfather.db.get_sessionmaker", lambda _cfg: sm)
    pending = await get_pending_escalations(db_cfg)
    assert pending and "bot_id" in pending[0]
    assert pending[0]["bot_id"] == "BOT-123"
    assert pending[0]["decision_type"] == "content_gap"


@pytest.mark.asyncio
async def test_strategist_log_call_receives_bot_id():
    from src.crews.godfather.strategist_crew import analyze_escalation
    from unittest.mock import AsyncMock, MagicMock, patch

    escalation = {
        "id": 1,
        "bot_id": "BOT-123",
        "decision_type": "test",
        "summary": "test escalation",
        "risk_level": "info",
    }

    cost_tracker = MagicMock()
    cost_tracker.log_call = AsyncMock()

    with patch("src.crews.godfather.strategist_crew.godfather_get_llm") as mock_get_llm:
        mock_llm = MagicMock()
        mock_llm.generate = AsyncMock(return_value='{"decision": "approved", "summary": "ok", "analysis": "fine", "solution": "do it", "alternatives": [], "risks": [], "impact": "good", "cost_estimate": "low"}')
        mock_llm.last_usage = MagicMock()
        mock_llm.last_usage.prompt_tokens = 10
        mock_llm.last_usage.completion_tokens = 5
        mock_llm.model = "gpt-test"
        mock_get_llm.return_value = mock_llm

        with patch("src.crews.godfather.strategist_crew.estimate_cost", return_value=0.001):
            await analyze_escalation(escalation, cost_tracker=cost_tracker)

    cost_tracker.log_call.assert_awaited_once()
    call_kwargs = cost_tracker.log_call.call_args.kwargs
    assert call_kwargs["bot_id"] == "BOT-123"
    assert call_kwargs["agent_role"] == "strategist"


@pytest.mark.asyncio
async def test_analyst_log_call_receives_bot_id():
    from src.crews.godfather.analyst import run_analysis
    from unittest.mock import AsyncMock, MagicMock, patch

    escalation = {
        "id": 1,
        "bot_id": "BOT-456",
        "decision_type": "test",
        "summary": "test escalation",
    }

    cost_tracker = MagicMock()
    cost_tracker.log_call = AsyncMock()

    with patch("src.crews.godfather.analyst.godfather_get_llm") as mock_get_llm:
        mock_llm = MagicMock()
        mock_llm.generate = AsyncMock(return_value='{"additional_insight": "test"}')
        mock_llm.last_usage = MagicMock()
        mock_llm.last_usage.prompt_tokens = 10
        mock_llm.last_usage.completion_tokens = 5
        mock_llm.model = "gpt-test"
        mock_get_llm.return_value = mock_llm

        with patch("src.crews.godfather.analyst.estimate_cost", return_value=0.001):
            await run_analysis(escalation, cost_tracker=cost_tracker)

    cost_tracker.log_call.assert_awaited_once()
    call_kwargs = cost_tracker.log_call.call_args.kwargs
    assert call_kwargs["bot_id"] == "BOT-456"
    assert call_kwargs["agent_role"] == "analyst"