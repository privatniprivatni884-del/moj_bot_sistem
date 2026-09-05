"""Tests for cross-template scheduler crons (SI-5 v2-4 §11.4, §11.5)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest


@pytest.mark.asyncio
async def test_cron_bridge_guardrails_short_circuits_without_flag():
    from src.father.selfimprove.cross_template_scheduler import cron_bridge_guardrails

    with patch("src.father.selfimprove.cross_template_scheduler._env_bool", return_value=False), \
         patch("src.father.selfimprove.cross_template_scheduler.get_sessionmaker") as mock_sm:
        result = await cron_bridge_guardrails({"db_cfg": MagicMock()})
        assert result is None
        mock_sm.assert_not_called()


@pytest.mark.asyncio
async def test_cron_version_check_short_circuits_without_flag():
    from src.father.selfimprove.cross_template_scheduler import cron_cross_template_version_check

    with patch("src.father.selfimprove.cross_template_scheduler._env_bool", return_value=False), \
         patch("src.father.selfimprove.cross_template_scheduler.get_sessionmaker") as mock_sm:
        result = await cron_cross_template_version_check({"db_cfg": MagicMock()})
        assert result is None
        mock_sm.assert_not_called()
