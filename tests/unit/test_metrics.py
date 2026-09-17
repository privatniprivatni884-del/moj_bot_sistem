from datetime import datetime, timedelta, timezone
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
    with patch("src.father.selfimprove.metrics_outcomes.get_sessionmaker", new=lambda cfg: sm):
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
    with patch("src.father.selfimprove.metrics_outcomes.get_sessionmaker", new=lambda cfg: sm):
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
    result_bot_total = MagicMock()
    result_bot_total.scalar_one.return_value = 5.0
    sm = MagicMock()
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[result_overall, result_model, result_day, result_bot_total])
    sm.return_value.__aenter__.return_value = session
    with patch("src.father.selfimprove.metrics_costs.get_sessionmaker", new=lambda cfg: sm):
        result = await get_cost_overview(days=30, db_cfg=MagicMock())
    assert result["total_cost"] == 10.5
    assert result["by_model"]["gpt-4o"]["cost"] == 8.0
    assert result["total_calls"] == 12
    assert result["by_day"][0]["date"] == "2026-08-25"
    assert result["system_cost"] is True
    assert "bot_scoped_cost" in result


async def test_get_cost_summary():
    from src.father.selfimprove.metrics import get_cost_summary

    # Create mock cost rows for the bot
    class MockCostRow:
        def __init__(self, cost, input_tokens, output_tokens, created_at):
            self.cost = cost
            self.input_tokens = input_tokens
            self.output_tokens = output_tokens
            self.created_at = created_at

    now = datetime.now(timezone.utc)
    cost_rows = [
        MockCostRow(1.0, 10, 5, now - timedelta(days=2)),
        MockCostRow(2.0, 20, 10, now - timedelta(days=5)),
    ]
    meas_rows = [(7, "improved"), (30, "improved")]

    result_cost = MagicMock()
    result_cost.scalars.return_value.all.return_value = cost_rows
    result_meas = MagicMock()
    result_meas.all.return_value = meas_rows

    sm = MagicMock()
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=[result_cost, result_meas])
    sm.return_value.__aenter__.return_value = session

    with patch("src.father.selfimprove.metrics_costs.get_sessionmaker", new=lambda cfg: sm):
        rows = await get_cost_summary("BOT-123", days=30, windows=[7, 30], db_cfg=MagicMock())

    assert isinstance(rows, list)
    assert len(rows) == 2  # 2 windows * 1 status each (both "improved")
    for row in rows:
        assert set(row.keys()) == {"window_days", "outcome_status", "avg_cost", "total_cost", "tokens", "call_count"}

    # Check window 7 (both cost rows fall within 7 days)
    w7_rows = [r for r in rows if r["window_days"] == 7]
    assert len(w7_rows) == 1
    assert w7_rows[0]["outcome_status"] == "improved"
    assert w7_rows[0]["total_cost"] == 3.0  # 1.0 + 2.0
    assert w7_rows[0]["call_count"] == 2
    assert w7_rows[0]["tokens"] == 45  # (10+5) + (20+10)
    assert w7_rows[0]["avg_cost"] == 1.5  # 3.0 / 2

    # Check window 30 (both cost rows fall within 30 days)
    w30_rows = [r for r in rows if r["window_days"] == 30]
    assert len(w30_rows) == 1
    assert w30_rows[0]["outcome_status"] == "improved"
    assert w30_rows[0]["total_cost"] == 3.0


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
        patch("src.father.selfimprove.metrics_experiment.list_experiments", new=AsyncMock(return_value=[exp])),
        patch("src.father.selfimprove.metrics_experiment.aggregate_results", new=AsyncMock(return_value=result)),
    ):
        ctx = await get_experiment_context(window_days=7, db_cfg=MagicMock())
    assert ctx[0]["experiment_id"] == 1
    assert ctx[0]["name"] == "rephrase-02"
    assert ctx[0]["variants"][0]["variant_name"] == "control"
    assert ctx[0]["variants"][0]["is_control"] is True
