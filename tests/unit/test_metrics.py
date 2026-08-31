from unittest.mock import AsyncMock, MagicMock, patch

from src.father.selfimprove.metrics import format_outcome_summary


def test_format_outcome_summary():
    data = {
        "total_decisions": 10,
        "measured": 8,
        "improved": 5,
        "no_change": 2,
        "worsened": 1,
        "insufficient_data": 2,
    }
    result = format_outcome_summary(data)
    assert "10" in result
    assert "5" in result
    assert "improved" in result.lower() or "poboljšano" in result.lower()


def test_format_outcome_summary_empty():
    result = format_outcome_summary({})
    assert result  # should return some default text


async def test_get_outcomes_trending():
    from src.father.selfimprove.metrics import get_outcomes_trending

    rows = [
        ("2026-08-25", 7, "improved", 2),
        ("2026-08-25", 7, "no_change", 1),
        ("2026-08-26", 7, "worsened", 1),
    ]
    sm = MagicMock()
    session = AsyncMock()
    result = MagicMock()
    result.all.return_value = rows
    session.execute = AsyncMock(return_value=result)
    sm.return_value.__aenter__.return_value = session
    fake_cfg = MagicMock()
    with patch("src.father.selfimprove.metrics.get_sessionmaker", new=lambda cfg: sm):
        result = await get_outcomes_trending("bot-a", days=7, windows=[7], db_cfg=fake_cfg)
    series = result["windows"][7]
    assert series[0]["date"] == "2026-08-25"
    assert series[0]["improved"] == 2
    assert series[0]["no_change"] == 1
    assert series[0]["total"] == 3
    assert series[1]["date"] == "2026-08-26"
    assert series[1]["worsened"] == 1


class _Row:
    def __init__(self, m, summary, details):
        self.m = m
        self.summary = summary
        self.details = details

    def __iter__(self):
        return iter((self.m, self.summary, self.details))


async def test_get_outcome_measurements_filter():
    from src.father.selfimprove.metrics import get_outcome_measurements

    m = MagicMock()
    m.decision_id = 7
    m.metric_type = "questions"
    m.metric_value = 0.4
    m.measurement_window_days = 7
    m.outcome_status = "improved"
    m.p_value = 0.01
    m.measured_at = None
    rows = [_Row(m, "reduced no-shows", '{"gap_type": "knowledge_gap"}')]
    sm = MagicMock()
    session = AsyncMock()
    result = MagicMock()
    result.all.return_value = rows
    session.execute = AsyncMock(return_value=result)
    sm.return_value.__aenter__.return_value = session
    with patch("src.father.selfimprove.metrics.get_sessionmaker", new=lambda cfg: sm):
        result = await get_outcome_measurements("bot-a", window_days=7, status="improved", db_cfg=MagicMock())
    assert result[0]["decision_id"] == 7
    assert result[0]["gap_type"] == "knowledge_gap"
    assert result[0]["window_days"] == 7
    assert result[0]["outcome_status"] == "improved"


async def test_get_cost_overview():
    from src.father.selfimprove.metrics import get_cost_overview

    result_overall = MagicMock()
    result_overall.one.return_value = (10.5, 100, 50, 12)
    result_model = MagicMock()
    result_model.all.return_value = [("gpt-4o", 8.0, 9)]
    result_day = MagicMock()
    result_day.all.return_value = [("2026-08-25", 6.0, 6), ("2026-08-26", 4.5, 6)]
    sm = MagicMock()
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[result_overall, result_model, result_day])
    sm.return_value.__aenter__.return_value = session
    with patch("src.father.selfimprove.metrics.get_sessionmaker", new=lambda cfg: sm):
        result = await get_cost_overview(days=30, db_cfg=MagicMock())
    assert result["total_cost"] == 10.5
    assert result["by_model"]["gpt-4o"]["cost"] == 8.0
    assert result["total_calls"] == 12
    assert result["by_day"][0]["date"] == "2026-08-25"


async def test_get_experiment_context():
    from src.father.selfimprove.metrics import get_experiment_context

    exp = MagicMock()
    exp.id = 1
    exp.name = "rephrase-02"
    exp.status = "running"
    exp.variant_type = "template"
    exp.winner_variant_id = None

    result = MagicMock()
    result.variants = [
        MagicMock(variant_id=10, variant_name="control", is_control=True, sample_size=80,
                  question_reduction_rate=0.3, p_value=0.01, outcome_status="improved",
                  cost_per_interaction=0.2, tokens_per_interaction=300, success_rate=0.9)
    ]
    with (
        patch("src.father.selfimprove.metrics.list_experiments", new=AsyncMock(return_value=[exp])),
        patch("src.father.selfimprove.metrics.aggregate_results", new=AsyncMock(return_value=result)),
    ):
        ctx = await get_experiment_context(window_days=7, db_cfg=MagicMock())
    assert ctx[0]["experiment_id"] == 1
    assert ctx[0]["name"] == "rephrase-02"
    assert ctx[0]["variants"][0]["variant_name"] == "control"
    assert ctx[0]["variants"][0]["is_control"] is True
