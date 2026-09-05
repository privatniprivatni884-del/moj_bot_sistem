from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class MockExperiment:
    def __init__(self, **kwargs):
        for k, v in kwargs.items():
            setattr(self, k, v)


@pytest.mark.asyncio
async def test_aggregate_results_cross_template_returns_source():
    from src.father.selfimprove.cross_template_analysis import aggregate_results_cross_template
    with patch("src.father.selfimprove.cross_template_analysis.get_sessionmaker") as mock_sm, \
         patch("src.father.selfimprove.cross_template_analysis.aggregate_results_by_template", new=AsyncMock(return_value=MagicMock())), \
         patch("src.father.selfimprove.cross_template_analysis.compute_cross_template_metrics", new=AsyncMock(return_value={"canary_metrics": {}, "propagated_variants": {}, "total_propagated_entries": 0})):
        mock_session = MagicMock()
        mock_session.get = AsyncMock(return_value=MockExperiment(id=1, cross_template_enabled=True, template="tpl_a", target_templates=["tpl_b"]))
        mock_sessionmaker = MagicMock()
        mock_sessionmaker.return_value.__aenter__.return_value = mock_session
        mock_sm.return_value = mock_sessionmaker

        result = await aggregate_results_cross_template(1, 7, None)
        assert "source_template" in result
        assert "target_templates" in result
        assert "cross_template" in result


@pytest.mark.asyncio
async def test_aggregate_cross_template_returns_standard_when_not_enabled():
    from src.father.selfimprove.cross_template_analysis import aggregate_results_cross_template
    with patch("src.father.selfimprove.cross_template_analysis.get_sessionmaker") as mock_sm, \
         patch("src.father.selfimprove.cross_template_analysis.aggregate_results", new=AsyncMock(return_value="standard")) as mock_agg:
        mock_session = MagicMock()
        mock_session.get = AsyncMock(return_value=MockExperiment(id=1, cross_template_enabled=False, template="tpl_a", target_templates=["tpl_b"]))
        mock_sessionmaker = MagicMock()
        mock_sessionmaker.return_value.__aenter__.return_value = mock_session
        mock_sm.return_value = mock_sessionmaker

        result = await aggregate_results_cross_template(1, 7, None)
        assert result["source_template"] == "standard"
        assert result["cross_template"] == {}
        mock_agg.assert_awaited_once()
