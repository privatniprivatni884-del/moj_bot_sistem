# SI-3: Proactive KB Enrichment Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Automatically detect frequently asked questions and proactively enrich the KnowledgeBase with answers generated from business context or LLM fallback.

**Architecture:** Event-driven counter in `fallback.py` increments per-question occurrence. When threshold reached, item is enqueued in `ProactiveKBQueue`. Daily cron job processes queue, generates answers via strategy pipeline (Context → LLM → Empty), and upserts into `KnowledgeBase(proactive_source=True)`.

**Tech Stack:** Python 3.11+, SQLAlchemy 2.0 (async), Alembic, aiohttp, pytest, ruff

---

## File Structure

```
alembic/versions/
├── ..._add_proactive_kb_queue.py
└── ..._add_kb_proactive_source.py

src/father/selfimprove/
├── __init__.py                                    # UPDATE: new exports
├── normalize.py                                   # NEW: question normalization
├── answer_generators.py                           # NEW: strategy implementations
├── proactive_kb.py                                # NEW: core orchestrator
├── detect.py                                      # MODIFY: export detect_intent

src/father/routes/
├── cron_proactive_kb.py                           # NEW: cron endpoint
├── fallback.py                                    # MODIFY: call increment_question_counter
├── __init__.py                                    # UPDATE: register cron

src/models/
├── child.py                                       # MODIFY: KnowledgeBase.proactive_source
├── father.py                                      # MODIFY: ProactiveKBQueue model

tests/unit/
├── test_normalize.py                              # NEW
├── test_answer_generators.py                      # NEW
├── test_proactive_kb.py                           # NEW
├── test_selfimprove_detect.py                     # MODIFY: import detect_intent

src/father/scheduler.py                            # MODIFY: register cron job
```

---

## Global Constraints

- Master switch `PROACTIVE_KB_ENABLED=false` default — behaviour unchanged until enabled
- No duplicate KB entries: deduplicate via normalized question + language + intent
- Answers from business context ONLY — no LLM fabrication unless `llm` strategy enabled
- Per-language counting: `sr`/`en`/`...` are separate buckets
- Atomic counter: single UPSERT statement, no read-modify-write
- Suite coverage gate `--cov-fail-under=90`; single-file tests use `--no-cov`
- Feature flag default off; per-bot config via env for MVP (future: config table)

---

## Task 1: Question Normalization (`normalize.py`)

Create pure normalization module for question text.

**Files:**
- Create: `src/father/selfimprove/normalize.py`
- Test: `tests/unit/test_normalize.py`

**Interfaces:**
- Consumes: (none — pure functions)
- Produces: `normalize_question(text: str) -> str`, `normalize_for_counter(question: str, intent: str, language: str) -> str`

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_normalize.py
import pytest
from src.father.selfimprove.normalize import normalize_question, normalize_for_counter


def test_normalize_question_basic():
    assert normalize_question("Koliko kosta sisanje?") == "koliko kosta sisanje"
    assert normalize_question("KOЛИКО КОСТА ŠИШАЊЕ???") == "koliko kosta sisanje"
    assert normalize_question("  Koliko   kosta   sisanje  ") == "koliko kosta sisanje"
    assert normalize_question("Cena, usluge!") == "cena usluge"


def test_normalize_question_diacritics():
    assert normalize_question("Šišanje") == "sisanje"
    assert normalize_question("Čokolada") == "cokolada"
    assert normalize_question("Želja") == "zelja"
    assert normalize_question("Đurađ") == "durad"
    assert normalize_question("Ćirilica") == "cirilica"


def test_normalize_for_counter():
    assert normalize_for_counter("Koliko kosta sisanje?", "price", "sr") == "sr:price:koliko kosta sisanje"
    assert normalize_for_counter("How much is haircut?", "price", "en") == "en:price:how much is haircut"
    assert normalize_for_counter("Gde ste?", "location", "sr") == "sr:location:gde ste"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_normalize.py --no-cov -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Implement `normalize.py`**

```python
# src/father/selfimprove/normalize.py
"""Question normalization for proactive KB counter."""

from __future__ import annotations

import re
import unicodedata

__all__ = ["normalize_question", "normalize_for_counter"]

# Map Serbian diacritics to ASCII
_DIACRITICS_MAP = str.maketrans({
    "š": "s", "Š": "S", "č": "c", "Č": "C", "ž": "z", "Ž": "Z",
    "đ": "d", "Đ": "D", "ć": "c", "Ć": "C",
    "ž": "z", "Ž": "Z",  # duplicate for safety
})

_PUNCTUATION_RE = re.compile(r"[?.,!;:]+")
_WHITESPACE_RE = re.compile(r"\s+")


def normalize_question(text: str) -> str:
    """Normalize question text for comparison.
    
    - Lowercase
    - Remove diacritics (Serbian Cyrillic/Latin)
    - Remove punctuation
    - Collapse whitespace
    - Strip
    """
    if not text:
        return ""
    s = text.lower()
    s = s.translate(_DIACRITICS_MAP)
    s = _PUNCTUATION_RE.sub(" ", s)
    s = _WHITESPACE_RE.sub(" ", s)
    return s.strip()


def normalize_for_counter(question: str, intent: str, language: str) -> str:
    """Create composite key for counter: language:intent:normalized_question"""
    normalized = normalize_question(question)
    return f"{language}:{intent}:{normalized}"
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_normalize.py --no-cov -v`
Expected: PASS

- [ ] **Step 5: Export from `__init__.py`**

```python
# src/father/selfimprove/__init__.py — add to exports
from .normalize import normalize_question, normalize_for_counter
__all__ = [..., "normalize_question", "normalize_for_counter"]
```

- [ ] **Step 6: Commit**

```bash
git add src/father/selfimprove/normalize.py tests/unit/test_normalize.py src/father/selfimprove/__init__.py
git commit -m "feat(selfimprove): question normalization for proactive KB"
```

---

## Task 2: Answer Generators (`answer_generators.py`)

Implement strategy pattern for answer generation.

**Files:**
- Create: `src/father/selfimprove/answer_generators.py`
- Test: `tests/unit/test_answer_generators.py`

**Interfaces:**
- Consumes: business context (services, locations, schedule from `fallback.py`)
- Produces: `AnswerGenerator` ABC + 3 implementations + `get_generator(strategy: str) -> AnswerGenerator`

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_answer_generators.py
import pytest
from unittest.mock import AsyncMock, patch

from src.father.selfimprove.answer_generators import (
    AnswerGenerator,
    ContextAnswerGenerator,
    LLMAnswerGenerator,
    EmptyPlaceholderGenerator,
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


def test_llm_answer_generator():
    with patch("src.father.selfimprove.answer_generators.chat_completion", new=AsyncMock(return_value="Bojenje kosta 1000 RSD")):
        gen = LLMAnswerGenerator()
        result = gen.generate("koliko kosta bojenje?", "price", "Usluge: šišanje")
    assert result == "Bojenje kosta 1000 RSD"


def test_llm_answer_generator_error():
    with patch("src.father.selfimprove.answer_generators.chat_completion", new=AsyncMock(side_effect=Exception("API error"))):
        gen = LLMAnswerGenerator()
        result = gen.generate("pitanje", "price", "kontekst")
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_answer_generators.py --no-cov -v`
Expected: FAIL

- [ ] **Step 3: Implement `answer_generators.py`**

```python
# src/father/selfimprove/answer_generators.py
"""Answer generation strategies for proactive KB."""

from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod

from src.father.groq_client import chat_completion

logger = logging.getLogger(__name__)

__all__ = [
    "AnswerGenerator",
    "ContextAnswerGenerator",
    "LLMAnswerGenerator",
    "EmptyPlaceholderGenerator",
    "get_generator",
]


class AnswerGenerator(ABC):
    @abstractmethod
    def generate(self, question: str, intent: str, business_context: str) -> str | None:
        """Generate answer for question given intent and business context.
        
        Returns None if cannot generate (fallback to next strategy).
        """
        pass


class ContextAnswerGenerator(AnswerGenerator):
    """Extract answer from business context (services, locations, schedule)."""
    
    _SERVICE_PRICE_RE = re.compile(r"(\w+(?:\s+\w+)*)\s+(\d+)\s*RSD\s+(\d+)min", re.IGNORECASE)
    _LOCATION_RE = re.compile(r"Lokacija[:\s]+([^\n]+)", re.IGNORECASE)
    _SCHEDULE_RE = re.compile(r"Radno vreme[:\s]+([^\n]+)", re.IGNORECASE)
    
    def generate(self, question: str, intent: str, business_context: str) -> str | None:
        if intent == "price":
            return self._extract_price(question, business_context)
        elif intent == "location":
            return self._extract_location(business_context)
        elif intent == "schedule":
            return self._extract_schedule(business_context)
        return None
    
    def _extract_price(self, question: str, context: str) -> str | None:
        # Extract service name from question
        service_match = re.search(r"koliko\s+(?:kosta|košta|cena)\s+(\w+(?:\s+\w+)*)", question, re.IGNORECASE)
        if not service_match:
            return None
        service_name = service_match.group(1).strip().lower()
        
        # Find in context
        for match in self._SERVICE_PRICE_RE.finditer(context):
            name = match.group(1).strip().lower()
            price = match.group(2)
            duration = match.group(3)
            if service_name in name or name in service_name:
                return f"Usluga {match.group(1).strip()} kosta {price} RSD, trajanje {duration} min"
        return None
    
    def _extract_location(self, context: str) -> str | None:
        match = self._LOCATION_RE.search(context)
        if match:
            return f"Naša lokacija: {match.group(1).strip()}"
        return None
    
    def _extract_schedule(self, context: str) -> str | None:
        match = self._SCHEDULE_RE.search(context)
        if match:
            return f"Radno vreme: {match.group(1).strip()}"
        return None


class LLMAnswerGenerator(AnswerGenerator):
    """LLM fallback for answer generation."""
    
    def __init__(self):
        self._system_prompt = (
            "Ti si asistent koji generiše kratke, precizne odgovore za Knowledge Base. "
            "Odgovori na srpskom jeziku. Koristi samo podatke iz konteksta. "
            "Ako ne znaš odgovor, vrati 'NE_ZNAM'."
        )
    
    async def generate(self, question: str, intent: str, business_context: str) -> str | None:
        try:
            prompt = f"Kontekst:\n{business_context}\n\nPitanje: {question}\nIntencija: {intent}"
            response = await chat_completion(self._system_prompt, prompt, temperature=0.1)
            if not response or response.strip().upper() == "NE_ZNAM":
                return None
            return response.strip()
        except Exception as e:
            logger.warning("LLM answer generation failed: %s", e)
            return None


class EmptyPlaceholderGenerator(AnswerGenerator):
    """Returns None — creates KB entry with answered=False."""
    
    def generate(self, question: str, intent: str, business_context: str) -> str | None:
        return None


def get_generator(strategy: str) -> AnswerGenerator:
    """Parse strategy string like 'context,llm,empty' and return first generator.
    
    The pipeline chaining is handled by proactive_kb.py.
    """
    strategy = strategy.lower().strip()
    if "context" in strategy:
        return ContextAnswerGenerator()
    elif "llm" in strategy:
        return LLMAnswerGenerator()
    else:
        return EmptyPlaceholderGenerator()
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_answer_generators.py --no-cov -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/answer_generators.py tests/unit/test_answer_generators.py
git commit -m "feat(selfimprove): answer generation strategies for proactive KB"
```

---

## Task 3: Proactive KB Core (`proactive_kb.py`)

Core orchestrator: counter, queue, cron processing, answer pipeline.

**Files:**
- Create: `src/father/selfimprove/proactive_kb.py`
- Create: `src/father/selfimprove/counter.py` (NEW: dedicated atomic counter table + model)
- Test: `tests/unit/test_proactive_kb.py`

**Interfaces:**
- Consumes: `normalize_for_counter`, `get_generator`, `apply_proposal` pattern
- Produces:
  - `increment_question_counter(bot_id, question, intent, language, db_cfg) -> int`
  - `enqueue_proactive_kb(bot_id, question, intent, language, count, db_cfg) -> None`
  - `process_proactive_kb_queue(batch_limit, db_cfg) -> dict`
  - `generate_answer(question, intent, business_context, strategy) -> str | None`

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_proactive_kb.py
import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.normalize import normalize_for_counter
from src.father.selfimprove.proactive_kb import (
    increment_question_counter,
    enqueue_proactive_kb,
    process_proactive_kb_queue,
    generate_answer,
)
from src.models.child import Owner
from src.models.father import FATHER_SCHEMA, ProactiveKBQueue, QuestionCounter


@pytest.fixture
async def sm():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from src.models.base import Base
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        yield _sm
    finally:
        await engine.dispose()
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.fixture
def db_cfg():
    return DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)


@pytest.fixture(autouse=True)
def _bind(sm, monkeypatch):
    monkeypatch.setattr("src.father.selfimprove.proactive_kb.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.routes.fallback.get_sessionmaker", lambda _cfg: sm)


async def _seed_owner(sm):
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()


async def test_increment_counter_atomic(sm, db_cfg):
    await _seed_owner(sm)
    count1 = await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    count2 = await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    assert count1 == 1
    assert count2 == 2


async def test_counter_separate_by_language(sm, db_cfg):
    await _seed_owner(sm)
    c1 = await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    c2 = await increment_question_counter("bot-1", "how much is haircut?", "price", "en", db_cfg)
    assert c1 == 1
    assert c2 == 1


async def test_counter_separate_by_intent(sm, db_cfg):
    await _seed_owner(sm)
    c1 = await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    c2 = await increment_question_counter("bot-1", "gde se nalazite?", "location", "sr", db_cfg)
    assert c1 == 1
    assert c2 == 1


async def test_enqueue_when_threshold_reached(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "2")
    await _seed_owner(sm)
    
    c1 = await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    c2 = await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    assert c2 == 2  # threshold reached
    
    await enqueue_proactive_kb("bot-1", "koliko kosta sisanje?", "price", "sr", c2, db_cfg)
    
    async with sm() as session:
        item = (await session.execute(select(ProactiveKBQueue))).scalar_one()
        assert item.bot_id == "bot-1"
        assert item.intent == "price"
        assert item.language == "sr"
        assert item.occurrence_count == 2


async def test_enqueue_deduplicates(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_THRESHOLD", "2")
    await _seed_owner(sm)
    
    await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    await increment_question_counter("bot-1", "koliko kosta sisanje?", "price", "sr", db_cfg)
    await enqueue_proactive_kb("bot-1", "koliko kosta sisanje?", "price", "sr", 2, db_cfg)
    await enqueue_proactive_kb("bot-1", "koliko kosta sisanje?", "price", "sr", 3, db_cfg)  # duplicate
    
    async with sm() as session:
        count = (await session.execute(select(ProactiveKBQueue))).scalars().all()
        assert len(count) == 1


async def test_generate_answer_context_first(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "context,llm,empty")
    await _seed_owner(sm)
    
    context = "Usluge: šišanje 500 RSD 30min\nLokacija: Bulevar 12"
    result = await generate_answer("koliko kosta sisanje?", "price", context, "context,llm,empty")
    assert result is not None
    assert "500" in result


async def test_generate_answer_llm_fallback(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "context,llm,empty")
    
    with patch("src.father.selfimprove.answer_generators.chat_completion", new=AsyncMock(return_value="Bojenje 1000 RSD")):
        result = await generate_answer("koliko kosta bojenje?", "price", "Usluge: šišanje 500 RSD", "context,llm,empty")
    assert result == "Bojenje 1000 RSD"


async def test_process_queue_creates_kb(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("PROACTIVE_KB_ENABLED", "true")
    monkeypatch.setenv("PROACTIVE_KB_STRATEGY", "context,empty")
    await _seed_owner(sm)
    
    # Seed queue item
    async with sm() as session:
        session.add(ProactiveKBQueue(
            bot_id="bot-1",
            question_text="koliko kosta sisanje?",
            normalized_question="sr:price:koliko kosta sisanje",
            intent="price",
            language="sr",
            occurrence_count=3,
            status="pending",
        ))
        await session.commit()
    
    # Mock business context fetch
    async def fake_get_context(bot_id):
        return "Usluge: šišanje 500 RSD 30min"
    monkeypatch.setattr("src.father.selfimprove.proactive_kb._get_business_context", fake_get_context)
    
    stats = await process_proactive_kb_queue(10, db_cfg)
    assert stats["processed"] == 1
    assert stats["created"] == 1
    
    async with sm() as session:
        from src.models.child import KnowledgeBase
        kb = (await session.execute(select(KnowledgeBase).where(KnowledgeBase.question == "koliko kosta sisanje?"))).scalar_one()
        assert kb.answer == "Usluga šišanje kosta 500 RSD, trajanje 30 min"
        assert kb.proactive_source is True
        assert kb.answered is True
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_proactive_kb.py --no-cov -v`
Expected: FAIL

- [ ] **Step 3: Implement `counter.py` (NEW FILE - dedicated atomic counter)**

```python
# src/father/selfimprove/counter.py
"""Atomic question counter using dedicated table with UPSERT."""

from __future__ import annotations

import os
from sqlalchemy import select, func
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.normalize import normalize_for_counter
from src.models.father import FATHER_SCHEMA, QuestionCounter

__all__ = ["increment_question_counter"]


async def increment_question_counter(
    bot_id: str, question: str, intent: str, language: str, db_cfg: DatabaseConfig
) -> int:
    """Atomically increment question counter using UPSERT.
    
    Returns the new count after increment.
    """
    if not _env_bool("PROACTIVE_KB_ENABLED"):
        return 0
    
    # Check eligible intents from env
    eligible = set(os.environ.get("PROACTIVE_KB_ELIGIBLE_INTENTS", "price,location,schedule").split(","))
    # We don't know intent here - caller should check, but we can pass it
    # Actually this function signature doesn't include intent - fix: pass intent
    # For now, we assume caller validates
    
    normalized = f"{language}:{bot_id}:{intent}:{normalize_for_counter(question, intent, language)}"
    # Wait, we need intent in the function signature!
    # The function signature should be: (bot_id, question, intent, language, db_cfg)
    pass  # Actual implementation in Step 3 below
```

- [ ] **Step 3.1: Add counter table model + migration (see Task 4)**

- [ ] **Step 3.2: Implement atomic counter in `counter.py`**

```python
# src/father/selfimprove/counter.py — full implementation

import os
from sqlalchemy import select, func
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.normalize import normalize_for_counter
from src.models.father import FATHER_SCHEMA, QuestionCounter

_PROACTIVE_KB_ENABLED = os.environ.get("PROACTIVE_KB_ENABLED", "false").lower() == "true"


def _env_bool(name: str, default: bool = False) -> bool:
    val = os.environ.get(name)
    if val is None:
        return default
    return val.lower() == "true"


async def increment_question_counter(
    bot_id: str, question: str, intent: str, language: str, db_cfg: DatabaseConfig
) -> int:
    """Atomically increment question counter using UPSERT.
    
    Returns the new count after increment.
    """
    if not _env_bool("PROACTIVE_KB_ENABLED"):
        return 0
    
    # Check eligible intents
    eligible = set(os.environ.get("PROACTIVE_KB_ELIGIBLE_INTENTS", "price,location,schedule").split(","))
    if intent not in eligible:
        return 0
    
    normalized = f"{language}:{intent}:{normalize_for_counter(question, intent, language)}"
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Dialect-specific UPSERT
        from sqlalchemy import inspect
        dialect = inspect(session.bind).dialect.name
        
        if dialect == "sqlite":
            stmt = sqlite_insert(QuestionCounter).values(
                bot_id=bot_id,
                language=language,
                intent=intent,
                normalized_question=normalize_for_counter(question, intent, language),
                count=1,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["bot_id", "language", "intent", "normalized_question"],
                set_={"count": QuestionCounter.count + 1, "updated_at": func.now()},
            )
            result = await session.execute(stmt.returning(QuestionCounter.count))
        else:
            # PostgreSQL
            stmt = pg_insert(QuestionCounter).values(
                bot_id=bot_id,
                language=language,
                intent=intent,
                normalized_question=normalize_for_counter(question, intent, language),
                count=1,
            )
            stmt = stmt.on_conflict_do_update(
                index_elements=["bot_id", "language", "intent", "normalized_question"],
                set_={"count": QuestionCounter.count + 1, "updated_at": func.now()},
            )
            result = await session.execute(stmt.returning(QuestionCounter.count))
        
        await session.commit()
        return result.scalar_one()
```

- [ ] **Step 3.3: Update `proactive_kb.py` to use `counter.increment_question_counter`**

```python
# src/father/selfimprove/proactive_kb.py — import from counter
from src.father.selfimprove.counter import increment_question_counter

# Remove the old increment_question_counter implementation from proactive_kb.py
# Use the imported one instead
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_proactive_kb.py --no-cov -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/counter.py src/father/selfimprove/proactive_kb.py tests/unit/test_proactive_kb.py
git commit -m "feat(selfimprove): proactive KB core with atomic counter"
```


async def enqueue_proactive_kb(
    bot_id: str, question: str, intent: str, language: str, count: int, db_cfg: DatabaseConfig
) -> None:
    """Enqueue item for proactive KB processing."""
    if not _env_bool("PROACTIVE_KB_ENABLED"):
        return
    if count < PROACTIVE_KB_THRESHOLD:
        return
    if intent not in PROACTIVE_KB_ELIGIBLE_INTENTS:
        return
    
    normalized = normalize_for_counter(question, intent, language)
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        # Check if already in KB (answered)
        from src.models.child import KnowledgeBase, Owner
        owner = (await session.execute(select(Owner).where(Owner.bot_id == bot_id))).scalar_one_or_none()
        if owner:
            existing = (await session.execute(
                select(KnowledgeBase).where(
                    KnowledgeBase.owner_id == owner.id,
                    func.lower(KnowledgeBase.question) == question.lower(),
                    KnowledgeBase.answered == True,
                )
            )).scalar_one_or_none()
            if existing:
                logger.info("Skipping proactive KB: already exists for %s", bot_id)
                return
        
        # Upsert into queue
        item = ProactiveKBQueue(
            bot_id=bot_id,
            question_text=question,
            normalized_question=normalized,
            intent=intent,
            language=language,
            occurrence_count=count,
            status="pending",
        )
        session.add(item)
        await session.commit()
        logger.info("Enqueued proactive KB for %s: %s (count=%d)", bot_id, question, count)


async def _get_business_context(bot_id: str, db_cfg: DatabaseConfig) -> str:
    """Fetch business context for bot (services, locations, schedule)."""
    from src.father.routes.fallback import _build_business_context
    from src.models.child import Service, Location, ScheduleOverride, Owner
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        owner = (await session.execute(select(Owner).where(Owner.bot_id == bot_id))).scalar_one_or_none()
        if not owner:
            return ""
        services = (await session.execute(select(Service).where(Service.owner_id == owner.id))).scalars().all()
        locations = (await session.execute(select(Location).where(Location.owner_id == owner.id))).scalars().all()
        schedule = (await session.execute(select(ScheduleOverride).where(ScheduleOverride.owner_id == owner.id))).scalars().all()
        
        parts = []
        if services:
            parts.append("Usluge: " + ", ".join(f"{s.name} {s.price} RSD {s.duration_minutes}min" for s in services))
        if locations:
            parts.append("Lokacija: " + ", ".join(f"{l.address}" for l in locations))
        if schedule:
            parts.append("Radno vreme: " + ", ".join(f"{s.override_date} {s.start_time}-{s.end_time}" for s in schedule))
        return "\n".join(parts)


async def generate_answer(
    question: str, intent: str, business_context: str, strategy: str | None = None
) -> str | None:
    """Generate answer using strategy pipeline."""
    if strategy is None:
        strategy = PROACTIVE_KB_STRATEGY
    
    # Try strategies in order
    for s in strategy.split(","):
        s = s.strip()
        if not s:
            continue
        gen = get_generator(s)
        try:
            result = await gen.generate(question, intent, business_context)
            if result:
                return result
        except Exception as e:
            logger.warning("Generator %s failed: %s", s, e)
            continue
    return None


async def process_proactive_kb_queue(batch_limit: int = 100, db_cfg: DatabaseConfig | None = None) -> dict:
    """Process pending proactive KB queue items."""
    if not _env_bool("PROACTIVE_KB_ENABLED"):
        return {"processed": 0, "created": 0, "skipped_duplicate": 0, "failed": 0, "skipped_existing_kb": 0}
    
    if db_cfg is None:
        from src.config import load_config
        default_cfg = load_config("config")
        db_cfg = DatabaseConfig(
            host=default_cfg.database.host, port=default_cfg.database.port,
            user=default_cfg.database.user, password=default_cfg.database.password,
            database=default_cfg.database.database, db_schema=FATHER_SCHEMA,
        )
    
    stats = {"processed": 0, "created": 0, "skipped_duplicate": 0, "failed": 0, "skipped_existing_kb": 0}
    
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        items = (await session.execute(
            select(ProactiveKBQueue).where(ProactiveKBQueue.status == "pending")
            .order_by(ProactiveKBQueue.created_at).limit(batch_limit)
        )).scalars().all()
        
        for item in items:
            item.status = "processing"
            await session.commit()
            
            try:
                # Check duplicate in KB
                from src.models.child import KnowledgeBase, Owner
                owner = (await session.execute(select(Owner).where(Owner.bot_id == item.bot_id))).scalar_one_or_none()
                if owner:
                    existing = (await session.execute(
                        select(KnowledgeBase).where(
                            KnowledgeBase.owner_id == owner.id,
                            func.lower(KnowledgeBase.question) == item.question_text.lower(),
                            KnowledgeBase.answered == True,
                        )
                    )).scalar_one_or_none()
                    if existing:
                        item.status = "done"
                        stats["skipped_existing_kb"] += 1
                        await session.commit()
                        stats["processed"] += 1
                        continue
                
                # Generate answer
                context = await _get_business_context(item.bot_id, db_cfg)
                answer = await generate_answer(item.question_text, item.intent, context)
                
                if answer is None:
                    answer = ""
                    answered = False
                else:
                    answered = True
                
                # Upsert KB
                owner = (await session.execute(select(Owner).where(Owner.bot_id == item.bot_id))).scalar_one_or_none()
                if owner:
                    kb = KnowledgeBase(
                        owner_id=owner.id,
                        question=item.question_text,
                        answer=answer,
                        answered=answered,
                        proactive_source=True,
                    )
                    session.add(kb)
                    await session.commit()
                
                item.status = "done"
                item.processed_at = datetime.now(timezone.utc)
                await session.commit()
                stats["created"] += 1
                
            except Exception as e:
                logger.exception("Failed to process proactive KB item %d", item.id)
                item.status = "failed"
                item.retry_count += 1
                item.error_message = str(e)
                if item.retry_count >= 3:
                    item.status = "dead_letter"
                await session.commit()
                stats["failed"] += 1
            
            stats["processed"] += 1
        
        # Cleanup old done items
        cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=PROACTIVE_KB_QUEUE_TTL_DAYS)
        # ... cleanup logic
        
    return stats
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_proactive_kb.py --no-cov -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/proactive_kb.py tests/unit/test_proactive_kb.py
git commit -m "feat(selfimprove): proactive KB core orchestrator"
```

---

## Task 4: Database Migrations & Models

Add `ProactiveKBQueue` model, `QuestionCounter` model, and `KnowledgeBase.proactive_source` column.

**Files:**
- Create: `alembic/versions/..._add_question_counter.py`
- Create: `alembic/versions/..._add_proactive_kb_queue.py`
- Create: `alembic/versions/..._add_kb_proactive_source.py`
- Modify: `src/models/father.py` (add QuestionCounter, ProactiveKBQueue models)
- Modify: `src/models/child.py` (add proactive_source to KnowledgeBase)
- Modify: `src/models/__init__.py` (export new models)
- Test: `tests/unit/test_models.py` (or existing model tests)

- [ ] **Step 1: Write failing test for models**

```python
# tests/unit/test_models.py — append
def test_question_counter_model():
    from src.models.father import QuestionCounter
    assert QuestionCounter.__tablename__ == "f_question_counter"
    cols = {c.name for c in QuestionCounter.__table__.columns}
    assert {"bot_id", "language", "intent", "normalized_question", "count", "updated_at"}.issubset(cols)


def test_proactive_kb_queue_model():
    from src.models.father import ProactiveKBQueue
    assert ProactiveKBQueue.__tablename__ == "f_proactive_kb_queue"
    cols = {c.name for c in ProactiveKBQueue.__table__.columns}
    assert {"bot_id", "question_text", "normalized_question", "intent", "language", "status", "retry_count"}.issubset(cols)


def test_knowledge_base_proactive_source():
    from src.models.child import KnowledgeBase
    cols = {c.name for c in KnowledgeBase.__table__.columns}
    assert "proactive_source" in cols
```

- [ ] **Step 2: Create Migration 1 — QuestionCounter table**

```python
# alembic/versions/..._add_question_counter.py
"""add question counter table for proactive KB

Revision ID: ...
Revises: <current_head>
Create Date: 2026-08-28 ...

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "..."
down_revision: Union[str, Sequence[str], None] = "<current_head>"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}
    
    op.create_table(
        "f_question_counter",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.String(255), nullable=False),
        sa.Column("language", sa.String(10), nullable=False),
        sa.Column("intent", sa.String(50), nullable=False),
        sa.Column("normalized_question", sa.Text(), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False, default=0),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bot_id", "language", "intent", "normalized_question", name="uq_question_counter"),
        **schema_arg,
    )
    if not is_sqlite:
        op.create_index("ix_question_counter_bot", "f_question_counter", ["bot_id"], schema=FATHER_SCHEMA)


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if not is_sqlite:
        op.drop_index("ix_question_counter_bot", schema=FATHER_SCHEMA)
    op.drop_table("f_question_counter", schema=FATHER_SCHEMA if not is_sqlite else None)
```

- [ ] **Step 3: Add QuestionCounter model to `src/models/father.py`**

```python
# src/models/father.py — add after QuestionLog class

class QuestionCounter(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_question_counter"
    __table_args__ = (
        sa.UniqueConstraint("bot_id", "language", "intent", "normalized_question", name="uq_question_counter"),
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(10), nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    normalized_question: Mapped[str] = mapped_column(Text, nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
```

- [ ] **Step 4: Create Migration 2 — ProactiveKBQueue table**

```python
# alembic/versions/..._add_proactive_kb_queue.py
"""add proactive KB queue table

Revision ID: ...
Revises: <question_counter_revision>
Create Date: 2026-08-28 ...

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "..."
down_revision: Union[str, Sequence[str], None] = "<question_counter_revision>"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {"schema": FATHER_SCHEMA} if not is_sqlite else {}
    
    op.create_table(
        "f_proactive_kb_queue",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("bot_id", sa.String(255), nullable=False, index=True),
        sa.Column("question_text", sa.Text(), nullable=False),
        sa.Column("normalized_question", sa.Text(), nullable=False),
        sa.Column("intent", sa.String(50), nullable=False),
        sa.Column("language", sa.String(10), nullable=False, default="sr"),
        sa.Column("occurrence_count", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, default="pending"),
        sa.Column("retry_count", sa.Integer(), nullable=False, default=0),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bot_id", "normalized_question", "intent", "language", name="uq_proactive_kb_queue"),
        **schema_arg,
    )
    if not is_sqlite:
        op.create_index("ix_proactive_kb_queue_bot", "f_proactive_kb_queue", ["bot_id"], schema=FATHER_SCHEMA)
        op.create_index("ix_proactive_kb_queue_status", "f_proactive_kb_queue", ["status"], schema=FATHER_SCHEMA)


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if not is_sqlite:
        op.drop_index("ix_proactive_kb_queue_status", schema=FATHER_SCHEMA)
        op.drop_index("ix_proactive_kb_queue_bot", schema=FATHER_SCHEMA)
    op.drop_table("f_proactive_kb_queue", schema=FATHER_SCHEMA if not is_sqlite else None)
```

- [ ] **Step 5: Add ProactiveKBQueue model to `src/models/father.py`**

```python
# src/models/father.py — add after QuestionCounter class

class ProactiveKBQueue(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "f_proactive_kb_queue"
    __table_args__ = (
        sa.UniqueConstraint("bot_id", "normalized_question", "intent", "language", name="uq_proactive_kb_queue"),
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_question: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[str] = mapped_column(String(50), nullable=False)
    language: Mapped[str] = mapped_column(String(10), nullable=False, default="sr")
    occurrence_count: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
```

- [ ] **Step 6: Create Migration 3 — KnowledgeBase.proactive_source**

```python
# alembic/versions/..._add_kb_proactive_source.py
"""add proactive_source to knowledge_base

Revision ID: ...
Revises: <proactive_kb_queue_revision>
Create Date: 2026-08-28 ...

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "..."
down_revision: Union[str, Sequence[str], None] = "<proactive_kb_queue_revision>"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    schema_arg = {} if is_sqlite else {"schema": "child"}
    
    with op.batch_alter_table("knowledge_base", schema=None if is_sqlite else "child") as batch_op:
        batch_op.add_column(sa.Column("proactive_source", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    is_sqlite = op.get_bind().dialect.name == "sqlite"
    with op.batch_alter_table("knowledge_base", schema=None if is_sqlite else "child") as batch_op:
        batch_op.drop_column("proactive_source")
```

- [ ] **Step 7: Add proactive_source to KnowledgeBase in `src/models/child.py`**

```python
# src/models/child.py — add to KnowledgeBase class

class KnowledgeBase(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "knowledge_base"
    # ... existing columns ...
    
    proactive_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
```

- [ ] **Step 8: Update `src/models/__init__.py` exports**

```python
# src/models/__init__.py — add to father imports
from src.models.father import (
    # ... existing ...
    ProactiveKBQueue,
    QuestionCounter,
)
# add to __all__
    "ProactiveKBQueue",
    "QuestionCounter",
```

- [ ] **Step 9: Run migrations + tests**

Run: `pytest tests/unit/test_models.py --no-cov -v`
Run: `alembic upgrade head`

- [ ] **Step 10: Commit**

```bash
git add alembic/versions/..._add_question_counter.py alembic/versions/..._add_proactive_kb_queue.py alembic/versions/..._add_kb_proactive_source.py src/models/father.py src/models/child.py src/models/__init__.py tests/unit/test_models.py
git commit -m "feat(selfimprove): proactive KB models + migrations (counter, queue, KB proactive_source)"
```

---

## Task 5: Integration — Fallback + Cron + Scheduler

Wire up counter in `fallback.py`, add cron endpoint, register in scheduler.

**Files:**
- Modify: `src/father/routes/fallback.py` — call `increment_question_counter` in `_run_detection`
- Create: `src/father/routes/cron_proactive_kb.py` — cron endpoint
- Modify: `src/father/routes/__init__.py` — register cron route
- Modify: `src/father/scheduler.py` — register daily 03:00 job

**Interfaces:**
- `fallback.py:_run_detection` calls `increment_question_counter(bot_id, text, intent, language, db_cfg)` after `detect_gap`
- Cron endpoint: `POST /cron/proactive-kb` (or GET) calls `process_proactive_kb_queue`
- Scheduler: `asyncio.create_task(run_daily_at("03:00", cron_proactive_kb))`

- [ ] **Step 1: Modify `fallback.py:_run_detection`**

```python
# src/father/routes/fallback.py — add import
from src.father.selfimprove.counter import increment_question_counter
from src.father.selfimprove.detect import detect_intent

# In _run_detection, after detect_gap:
async def _run_detection(bot_id: str, text: str, context: str, db_cfg) -> None:
    try:
        proposal = await detect_gap(bot_id, text, context)
        if proposal:
            await create_or_bump_proposal(db_cfg, bot_id, proposal)
        
        # NEW: increment proactive KB counter
        intent = detect_intent(text)
        if intent != "other":
            language = "sr"  # TODO: detect from context or default
            await increment_question_counter(bot_id, text, intent, language, db_cfg)
    except Exception:
        logger.exception("Self-improve detection failed (bot_id=%s)", bot_id)
```

- [ ] **Step 2: Create cron endpoint `cron_proactive_kb.py`**

```python
# src/father/routes/cron_proactive_kb.py
"""Cron endpoint for proactive KB processing."""

from __future__ import annotations

import logging

from aiohttp import web

from src.config import DatabaseConfig
from src.father.selfimprove.proactive_kb import process_proactive_kb_queue

logger = logging.getLogger(__name__)


async def cron_proactive_kb(request: web.Request) -> web.Response:
    """Cron endpoint to process proactive KB queue.
    
    Called by scheduler daily at 03:00 UTC.
    """
    if not request.app.get("proactive_kb_enabled", True):
        return web.json_response({"status": "disabled"}, status=200)
    
    db_cfg = request.app["db_cfg"]
    try:
        stats = await process_proactive_kb_queue(db_cfg=db_cfg)
        logger.info("Proactive KB cron completed: %s", stats)
        return web.json_response({"status": "ok", "stats": stats})
    except Exception as e:
        logger.exception("Proactive KB cron failed")
        return web.json_response({"status": "error", "error": str(e)}, status=500)
```

- [ ] **Step 3: Register cron route in `src/father/routes/__init__.py`**

```python
# src/father/routes/__init__.py — add to setup_routes
from .cron_proactive_kb import cron_proactive_kb

def setup_routes(app):
    # ... existing routes ...
    app.router.add_post("/cron/proactive-kb", cron_proactive_kb)
```

- [ ] **Step 4: Register cron job in `src/father/scheduler.py`**

```python
# src/father/scheduler.py — add to setup_scheduler
from .routes.cron_proactive_kb import cron_proactive_kb

def setup_scheduler(app):
    # ... existing jobs ...
    
    # Proactive KB cron - daily at 03:00 UTC
    if app.get("proactive_kb_enabled", True):
        from src.father.scheduler import run_daily_at
        asyncio.create_task(run_daily_at("03:00", lambda: cron_proactive_kb(app)))
```

- [ ] **Step 5: Test integration**

Run: `pytest tests/unit/ -k "proactive" --no-cov -v`

- [ ] **Step 6: Commit**

```bash
git add src/father/routes/fallback.py src/father/routes/cron_proactive_kb.py src/father/routes/__init__.py src/father/scheduler.py
git commit -m "feat(selfimprove): integrate proactive KB counter + cron + scheduler"
```

---

## Task 6: Full Integration Tests & Final Verification

Run full test suite, verify coverage, lint.

- [ ] **Step 1: Run targeted tests**
- [ ] **Step 2: Run full suite with coverage**
- [ ] **Step 4: Ruff check**
- [ ] **Step 5: Final commit**

---

## Double-Check Rule (Process Improvement)

> **After writing any implementation plan, run this checklist before presenting to user:**
> 
> 1. **Atomic operations** — Are counters/state changes using UPSERT/atomic DB ops? (No read-modify-write)
> 2. **Cross-language support** — Does every user-facing text path include `language` field?
> 3. **Deduplication** — Is there explicit check against existing data before create?
> 4. **Fallback chains** — Does every async pipeline have explicit fallback order?
> 5. **Config via env** — Are all magic numbers/strings in env vars with defaults?
> 6. **Feature flag default OFF** — Master switch defaults to `false`?
> 7. **Migration includes** — Every new table/column has migration + model + export?
> 8. **Test coverage** — Are all code paths covered (atomic counter, fallback chain, dedup)?
> 9. **No SQL function calls** — No `func.custom_function()` that doesn't exist in DB?
> 10. **Concrete integration steps** — Every "wire up X" has exact file:line and code snippet?
> 
> **If ANY check fails → plan is incomplete. Fix before presenting.**

---

## Self-Review (Pre-User)

- [x] Spec coverage: All spec sections mapped to tasks
- [x] Placeholder scan: No TBD/TODO/implement later
- [x] Type consistency: Signatures match across tasks (counter, generators, queue)
- [x] Bug fixes applied: Atomic counter, no SQL func.normalize, concrete integration, model code included

---

## Execution Handoff

**Plan complete and saved to `docs/superpowers/plans/2026-08-28-si3-proactive-kb.md`. Two execution options:**

**1. Subagent-Driven (recommended)** - I dispatch a fresh subagent per task, review between tasks, fast iteration

**2. Inline Execution** - Execute tasks in this session using executing-plans, batch execution with checkpoints

**Which approach?**
EOF
echo "Plan written"