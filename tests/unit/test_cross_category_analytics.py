from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.godfather.feature_requests import get_cross_category_analytics


def _num_rows():
    return [
        ("frizer", "masaza", 2, "masaža bi bila super"),
        ("frizer", "cancel_deadline", 1, "duži rok otkazivanja"),
        ("", "online_payment_intent", 1, "plaćanje"),
    ]


def _den_rows():
    return [
        ("frizer", 4),
        ("", 1),
    ]


@pytest.fixture
def analytics_db():
    num_res = MagicMock()
    num_res.all.return_value = _num_rows()
    den_res = MagicMock()
    den_res.all.return_value = _den_rows()
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[num_res, den_res])
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    with patch(
        "src.godfather.feature_requests.get_sessionmaker",
        return_value=MagicMock(return_value=cm),
    ):
        yield


@pytest.mark.asyncio
async def test_categories_grouped_and_sorted(analytics_db):
    out = await get_cross_category_analytics(MagicMock())
    assert len(out["categories"]) == 1
    cat = out["categories"][0]
    assert cat["template"] == "frizer"
    assert cat["total_bots"] == 4
    assert [r["request_type"] for r in cat["requests"]] == ["masaza", "cancel_deadline"]


@pytest.mark.asyncio
async def test_pct_and_counts(analytics_db):
    out = await get_cross_category_analytics(MagicMock())
    req = out["categories"][0]["requests"][0]
    assert req["bots"] == 2
    assert req["total"] == 4
    assert req["pct"] == 50


@pytest.mark.asyncio
async def test_suggestion_at_exact_50_percent(analytics_db):
    out = await get_cross_category_analytics(MagicMock())
    assert out["suggestions"] == [
        {"template": "frizer", "request_type": "masaza", "bots": 2, "total": 4}
    ]


@pytest.mark.asyncio
async def test_below_threshold_no_suggestion(analytics_db):
    out = await get_cross_category_analytics(MagicMock())
    types = [s["request_type"] for s in out["suggestions"]]
    assert "cancel_deadline" not in types


@pytest.mark.asyncio
async def test_empty_template_excluded(analytics_db):
    out = await get_cross_category_analytics(MagicMock())
    templates = [c["template"] for c in out["categories"]]
    assert "" not in templates
