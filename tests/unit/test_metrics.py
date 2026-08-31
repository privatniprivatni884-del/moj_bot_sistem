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
