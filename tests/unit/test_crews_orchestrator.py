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
