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
