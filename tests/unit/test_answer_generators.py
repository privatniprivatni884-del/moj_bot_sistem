# tests/unit/test_answer_generators.py
from unittest.mock import AsyncMock, patch

import pytest

from src.father.selfimprove.answer_generators import (
    ContextAnswerGenerator,
    EmptyPlaceholderGenerator,
    LLMAnswerGenerator,
    get_generator,
)


def test_context_answer_generator_price():
    gen = ContextAnswerGenerator()
    context = "Usluge: šišanje 500 RSD 30min, bojenje 1000 RSD 60min"
    result = gen.generate("koliko kosta šišanje?", "price", context)
    assert result is not None
    assert "500" in result
    assert "RSD" in result
    assert "30" in result


def test_context_answer_generator_location():
    gen = ContextAnswerGenerator()
    context = "Lokacija: Bulevar Kralja Aleksandra 12"
    result = gen.generate("gde se nalazite?", "location", context)
    assert result is not None
    assert "Bulevar" in result


def test_context_answer_generator_schedule():
    gen = ContextAnswerGenerator()
    context = "Radno vreme: pon-pet 09:00-18:00, sub 09:00-14:00"
    result = gen.generate("kada radite?", "schedule", context)
    assert result is not None
    assert "09:00" in result or "18:00" in result


def test_context_answer_generator_missing_data():
    gen = ContextAnswerGenerator()
    context = "Usluge: šišanje 500 RSD"
    result = gen.generate("koliko kosta bojenje?", "price", context)
    assert result is None  # no data for bojenje


@pytest.mark.asyncio
async def test_llm_answer_generator():
    with patch("src.father.selfimprove.answer_generators.chat_completion", new=AsyncMock(return_value="Bojenje kosta 1000 RSD")):
        gen = LLMAnswerGenerator()
        result = await gen.agenerate("koliko kosta bojenje?", "price", "Usluge: šišanje")
    assert result == "Bojenje kosta 1000 RSD"


@pytest.mark.asyncio
async def test_llm_answer_generator_error():
    with patch("src.father.selfimprove.answer_generators.chat_completion", new=AsyncMock(side_effect=Exception("API error"))):
        gen = LLMAnswerGenerator()
        result = await gen.agenerate("pitanje", "price", "kontekst")
    assert result is None


def test_empty_placeholder_generator():
    gen = EmptyPlaceholderGenerator()
    result = gen.generate("bilo šta", "price", "kontekst")
    assert result is None


def test_get_generator_context():
    gen = get_generator("context")
    assert isinstance(gen, ContextAnswerGenerator)


def test_get_generator_llm():
    gen = get_generator("llm")
    assert isinstance(gen, LLMAnswerGenerator)


def test_get_generator_empty():
    gen = get_generator("empty")
    assert isinstance(gen, EmptyPlaceholderGenerator)


def test_get_generator_chain():
    # Strategy "context,llm,empty" returns chain
    gen = get_generator("context,llm,empty")
    assert isinstance(gen, ContextAnswerGenerator)
    # The chain is handled by proactive_kb.py, not here

from src.father.selfimprove.answer_generators import AnswerResult, EmptyPlaceholderGenerator


def test_empty_generator_returns_answerresult_zero_confidence():
    gen = EmptyPlaceholderGenerator()
    result = gen.generate("pitanje", "other", "")
    assert isinstance(result, AnswerResult)
    assert result.answer is None
    assert result.confidence == 0.0
    assert result.source == "empty"
    assert result.metadata == {}


def test_answerresult_is_dataclass():
    r = AnswerResult(answer="x", confidence=0.8, source="context", metadata={})
    assert r.answer == "x"
    assert r.confidence == 0.8
    assert r.source == "context"

from src.father.selfimprove.answer_generators import (
    AnswerResult,
    ContextAnswerGenerator,
)


def test_context_price_exact_confidence_095():
    gen = ContextAnswerGenerator()
    ctx = "Usluge: šišanje 500 RSD 30min\nLokacija: Bulevar 12"
    result = gen.generate("koliko kosta sisanje?", "price", ctx)
    assert isinstance(result, AnswerResult)
    assert result.confidence == 0.95
    assert "500" in result.answer


def test_context_price_partial_confidence_070():
    gen = ContextAnswerGenerator()
    ctx = "Usluge: šišanje 500 RSD"
    result = gen.generate("koliko kosta sisanje?", "price", ctx)
    assert result.confidence == 0.7
    assert result.answer is not None
    assert result.metadata.get("partial_fields") == ["duration"]


def test_context_no_match_confidence_zero():
    gen = ContextAnswerGenerator()
    result = gen.generate("koliko kosta bojenje?", "price", "Usluge: šišanje 500 RSD 30min")
    assert result.answer is None
    assert result.confidence == 0.0
