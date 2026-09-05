from unittest.mock import AsyncMock, MagicMock

import pytest

from src.models.father import CrossTemplateBridge, Experiment


@pytest.mark.asyncio
async def test_cross_template_variant_returns_none_when_no_bridge():
    from src.father.selfimprove.cross_template_assignment import _get_cross_template_variant
    exp = Experiment(
        id=1, name="ct", template="tpl_a", status="running",
        variant_type="ab", cross_template_enabled=True,
        target_templates=["tpl_b"], traffic_allocation={"control": "A", "variants": ["B"]},
    )
    mock_session = AsyncMock()
    mock_session.execute.return_value = MagicMock()
    mock_session.execute.return_value.scalars.return_value.all.return_value = []
    result = await _get_cross_template_variant(
        exp, "tpl_a", "bot1", "user1", "sess1", "intent", mock_session, None
    )
    assert result is None


@pytest.mark.asyncio
async def test_check_bridge_capacity_blocks_at_concurrent_limit():
    from src.father.selfimprove.cross_template_assignment import _check_bridge_capacity
    bridge = CrossTemplateBridge(
        id=1, source_template="a", target_template="b", industry_category="cat",
        similarity_score=0.9, status="canary", canary_percentage=0.1,
        max_concurrent_experiments=3, current_experiments=3,
    )
    assert await _check_bridge_capacity(bridge) is False


@pytest.mark.asyncio
async def test_check_bridge_capacity_allows_under_limit():
    from src.father.selfimprove.cross_template_assignment import _check_bridge_capacity
    bridge = CrossTemplateBridge(
        id=1, source_template="a", target_template="b", industry_category="cat",
        similarity_score=0.9, status="canary", canary_percentage=0.1,
        max_concurrent_experiments=3, current_experiments=1,
    )
    assert await _check_bridge_capacity(bridge) is True
