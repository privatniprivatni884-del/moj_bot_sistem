from unittest.mock import AsyncMock, patch

import pytest

from src.father.selfimprove.assignment import get_variant_for_request
from src.models.father import ExperimentVariant


@pytest.mark.asyncio
@patch("src.father.selfimprove.assignment.get_variant_for_request_cross_template")
async def test_get_variant_uses_cross_template_path_when_enabled(mock_ct):
    v = ExperimentVariant(id=1, experiment_id=1, name="B", is_control=False)
    mock_ct.return_value = v

    with patch("src.father.selfimprove.assignment._resolve_template", new=AsyncMock(return_value="tpl_a")), \
         patch("src.father.selfimprove.assignment._select_experiment", new=AsyncMock()) as mock_sel:
        exp = AsyncMock()
        exp.id = 1
        exp.cross_template_enabled = True
        exp.holdout_percentage = 0.0
        exp.ramp_config = None
        mock_sel.return_value = exp

        result = await get_variant_for_request("bot1", "1", "sess1", "tpl_a", "intent")
        assert result is v
        mock_ct.assert_awaited_once()


@pytest.mark.asyncio
@patch("src.father.selfimprove.assignment.get_variant_for_request_cross_template")
@patch("src.father.selfimprove.bandit_assignment.get_variant_for_request", new_callable=AsyncMock)
async def test_get_variant_falls_through_when_cross_template_returns_none(mock_bandit, mock_ct):
    mock_ct.return_value = None
    mock_bandit.return_value = None

    with patch("src.father.selfimprove.assignment._resolve_template", new=AsyncMock(return_value="tpl_a")), \
         patch("src.father.selfimprove.assignment._select_experiment", new=AsyncMock()) as mock_sel, \
         patch("src.father.selfimprove.assignment._select_variant_by_weight") as mock_w, \
         patch("src.father.selfimprove.assignment._hash_to_float", return_value=0.5), \
         patch("src.father.selfimprove.assignment.assign_entity", new=AsyncMock()), \
         patch("src.father.selfimprove.assignment.get_bot_assignment", new=AsyncMock(return_value=None)), \
         patch("src.father.selfimprove.assignment.get_template_assignment", new=AsyncMock(return_value=None)), \
         patch("src.father.selfimprove.assignment.get_user_assignment", new=AsyncMock(return_value=None)), \
         patch("src.father.selfimprove.assignment._get_variants_for_experiment", new=AsyncMock()) as mock_variants:
        exp = AsyncMock()
        exp.id = 1
        exp.cross_template_enabled = True
        exp.bandit_enabled = False  # Ensure bandit path not taken
        exp.holdout_percentage = 0.0
        exp.ramp_config = None
        exp.cohort_enabled = False
        exp.cohort_allocation = {}
        exp.traffic_allocation = {}
        mock_sel.return_value = exp
        v = ExperimentVariant(id=2, experiment_id=1, name="B", is_control=False)
        mock_variants.return_value = [v]
        mock_w.return_value = v

        result = await get_variant_for_request("bot1", "1", "sess1", "tpl_a", "intent")
        assert result is not None
        mock_ct.assert_awaited_once()
        mock_bandit.assert_not_called()
        mock_w.assert_called_once()


@pytest.mark.asyncio
@patch("src.father.selfimprove.assignment.get_variant_for_request_cross_template")
@patch("src.father.selfimprove.bandit_assignment.get_variant_for_request", new_callable=AsyncMock)
async def test_get_variant_uses_bandit_when_enabled(mock_bandit, mock_ct):
    """Bandit experiment returns variant via bandit when both flags are true."""
    v_bandit = ExperimentVariant(id=1, experiment_id=1, name="bandit_variant", is_control=False)
    mock_bandit.return_value = v_bandit
    mock_ct.return_value = None

    with patch("src.father.selfimprove.assignment._resolve_template", new=AsyncMock(return_value="tpl_a")), \
         patch("src.father.selfimprove.assignment._select_experiment", new=AsyncMock()) as mock_sel, \
         patch.dict("os.environ", {"ABTEST_BANDIT_ENABLED": "true"}):
        exp = AsyncMock()
        exp.id = 1
        exp.cross_template_enabled = False
        exp.bandit_enabled = True
        exp.holdout_percentage = 0.0
        exp.ramp_config = None
        mock_sel.return_value = exp

        result = await get_variant_for_request("bot1", "1", "sess1", "tpl_a", "intent")
        assert result is v_bandit
        mock_bandit.assert_awaited_once()


@pytest.mark.asyncio
@patch("src.father.selfimprove.assignment.get_variant_for_request_cross_template")
@patch("src.father.selfimprove.bandit_assignment.get_variant_for_request", new_callable=AsyncMock)
async def test_get_variant_falls_to_v1_when_bandit_globally_disabled(mock_bandit, mock_ct):
    """ABTEST_BANDIT_ENABLED=false forces v1 even for bandit-enabled experiments."""
    mock_bandit.return_value = None
    mock_ct.return_value = None

    with patch("src.father.selfimprove.assignment._resolve_template", new=AsyncMock(return_value="tpl_a")), \
         patch("src.father.selfimprove.assignment._select_experiment", new=AsyncMock()) as mock_sel, \
         patch("src.father.selfimprove.assignment._select_variant_by_weight") as mock_w, \
         patch("src.father.selfimprove.assignment._hash_to_float", return_value=0.5), \
         patch("src.father.selfimprove.assignment.assign_entity", new=AsyncMock()), \
         patch("src.father.selfimprove.assignment.get_bot_assignment", new=AsyncMock(return_value=None)), \
         patch("src.father.selfimprove.assignment.get_template_assignment", new=AsyncMock(return_value=None)), \
         patch("src.father.selfimprove.assignment.get_user_assignment", new=AsyncMock(return_value=None)), \
         patch("src.father.selfimprove.assignment._get_variants_for_experiment", new=AsyncMock()) as mock_variants, \
         patch.dict("os.environ", {"ABTEST_BANDIT_ENABLED": "false"}):
        exp = AsyncMock()
        exp.id = 1
        exp.cross_template_enabled = False
        exp.bandit_enabled = True  # Experiment has bandit enabled
        exp.holdout_percentage = 0.0
        exp.ramp_config = None
        exp.cohort_enabled = False
        exp.cohort_allocation = {}
        exp.traffic_allocation = {}
        mock_sel.return_value = exp
        v_v1 = ExperimentVariant(id=2, experiment_id=1, name="v1_variant", is_control=False)
        mock_variants.return_value = [v_v1]
        mock_w.return_value = v_v1

        result = await get_variant_for_request("bot1", "1", "sess1", "tpl_a", "intent")
        assert result is v_v1
        mock_bandit.assert_not_called()
        mock_w.assert_called_once()


@pytest.mark.asyncio
@patch("src.father.selfimprove.assignment.get_variant_for_request_cross_template")
@patch("src.father.selfimprove.bandit_assignment.get_variant_for_request", new_callable=AsyncMock)
async def test_get_variant_uses_v1_when_experiment_bandit_disabled(mock_bandit, mock_ct):
    """Non-bandit experiment uses v1 fixed-weight assignment."""
    mock_bandit.return_value = None
    mock_ct.return_value = None

    with patch("src.father.selfimprove.assignment._resolve_template", new=AsyncMock(return_value="tpl_a")), \
         patch("src.father.selfimprove.assignment._select_experiment", new=AsyncMock()) as mock_sel, \
         patch("src.father.selfimprove.assignment._select_variant_by_weight") as mock_w, \
         patch("src.father.selfimprove.assignment._hash_to_float", return_value=0.5), \
         patch("src.father.selfimprove.assignment.assign_entity", new=AsyncMock()), \
         patch("src.father.selfimprove.assignment.get_bot_assignment", new=AsyncMock(return_value=None)), \
         patch("src.father.selfimprove.assignment.get_template_assignment", new=AsyncMock(return_value=None)), \
         patch("src.father.selfimprove.assignment.get_user_assignment", new=AsyncMock(return_value=None)), \
         patch("src.father.selfimprove.assignment._get_variants_for_experiment", new=AsyncMock()) as mock_variants, \
         patch.dict("os.environ", {"ABTEST_BANDIT_ENABLED": "true"}):
        exp = AsyncMock()
        exp.id = 1
        exp.cross_template_enabled = False
        exp.bandit_enabled = False  # Experiment does NOT have bandit enabled
        exp.holdout_percentage = 0.0
        exp.ramp_config = None
        exp.cohort_enabled = False
        exp.cohort_allocation = {}
        exp.traffic_allocation = {}
        mock_sel.return_value = exp
        v_v1 = ExperimentVariant(id=2, experiment_id=1, name="v1_variant", is_control=False)
        mock_variants.return_value = [v_v1]
        mock_w.return_value = v_v1

        result = await get_variant_for_request("bot1", "1", "sess1", "tpl_a", "intent")
        assert result is v_v1
        mock_bandit.assert_not_called()
        mock_w.assert_called_once()
