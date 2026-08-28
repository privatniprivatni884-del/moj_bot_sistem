from __future__ import annotations

from unittest.mock import AsyncMock, patch

from src.father.selfimprove.detect import detect_gap


async def test_heuristic_service_price():
    """'koliko kosta X' -> service proposal."""
    result = await detect_gap("test-123", "koliko kosta bojenje?", "Usluge: sisanje")
    assert result is not None
    assert result.gap_type == "service"
    assert result.suggestion["name"] == "bojenje"


async def test_heuristic_location():
    result = await detect_gap("test-123", "gde se nalazite?", "")
    assert result is not None
    assert result.gap_type == "location"


async def test_heuristic_location_has_name_placeholder():
    result = await detect_gap("test-123", "gde se nalazite?", "")
    assert result is not None
    assert result.suggestion.get("name") == "Lokacija"


async def test_heuristic_schedule():
    result = await detect_gap("test-123", "koje je vase radno vreme?", "")
    assert result is not None
    assert result.gap_type == "schedule_override"


async def test_heuristic_schedule_has_day_none():
    result = await detect_gap("test-123", "koje je vase radno vreme?", "")
    assert result is not None
    assert result.suggestion.get("day") is None


async def test_known_topic_not_gap():
    """Pitanje o necemu sto postoji u kontekstu -> nije praznina."""
    result = await detect_gap("test-123", "koliko kosta sisanje?", "Usluge: sisanje 500 RSD")
    assert result is None


async def test_llm_fallback_on_ambiguous():
    """Nejasno pitanje -> LLM se poziva i vraca GapProposal ili None."""
    llm_json = '{"gap_type": "kb_answer", "summary": "cena depilacije", "suggestion": {"question": "cena depilacije", "answer": "depilacija kosta 800 RSD"}}'
    with patch("src.father.selfimprove.detect.chat_completion", new=AsyncMock(return_value=llm_json)):
        result = await detect_gap("test-123", "koliko kosta depilacija nogu?", "Usluge: sisanje")
    assert result is not None
    assert result.gap_type == "kb_answer"


async def test_llm_returns_none():
    with patch("src.father.selfimprove.detect.chat_completion", new=AsyncMock(return_value="null")):
        result = await detect_gap("test-123", "neko cudno pitanje", "")
    assert result is None


async def test_llm_exception_returns_none():
    with patch("src.father.selfimprove.detect.chat_completion", new=AsyncMock(side_effect=Exception("boom"))):
        result = await detect_gap("test-123", "neko cudno pitanje", "")
    assert result is None


async def test_heuristic_service_extracts_price_and_duration():
    result = await detect_gap("test-123", "koliko kosta sisanje 1500 30min?", "")
    assert result is not None
    assert result.gap_type == "service"
    assert result.suggestion["name"] == "sisanje"
    assert result.suggestion["price"] == 1500
    assert result.suggestion["duration_minutes"] == 30


async def test_heuristic_service_no_price_stays_incomplete():
    result = await detect_gap("test-123", "koliko kosta sisanje?", "")
    assert result is not None
    assert result.gap_type == "service"
    assert result.suggestion.get("price") is None
    assert result.suggestion.get("duration_minutes") is None


async def test_heuristic_location_extracts_address():
    result = await detect_gap("test-123", "gde se nalazite na adresi Bulevar Kralja Aleksandra 12?", "")
    assert result is not None
    assert result.gap_type == "location"
    assert result.suggestion.get("address") == "Bulevar Kralja Aleksandra 12"


async def test_heuristic_location_no_address_stays_basic():
    result = await detect_gap("test-123", "gde se nalazite?", "")
    assert result is not None
    assert result.gap_type == "location"
    assert result.suggestion.get("address") is None


async def test_llm_kb_answer_extracts_question_and_answer():
    llm_json = '{"gap_type": "kb_answer", "summary": "cena depilacije", "suggestion": {"question": "cena depilacije", "answer": "depilacija kosta 800 RSD"}}'
    with patch("src.father.selfimprove.detect.chat_completion", new=AsyncMock(return_value=llm_json)):
        result = await detect_gap("test-123", "koliko kosta depilacija nogu?", "Usluge: sisanje")
    assert result is not None
    assert result.gap_type == "kb_answer"
    assert result.suggestion["question"] == "cena depilacije"
    assert result.suggestion["answer"] == "depilacija kosta 800 RSD"
