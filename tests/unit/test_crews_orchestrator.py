from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.godfather.orchestrator import Orchestrator


@pytest.mark.asyncio
async def test_orchestrator_approves_decision():
    db_cfg = MagicMock()

    with (
        patch("src.crews.godfather.orchestrator.update_decision_status", new_callable=AsyncMock),
        patch("src.crews.godfather.orchestrator.log_decision_event", new_callable=AsyncMock),
    ):
        orch = Orchestrator(db_cfg)
        result = await orch.approve(1, solution={"action": "update_template"})

    assert result is True


@pytest.mark.asyncio
async def test_orchestrator_rejects_decision():
    db_cfg = MagicMock()

    with (
        patch("src.crews.godfather.orchestrator.update_decision_status", new_callable=AsyncMock),
        patch("src.crews.godfather.orchestrator.log_decision_event", new_callable=AsyncMock),
    ):
        orch = Orchestrator(db_cfg)
        result = await orch.reject(1, reason="not needed")

    assert result is True


@pytest.mark.asyncio
async def test_orchestrator_needs_human():
    db_cfg = MagicMock()

    with (
        patch("src.crews.godfather.orchestrator.update_decision_status", new_callable=AsyncMock),
        patch("src.crews.godfather.orchestrator.log_decision_event", new_callable=AsyncMock),
    ):
        orch = Orchestrator(db_cfg)
        result = await orch.need_human(1, reason="needs review")

    assert result is True
