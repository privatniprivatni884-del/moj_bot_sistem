from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.observability.cost_budget import BudgetExceeded, CostBudget


@pytest.mark.asyncio
async def test_daily_spend_global_from_db():
    budget = CostBudget(global_daily_limit_usd=50.0)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.scalar.return_value = 10.0
    sm = MagicMock(return_value=session)
    with patch("src.father.observability.cost_budget.get_sessionmaker", return_value=sm):
        assert await budget.daily_spend("global") == 10.0


@pytest.mark.asyncio
async def test_daily_spend_variant_from_db():
    budget = CostBudget(global_daily_limit_usd=50.0)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.scalar.return_value = 3.0
    sm = MagicMock(return_value=session)
    with patch("src.father.observability.cost_budget.get_sessionmaker", return_value=sm):
        assert await budget.daily_spend("variant:42") == 3.0


@pytest.mark.asyncio
async def test_global_exceed_raises():
    db_cfg = MagicMock()
    budget = CostBudget(global_daily_limit_usd=1.0, db_cfg=db_cfg)
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.scalar.return_value = 0.9  # DB spend
    sm = MagicMock(return_value=session)
    with patch("src.father.observability.cost_budget.get_sessionmaker", return_value=sm):
        with pytest.raises(BudgetExceeded):
            await budget.check_and_record(variant_id=None, cost_usd=0.2)  # 1.1 > 1.0


@pytest.mark.asyncio
async def test_variant_exceed_raises():
    db_cfg = MagicMock()
    budget = CostBudget(global_daily_limit_usd=100.0, variant_limits_usd={42: 0.5}, db_cfg=db_cfg)
    session = AsyncMock()
    session.__aenter__.return_value = session
    # first scalar -> global amount (1.0), second scalar -> variant amount
    session.scalar.side_effect = [1.0, 0.4]
    sm = MagicMock(return_value=session)
    with patch("src.father.observability.cost_budget.get_sessionmaker", return_value=sm):
        with pytest.raises(BudgetExceeded):
            await budget.check_and_record(variant_id=42, cost_usd=0.2)  # 0.6 > 0.5
