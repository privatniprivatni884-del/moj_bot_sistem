from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.godfather.analyst import run_analysis


def _mock_llm(raw: str):
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(return_value=raw)
    mock_llm.last_usage = None
    return mock_llm


@pytest.mark.asyncio
async def test_content_gap_valid_service_recommended():
    escalation = {
        "decision_type": "content_gap",
        "summary": "dodaj uslugu bojenje",
        "details": json.dumps(
            {"gap_type": "service", "name": "bojenje", "price": 500, "duration_minutes": 60}
        ),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=_mock_llm("{}")):
        result = await run_analysis(escalation)

    gap_validation = result["enriched_analysis"]["gap_validation"]
    assert gap_validation["verdict"] == "recommended"
    assert gap_validation["reasons"] == ["podatak ne postoji, format validan"]


@pytest.mark.asyncio
async def test_content_gap_invalid_price_is_risk():
    escalation = {
        "decision_type": "content_gap",
        "summary": "dodaj uslugu bojenje",
        "details": json.dumps(
            {"gap_type": "service", "name": "bojenje", "price": 0, "duration_minutes": 60}
        ),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=_mock_llm("{}")):
        result = await run_analysis(escalation)

    gap_validation = result["enriched_analysis"]["gap_validation"]
    assert gap_validation["verdict"] == "risk"
    assert "cena mora biti pozitivna" in gap_validation["reasons"]


@pytest.mark.asyncio
async def test_content_gap_invalid_duration_is_risk():
    escalation = {
        "decision_type": "content_gap",
        "summary": "dodaj uslugu bojenje",
        "details": json.dumps(
            {"gap_type": "service", "name": "bojenje", "price": 500, "duration_minutes": 0}
        ),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=_mock_llm("{}")):
        result = await run_analysis(escalation)

    gap_validation = result["enriched_analysis"]["gap_validation"]
    assert gap_validation["verdict"] == "risk"
    assert "trajanje mora biti pozitivno" in gap_validation["reasons"]


@pytest.mark.asyncio
async def test_content_gap_missing_name_is_risk():
    escalation = {
        "decision_type": "content_gap",
        "summary": "dodaj uslugu bojenje",
        "details": json.dumps({"gap_type": "service", "price": 500, "duration_minutes": 60}),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=_mock_llm("{}")):
        result = await run_analysis(escalation)

    gap_validation = result["enriched_analysis"]["gap_validation"]
    assert gap_validation["verdict"] == "risk"
    assert "nedostaje naziv" in gap_validation["reasons"]


@pytest.mark.asyncio
async def test_non_content_gap_has_no_gap_validation():
    escalation = {
        "decision_type": "template_change",
        "summary": "Dodaj group_booking",
    }
    with patch(
        "src.crews.godfather.analyst.godfather_get_llm",
        return_value=_mock_llm('{"additional_insight": "azuriraj botove"}'),
    ):
        result = await run_analysis(escalation)

    assert "gap_validation" not in result["enriched_analysis"]
    assert result["original_type"] == "template_change"


@pytest.mark.asyncio
async def test_content_gap_llm_error_still_returns_enriched_analysis():
    escalation = {
        "decision_type": "content_gap",
        "summary": "dodaj uslugu bojenje",
        "details": json.dumps({"gap_type": "service", "name": "bojenje"}),
    }
    mock_llm = MagicMock()
    mock_llm.generate = AsyncMock(side_effect=Exception("LLM down"))
    mock_llm.last_usage = None

    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=mock_llm):
        result = await run_analysis(escalation)

    assert "enriched_analysis" in result
    assert result["enriched_analysis"].get("additional_insight") == "Greska u analizi"
    assert result["enriched_analysis"]["gap_validation"]["verdict"] == "risk"


@pytest.mark.asyncio
async def test_content_gap_string_price_no_typeerror():
    escalation = {
        "decision_type": "content_gap",
        "summary": "dodaj uslugu bojenje",
        "details": json.dumps(
            {"gap_type": "service", "name": "bojenje", "price": "1800", "duration_minutes": "60"}
        ),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=_mock_llm("{}")):
        result = await run_analysis(escalation)

    gap_validation = result["enriched_analysis"]["gap_validation"]
    assert gap_validation["verdict"] == "recommended"


@pytest.mark.asyncio
async def test_content_gap_string_price_non_numeric_does_not_crash():
    escalation = {
        "decision_type": "content_gap",
        "summary": "dodaj uslugu bojenje",
        "details": json.dumps(
            {"gap_type": "service", "name": "bojenje", "price": "abc", "duration_minutes": "60"}
        ),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=_mock_llm("{}")):
        result = await run_analysis(escalation)

    gap_validation = result["enriched_analysis"]["gap_validation"]
    assert gap_validation["verdict"] == "risk"


@pytest.mark.asyncio
async def test_content_gap_missing_price_is_risk():
    escalation = {
        "decision_type": "content_gap",
        "summary": "dodaj uslugu bojenje",
        "details": json.dumps(
            {"gap_type": "service", "name": "bojenje", "duration_minutes": 60}
        ),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=_mock_llm("{}")):
        result = await run_analysis(escalation)

    gap_validation = result["enriched_analysis"]["gap_validation"]
    assert gap_validation["verdict"] == "risk"
    assert "nedostaje cena" in gap_validation["reasons"]


@pytest.mark.asyncio
async def test_content_gap_missing_duration_is_risk():
    escalation = {
        "decision_type": "content_gap",
        "summary": "dodaj uslugu bojenje",
        "details": json.dumps({"gap_type": "service", "name": "bojenje", "price": 500}),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=_mock_llm("{}")):
        result = await run_analysis(escalation)

    gap_validation = result["enriched_analysis"]["gap_validation"]
    assert gap_validation["verdict"] == "risk"
    assert "nedostaje trajanje" in gap_validation["reasons"]


@pytest.mark.asyncio
async def test_content_gap_location_missing_address_is_risk():
    escalation = {
        "decision_type": "content_gap",
        "summary": "klijent pita gde se nalazite",
        "details": json.dumps({"gap_type": "location", "name": "Lokacija"}),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=_mock_llm("{}")):
        result = await run_analysis(escalation)

    gap_validation = result["enriched_analysis"]["gap_validation"]
    assert gap_validation["verdict"] == "risk"
    assert "nedostaje adresa" in gap_validation["reasons"]


@pytest.mark.asyncio
async def test_content_gap_schedule_missing_day_is_risk():
    escalation = {
        "decision_type": "content_gap",
        "summary": "klijent pita za radno vreme",
        "details": json.dumps({"gap_type": "schedule_override"}),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=_mock_llm("{}")):
        result = await run_analysis(escalation)

    gap_validation = result["enriched_analysis"]["gap_validation"]
    assert gap_validation["verdict"] == "risk"
    assert "nedostaje termin" in gap_validation["reasons"]


@pytest.mark.asyncio
async def test_content_gap_location_with_address_recommended():
    escalation = {
        "decision_type": "content_gap",
        "summary": "klijent pita gde se nalazite",
        "details": json.dumps(
            {"gap_type": "location", "name": "Lokacija", "address": "Ulica 1"}
        ),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm", return_value=_mock_llm("{}")):
        result = await run_analysis(escalation)

    gap_validation = result["enriched_analysis"]["gap_validation"]
    assert gap_validation["verdict"] == "recommended"
