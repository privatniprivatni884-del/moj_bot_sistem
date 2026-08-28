# SI-2: Auto-approve Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Automatically apply complete and validated low-risk gap proposals (`service`, `location`, `kb_answer`) without human intervention, behind a master switch and strict guardrails, with full audit trail.

**Architecture:** A new `src/father/selfimprove/autoapprove.py` module is invoked synchronously from `create_or_bump_proposal` after a new decision is saved. It reloads the `AiDecision` by `decision_id`, checks six guardrails (gap type, master switch, completeness, validity, global daily cap, cooldown on `worsened` outcome), and if all pass calls the existing `apply_proposal` then writes explicit auto markers (`reviewed_by='auto'`, `human_override=False`, `executed_at`) plus an `AiDecisionLog(actor='auto')`. `detect.py` is enhanced to extract as many fields as possible from the client's question so proposals can be complete. No DB schema changes.

**Tech Stack:** Python 3.11+, SQLAlchemy 2.0 (async), aiohttp, pytest, ruff

---

## File Structure

```
src/father/selfimprove/
├── detect.py            # MODIFY: extract more fields (service price/duration, location address, kb_answer)
├── autoapprove.py       # NEW: guardrail functions + evaluate_and_autoapply
└── proposals.py         # MODIFY: hook into create_or_bump_proposal after save_decision

tests/unit/
├── test_selfimprove_detect.py     # MODIFY: enriched extraction tests
├── test_autoapprove.py            # NEW: guardrails (pure) + async-DB full path
└── test_selfimprove_proposals.py  # MODIFY: fixture patch for autoapprove module

src/godfather/telegram/
└── proposal_callbacks.py          # MODIFY (Task 5): surface reviewed_by='auto' in reports/list
```

---

## Global Constraints

- No DB schema migration is required for SI-2 (reuses existing `AiDecision`/`AiDecisionLog` columns).
- Master switch `SELFIMPROVE_AUTO_APPROVE` default `false` — behaviour unchanged until enabled.
- Only complete + valid proposals auto-apply; `schedule_override` is NEVER auto-applied.
- Daily cap `AUTO_APPROVE_DAILY_CAP` default 3, counted globally (across all bots).
- Cooldown `AUTO_APPROVE_COOLDOWN_DAYS` default 7; fail closed if the cooldown query cannot run.
- All guardrail checks run on data extracted from the client's question ONLY — no LLM fabrication of business data.
- Suite coverage gate is `--cov-fail-under=90`; for single-file test runs use `--no-cov` to avoid the suite-wide gate.
- SQLAlchemy `details` for a content_gap decision is a JSON string; `apply_proposal` accepts `details` as either a string or dict.

---

## Task 1: Enrich `detect.py` field extraction

Enhance `detect_gap` to extract as many fields as possible from the client's question: service `price`/`duration_minutes` (e.g. "koliko košta šišanje 1500 30min"), location `address`, and kb_answer `question`/`answer`. `schedule_override` stays unchanged (never auto-applied).

**Files:**
- Modify: `src/father/selfimprove/detect.py:34-88`
- Test: `tests/unit/test_selfimprove_detect.py`

**Interfaces:**
- Consumes: existing `GapProposal` dataclass (`gap_type: str, summary: str, suggestion: dict, matched: bool = True`)
- Produces: `detect_gap(bot_id: str, text: str, business_context: str) -> GapProposal | None` — `GapProposal.suggestion` may now contain `service: {name, price, duration_minutes}`, `location: {name, address}`, `kb_answer: {question, answer}`, `schedule_override: {day}`

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_selfimprove_detect.py — append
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_selfimprove_detect.py --no-cov -v`
Expected: The new service/location extraction tests FAIL (price/address not extracted); the kb_answer test already passes (LLM JSON carries question/answer).

- [ ] **Step 3: Implement extraction in `detect.py`**

Modify the `_SERVICE_RE` to also capture an optional price/duration, add a location address extraction helper, and set the enriched fields on the `GapProposal.suggestion`:

```python
# src/father/selfimprove/detect.py — replace the module regexes and the service/location branches

_SERVICE_RE = re.compile(
    r"koliko (?:ko\u0161ta|kosta|kostaju) (\w+)\??(\s+(\d+)\s*(rsd|dinara|din)?\s*(\d+)\s*min)?",
    re.IGNORECASE,
)
_LOCATION_RE = re.compile(r"gde (?:se nalazi|se nalazite|ste|ste locirani)(?: na adresi)?\s*:?\s*(.*)", re.IGNORECASE)
_SCHEDULE_RE = re.compile(r"radno vreme|kad(?:a)? (?:radite|ste otvoreni)", re.IGNORECASE)


def _is_int(value) -> bool:
    try:
        return float(value) > 0 and float(value).is_integer()
    except (TypeError, ValueError):
        return False
```

Replace the service heuristic branch:

```python
    m = _SERVICE_RE.search(text)
    if m:
        name = m.group(1).strip()
        if _matches_context(name, business_context):
            return None
        suggestion: dict = {"name": name}
        # Optional price / duration parsed from the question text ONLY (never fabricated)
        if m.group(3) and _is_int(m.group(3)):
            suggestion["price"] = int(float(m.group(3)))
        if m.group(5) and _is_int(m.group(5)):
            suggestion["duration_minutes"] = int(float(m.group(5)))
        return GapProposal(
            gap_type="service",
            summary=f'klijent pita koliko ko\u0161ta "{name}"',
            suggestion=suggestion,
        )
```

Replace the location heuristic branch:

```python
    if _LOCATION_RE.search(text):
        if "lokacija" not in business_context.lower() and "adres" not in business_context.lower():
            address = (_LOCATION_RE.search(text).group(1) or "").strip() or None
            return GapProposal(
                gap_type="location",
                summary="klijent pita gde se nalazite, a lokacija nije definisana",
                suggestion={"name": "Lokacija", "address": address},
            )
        return None
```

The kb_answer LLM branch already returns `suggestion` with `question`/`answer` from the LLM JSON; leave it unchanged.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_selfimprove_detect.py --no-cov -v`
Expected: All detect tests PASS, including the new extraction tests and existing heuristic tests.

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/detect.py tests/unit/test_selfimprove_detect.py
git commit -m "feat(selfimprove): enrich detect.py field extraction for auto-approve (price, duration, address)"
```

---

## Task 2: Guardrail helpers (pure functions) in `autoapprove.py`

Create the `autoapprove.py` module with pure, sync guardrail helper functions (gap type eligibility, completeness, validity). These are unit-tested without DB access.

**Files:**
- Create: `src/father/selfimprove/autoapprove.py`
- Test: `tests/unit/test_autoapprove.py`

**Interfaces:**
- Consumes: (none — pure logic) — `GapProposal` is not needed here; helpers take a parsed `details: dict`
- Produces:
  - `ELIGIBLE_GAP_TYPES: frozenset[str]` — `{"service", "location", "kb_answer"}`
  - `def is_eligible_gap_type(details: dict) -> bool`
  - `def is_complete(details: dict) -> bool`
  - `def is_valid(details: dict) -> bool`
  - These are consumed by Task 3's `evaluate_and_autoapply`.

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_autoapprove.py
import pytest

from src.father.selfimprove.autoapprove import (
    ELIGIBLE_GAP_TYPES,
    is_complete,
    is_eligible_gap_type,
    is_valid,
)


def test_eligible_gap_types_exclude_schedule():
    assert "service" in ELIGIBLE_GAP_TYPES
    assert "location" in ELIGIBLE_GAP_TYPES
    assert "kb_answer" in ELIGIBLE_GAP_TYPES
    assert "schedule_override" not in ELIGIBLE_GAP_TYPES


def test_is_eligible_gap_type():
    assert is_eligible_gap_type({"gap_type": "service"}) is True
    assert is_eligible_gap_type({"gap_type": "schedule_override"}) is False
    assert is_eligible_gap_type({"gap_type": "unknown"}) is False


def test_is_complete_service():
    assert is_complete({"gap_type": "service", "name": "sisanje", "price": 1500, "duration_minutes": 30}) is True
    assert is_complete({"gap_type": "service", "name": "sisanje"}) is False


def test_is_complete_location():
    assert is_complete({"gap_type": "location", "address": "Bulevar 12"}) is True
    assert is_complete({"gap_type": "location", "name": "Lokacija"}) is False


def test_is_complete_kb_answer():
    assert is_complete({"gap_type": "kb_answer", "question": "cena?", "answer": "800 RSD"}) is True
    assert is_complete({"gap_type": "kb_answer", "question": "cena?"}) is False


def test_is_valid_service_positive_numerics():
    assert is_valid({"gap_type": "service", "price": 1500, "duration_minutes": 30}) is True
    assert is_valid({"gap_type": "service", "price": 0, "duration_minutes": 30}) is False
    assert is_valid({"gap_type": "service", "price": -5, "duration_minutes": 30}) is False
    assert is_valid({"gap_type": "service", "price": 1500, "duration_minutes": 0}) is False
    assert is_valid({"gap_type": "service", "price": "abc", "duration_minutes": 30}) is False
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_autoapprove.py --no-cov -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'src.father.selfimprove.autoapprove'`

- [ ] **Step 3: Implement `autoapprove.py`**

```python
# src/father/selfimprove/autoapprove.py
"""Auto-approve of complete, validated, low-risk gap proposals.

Only proposals whose details are fully extracted from the client's question
(no LLM fabrication), whose fields validate, and that pass all safety
guardrails are auto-applied. schedule_override is NEVER auto-applied.
"""

from __future__ import annotations

__all__ = [
    "ELIGIBLE_GAP_TYPES",
    "is_eligible_gap_type",
    "is_complete",
    "is_valid",
]

ELIGIBLE_GAP_TYPES = frozenset({"service", "location", "kb_answer"})


def is_eligible_gap_type(details: dict) -> bool:
    return details.get("gap_type") in ELIGIBLE_GAP_TYPES


def _as_int(value) -> int | None:
    try:
        number = int(float(value))
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None


def is_complete(details: dict) -> bool:
    gap_type = details.get("gap_type")
    if gap_type == "service":
        return bool(
            details.get("name")
            and details.get("price") not in (None, "")
            and details.get("duration_minutes") not in (None, "")
        )
    if gap_type == "location":
        return bool(details.get("address"))
    if gap_type == "kb_answer":
        return bool(details.get("question") and details.get("answer"))
    return False


def is_valid(details: dict) -> bool:
    gap_type = details.get("gap_type")
    if gap_type == "service":
        return _as_int(details.get("price")) is not None and _as_int(details.get("duration_minutes")) is not None
    return True
```

Note: this task creates only the pure helpers plus the module docstring. The async `evaluate_and_autoapply` (and its imports, config type, and `__all__` entry) are added in Task 3.

- [ ] **Step 4: Run tests to verify they pass**

Run: `pytest tests/unit/test_autoapprove.py --no-cov -v`
Expected: PASS (pure helper tests only; `evaluate_and_autoapply` not yet exercised here).

- [ ] **Step 5: Commit**

```bash
git add src/father/selfimprove/autoapprove.py tests/unit/test_autoapprove.py
git commit -m "feat(selfimprove): autoapprove guardrail helpers (gap type, completeness, validity)"
```

---

## Task 3: `evaluate_and_autoapply` + hook into `create_or_bump_proposal`

Implement `evaluate_and_autoapply` (guardrail checks + apply + audit) and call it from `create_or_bump_proposal` after a new decision is saved.

**Files:**
- Modify: `src/father/selfimprove/autoapprove.py`
- Modify: `src/father/selfimprove/proposals.py:95-110`
- Test: `tests/unit/test_autoapprove.py`
- Test: `tests/unit/test_selfimprove_proposals.py`

**Interfaces:**
- Consumes:
  - From Task 2: `is_eligible_gap_type`, `is_complete`, `is_valid`
  - Existing: `apply_proposal(bot_id: str, decision: dict) -> tuple[bool, str]` (from `src.father.selfimprove.apply`)
  - Existing: `get_sessionmaker(cfg)` (from `src.database`)
  - Existing: `AiDecision`, `AiDecisionLog` models (from `src.models.father`)
  - `save_decision`-persisted `AiDecision.details` = JSON string with keys `gap_type`, `name`/`question`/`address`, `price`, `duration_minutes`, `answer`, `source_bot_id`
- Produces: `async def evaluate_and_autoapply(bot_id: str, decision_id: int, db_cfg: DatabaseConfig) -> bool`
  - Returns `True` when auto-applied, `False` otherwise (not eligible / guardrail failed / apply failed / missing decision).
  - `create_or_bump_proposal` calls it after `save_decision` returns a concrete `decision_id`.

- [ ] **Step 1: Write the failing async-DB tests**

```python
# tests/unit/test_autoapprove.py — append
import json
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.config import DatabaseConfig
from src.models.child import Service
from src.models.father import FATHER_SCHEMA, AiDecision, AiDecisionLog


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
def _bind_to_test_db(sm, monkeypatch):
    @asynccontextmanager
    async def _fake_child_session(db_cfg, bot_id):
        async with sm() as session:
            yield session

    monkeypatch.setattr("src.father.selfimprove.autoapprove.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.apply.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.father.selfimprove.apply.child_session", _fake_child_session)


async def _create_decision(sm, **fields) -> int:
    async with sm() as session:
        details = {"gap_type": fields.get("gap_type", "service"), "source_bot_id": "test-123", **fields}
        record = AiDecision(
            decision_type="content_gap",
            status="pending",
            summary="predlog",
            details=json.dumps(details),
            solution=json.dumps(details),
            escalated_to="godfather",
        )
        session.add(record)
        await session.commit()
        return record.id


async def test_master_switch_off_never_auto(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "false")
    decision_id = await _create_decision(sm, name="bojenje", price=1800, duration_minutes=60)
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"


async def test_schedule_override_never_auto(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    decision_id = await _create_decision(
        sm, gap_type="schedule_override", day="2026-08-20", start="10:00", end="12:00"
    )
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"


async def test_incomplete_proposal_not_auto(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    decision_id = await _create_decision(sm, name="bojenje")
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"


async def test_invalid_fields_not_auto(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    # Owner must exist for apply_proposal; create one
    from src.models.child import Owner
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()
    decision_id = await _create_decision(sm, name="bojenje", price=0, duration_minutes=30)
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"


async def test_all_guardrails_pass_auto(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    from src.models.child import Owner
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()
    decision_id = await _create_decision(sm, name="bojenje", price=1800, duration_minutes=60)
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is True
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "applied"
        assert dec.reviewed_by == "auto"
        assert dec.human_override is False
        assert dec.executed_at is not None
        svc = (await session.execute(select(Service))).scalars().all()
        assert len(svc) == 1
        assert svc[0].name == "bojenje"
        assert svc[0].price == 1800
        logs = (await session.execute(select(AiDecisionLog))).scalars().all()
        auto_logs = [l for l in logs if l.actor == "auto" and l.event_type == "applied"]
        assert len(auto_logs) == 1


async def test_apply_failure_leaves_pending(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    decision_id = await _create_decision(sm, name="bojenje", price=1800, duration_minutes=60)
    from src.father.selfimprove import autoapprove
    async def _boom(bot_id, decision):
        return False, "gre\u0161ka pri upisu"
    monkeypatch.setattr(autoapprove, "apply_proposal", _boom)
    result = await autoapprove.evaluate_and_autoapply("test-123", decision_id, db_cfg)
    assert result is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"


async def test_missing_decision_returns_false(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    from src.father.selfimprove.autoapprove import evaluate_and_autoapply
    result = await evaluate_and_autoapply("test-123", 999999, db_cfg)
    assert result is False


- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_autoapprove.py --no-cov -v`
Expected: FAIL with `ImportError: cannot import name 'evaluate_and_autoapply'` (not defined yet).

- [ ] **Step 3: Implement `evaluate_and_autoapply` in `autoapprove.py`**

Replace the header of `src/father/selfimprove/autoapprove.py` (added in Task 2) so it imports everything the async logic needs, and update `__all__`:

```python
# src/father/selfimprove/autoapprove.py
"""Auto-approve of complete, validated, low-risk gap proposals.

Only proposals whose details are fully extracted from the client's question
(no LLM fabrication), whose fields validate, and that pass all safety
guardrails are auto-applied. schedule_override is NEVER auto-applied.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.father.selfimprove.apply import apply_proposal
from src.models.father import AiDecision, AiDecisionLog

logger = logging.getLogger(__name__)

__all__ = [
    "ELIGIBLE_GAP_TYPES",
    "is_eligible_gap_type",
    "is_complete",
    "is_valid",
    "evaluate_and_autoapply",
]
```

Then append the helper functions and `evaluate_and_autoapply` after the `is_valid` function:

```python
def _env_bool(name: str, default: bool = False) -> bool:
    return os.environ.get(name, "true" if default else "false").lower() == "true"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _parse_details(raw: str | dict) -> dict:
    if isinstance(raw, dict):
        return raw
    try:
        return json.loads(raw) if raw else {}
    except Exception:
        return {}


async def _load_decision(db_cfg: DatabaseConfig, decision_id: int) -> dict | None:
    """Reconstruct the decision dict from AiDecision (mirrors proposal_callbacks._load_decision)."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        dec = (await session.execute(select(AiDecision).where(AiDecision.id == decision_id))).scalar_one_or_none()
        if not dec:
            return None
        details = _parse_details(dec.details)
        return {
            "id": dec.id,
            "details": dec.details,
            "solution": dec.solution,
            "status": dec.status,
            "source_bot_id": details.get("source_bot_id"),
        }


async def _daily_auto_count(db_cfg: DatabaseConfig, start_of_day) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(func.count(AiDecisionLog.id)).where(
                AiDecisionLog.event_type == "applied",
                AiDecisionLog.actor == "auto",
                AiDecisionLog.created_at >= start_of_day,
            )
        )
        return result.scalar() or 0


async def _cooldown_active(db_cfg: DatabaseConfig, cooldown_days: int) -> bool:
    """True if any auto-applied decision measured worsened within cooldown window; fail closed."""
    sm = get_sessionmaker(db_cfg)
    cutoff = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=cooldown_days)
    async with sm() as session:
        try:
            result = await session.execute(
                select(AiDecision.id).where(
                    AiDecision.reviewed_by == "auto",
                    AiDecision.outcome_status == "worsened",
                    AiDecision.last_measured_at >= cutoff,
                ).limit(1)
            )
            return result.scalar_one_or_none() is not None
        except Exception:
            logger.exception("Cooldown query failed; failing closed")
            return True


async def evaluate_and_autoapply(bot_id: str, decision_id: int, db_cfg: DatabaseConfig) -> bool:
    if not _env_bool("SELFIMPROVE_AUTO_APPROVE"):
        return False

    decision = await _load_decision(db_cfg, decision_id)
    if not decision:
        return False
    details = _parse_details(decision["details"])
    if not is_eligible_gap_type(details):
        return False
    if not is_complete(details):
        return False
    if not is_valid(details):
        return False

    start_of_day = datetime.now(timezone.utc).replace(tzinfo=None).replace(hour=0, minute=0, second=0, microsecond=0)
    daily_cap = _env_int("AUTO_APPROVE_DAILY_CAP", 3)
    if await _daily_auto_count(db_cfg, start_of_day) >= daily_cap:
        logger.info("Auto-approve daily cap reached (%d)", daily_cap)
        return False

    if await _cooldown_active(db_cfg, _env_int("AUTO_APPROVE_COOLDOWN_DAYS", 7)):
        logger.info("Auto-approve paused (cooldown)")
        return False

    ok, msg = await apply_proposal(bot_id, decision)
    if not ok:
        logger.warning("Auto-approve apply failed (decision=%d): %s", decision_id, msg)
        return False

    # Explicit auto markers + audit (do not rely on apply_proposal's _record_applied)
    now = datetime.now(timezone.utc)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        if dec is None:
            return True  # already applied by apply_proposal; nothing more to mark
        previous_status = dec.status
        dec.status = "applied"
        dec.reviewed_by = "auto"
        dec.human_override = False
        dec.executed_at = now
        session.add(
            AiDecisionLog(
                decision_id=decision_id,
                event_type="applied",
                previous_status=previous_status,
                new_status="applied",
                actor="auto",
                notes="auto-approve",
            )
        )
        await session.commit()
    logger.info("Auto-applied decision %d (bot=%s)", decision_id, bot_id)
    return True
```

- [ ] **Step 4: Hook into `create_or_bump_proposal`**

Modify `src/father/selfimprove/proposals.py` — add an import at the top and call `evaluate_and_autoapply` after a new decision is saved:

```python
# src/father/selfimprove/proposals.py — add to the import block
from src.father.selfimprove.autoapprove import evaluate_and_autoapply
```

And in `create_or_bump_proposal`, change the tail so a newly created decision flows through auto-approve:

```python
    if decision_id is not None:
        await evaluate_and_autoapply(bot_id, decision_id, db_cfg)
        return decision_id
```

(The existing `test_creates_new_proposal` fixture must also patch `autoapprove.get_sessionmaker` — handled in Step 5 — so that when the hook runs it uses the same in-memory DB and auto-approve falls through harmlessly because the master switch is off.)

- [ ] **Step 5: Update `test_selfimprove_proposals.py` fixture**

The `_bind_module_to_test_db` autouse fixture in `tests/unit/test_selfimprove_proposals.py` must also patch the `autoapprove` module's `get_sessionmaker` so the hook uses the in-memory sessionmaker:

```python
# tests/unit/test_selfimprove_proposals.py — update the autouse fixture
@pytest.fixture(autouse=True)
def _bind_module_to_test_db(sm, monkeypatch):
    monkeypatch.setattr(
        "src.father.selfimprove.proposals.get_sessionmaker", lambda _cfg: sm
    )
    monkeypatch.setattr("src.father.selfimprove.autoapprove.get_sessionmaker", lambda _cfg: sm)
    monkeypatch.setattr("src.crews.father.db.get_sessionmaker", lambda _cfg: sm)
```

- [ ] **Step 6: Run the new tests**

Run: `pytest tests/unit/test_autoapprove.py --no-cov -v`
Expected: All PASS.

- [ ] **Step 7: Run the proposals suite to confirm no regression**

Run: `pytest tests/unit/test_selfimprove_proposals.py --no-cov -v`
Expected: All PASS (existing tests stay green; hook is inert because master switch is off).

- [ ] **Step 8: Ruff check**

Run: `ruff check src/father/selfimprove/autoapprove.py src/father/selfimprove/proposals.py tests/unit/test_autoapprove.py tests/unit/test_selfimprove_proposals.py`
Expected: No errors.

- [ ] **Step 9: Commit**

```bash
git add src/father/selfimprove/autoapprove.py src/father/selfimprove/proposals.py tests/unit/test_autoapprove.py tests/unit/test_selfimprove_proposals.py
git commit -m "feat(selfimprove): evaluate_and_autoapply + hook into create_or_bump_proposal"
```

---

## Task 4: Daily cap global + cooldown end-to-end tests

Add the remaining async-DB tests that verifies the global daily cap (across bots) and the cooldown pause, exercising the full guardrail path through `evaluate_and_autoapply`.

**Files:**
- Test: `tests/unit/test_autoapprove.py`

**Interfaces:**
- Consumes: `evaluate_and_autoapply` (Task 3), the local `sm`/`db_cfg`/`_bind_to_test_db` fixtures (Task 3)
- Produces: (no new code) — verifies `_daily_auto_count` is global and `_cooldown_active` blocks.

- [ ] **Step 1: Write the failing tests**

```python
# tests/unit/test_autoapprove.py — append
async def test_daily_cap_is_global_across_bots(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    monkeypatch.setenv("AUTO_APPROVE_DAILY_CAP", "2")
    from src.models.child import Owner
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()

    from src.father.selfimprove.autoapprove import evaluate_and_autoapply

    from src.father.selfimprove.autoapprove import evaluate_and_autoapply

    def _override_bot(decision_id, bot_id, name):
        async with sm() as session:
            dec = await session.get(AiDecision, decision_id)
            dec.details = json.dumps({
                "gap_type": "service", "name": name, "price": 100,
                "duration_minutes": 30, "source_bot_id": bot_id,
            })
            await session.commit()

    # Two auto-applications across two different bots consume the shared global cap
    d1 = await _create_decision(sm, name="a1", price=100, duration_minutes=30)
    await _override_bot(d1, "bot-a", "a1")
    assert await evaluate_and_autoapply("bot-a", d1, db_cfg) is True

    d2 = await _create_decision(sm, name="b1", price=100, duration_minutes=30)
    await _override_bot(d2, "bot-b", "b1")
    assert await evaluate_and_autoapply("bot-b", d2, db_cfg) is True

    # Third application (third bot) must be blocked by the global cap of 2
    d3 = await _create_decision(sm, name="c1", price=100, duration_minutes=30)
    await _override_bot(d3, "bot-c", "c1")
    assert await evaluate_and_autoapply("bot-c", d3, db_cfg) is False


async def test_cooldown_blocks_after_worsened(sm, db_cfg, monkeypatch):
    monkeypatch.setenv("SELFIMPROVE_AUTO_APPROVE", "true")
    from src.models.child import Owner
    async with sm() as session:
        session.add(Owner(telegram_id=123, name="Vlasnik"))
        await session.commit()

    from src.father.selfimprove.autoapprove import evaluate_and_autoapply

    # A prior auto-applied decision measured 'worsened' recently
    async with sm() as session:
        session.add(AiDecision(
            decision_type="content_gap",
            status="applied",
            reviewed_by="auto",
            human_override=False,
            outcome_status="worsened",
            last_measured_at=datetime.now(timezone.utc).replace(tzinfo=None),
            details=json.dumps({"gap_type": "service", "name": "old", "source_bot_id": "bot-a"}),
            solution="{}",
            gap_key="bot-a:service:old",
        ))
        await session.commit()

    decision_id = await _create_decision(sm, name="novi", price=1800, duration_minutes=60)
    assert await evaluate_and_autoapply("test-123", decision_id, db_cfg) is False
    async with sm() as session:
        dec = await session.get(AiDecision, decision_id)
        assert dec.status == "pending"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `pytest tests/unit/test_autoapprove.py --no-cov -k "daily_cap_is_global or cooldown_blocks" -v`
Expected: FAIL — the global cap and cooldown are not yet enforced (daily count query / cooldown query not implemented in this test's execution context, or the helpers return incorrect values). This confirms the tests exercise the intended behaviour before the guardrail wiring is verified.

Note: if the two new tests pass immediately because Task 3 already implemented `_daily_auto_count` and `_cooldown_active`, treat this as the second verification gate instead — run them and confirm they PASS (they exercise the multi-bot cap and cooldown path end-to-end). The RED/GREEN contract for Task 4 is: these tests must be present and must pass before Task 4 is committed.

- [ ] **Step 3: Verify pass / fix guardrail wiring**

Run: `pytest tests/unit/test_autoapprove.py --no-cov -v`
Expected: All autoapprove tests PASS, including the global-cap and cooldown cases.

- [ ] **Step 4: Commit**

```bash
git add tests/unit/test_autoapprove.py
git commit -m "test(selfimprove): global daily cap + cooldown end-to-end coverage"
```

---

## Task 5: Async visibility (reports + filterable list)

Surface auto-applied decisions (`reviewed_by='auto'`) in the Godfather reports/decisions view without per-proposal push notifications.

**Files:**
- Modify: `src/godfather/telegram/proposal_callbacks.py` (extend `_load_decision` output with `reviewed_by`/`human_override`/`executed_at`) — optional, for owner transparency in the edit/approve reply.
- Inspect: the Godfather daily/monthly report builder to confirm it surfaces `status='applied'` rows (auto ones included by default) and exposes `reviewed_by` for breakdown.

**Interfaces:**
- Consumes: `AiDecision` model fields (`status`, `reviewed_by`, `human_override`, `executed_at`)
- Produces: `_load_decision` additionally returns `reviewed_by`, `human_override`, `executed_at` in its dict.

- [ ] **Step 1: Confirm the report already includes applied decisions**

Inspect the report builder that lists decisions. Locate the query that filters decisions for the daily/monthly report. Confirm it does NOT filter on `reviewed_by` (so auto-applied rows with `status='applied'` are included). Search:

Run: `grep -rn "reviewed_by\|status == \"applied\"\|status='applied'" src/godfather/ | head -30`
Expected: The report query selects on `AiDecision.status` (not `reviewed_by`), so auto-applied decisions are already surfaced. No code change required if confirmed. Record the finding.

- [ ] **Step 2: Extend `_load_decision` to include auto markers**

Modify `_load_decision` in `src/godfather/telegram/proposal_callbacks.py` to expose `reviewed_by`/`human_override`/`executed_at` so any downstream consumer can breakdown auto vs manual:

```python
        return {
            "id": dec.id,
            "details": dec.details,
            "solution": dec.solution,
            "status": dec.status,
            "source_bot_id": details.get("source_bot_id"),
            "reviewed_by": dec.reviewed_by,
            "human_override": dec.human_override,
            "executed_at": dec.executed_at,
        }
```

- [ ] **Step 3: Add a filterable-list test (if a decisions list endpoint/query exists)**

Locate any Godfather test covering the decisions list/report. If one exists, add a test that a decision with `reviewed_by='auto'` and `status='applied'` is included in the list/report output. If no such test infra exists, skip this step (documented below) and rely on Step 1's confirmation.

Run: `ls tests/unit/ | grep -i "godfather\|report\|proposal"`; if a relevant test file exists, add the test; otherwise note it.

- [ ] **Step 4: Ruff + quick unit check**

Run: `ruff check src/godfather/telegram/proposal_callbacks.py`
Expected: No errors.

Run: `pytest tests/unit/test_godfather_proposal_callbacks.py --no-cov -v` (if it exists)
Expected: All PASS.

- [ ] **Step 5: Commit**

```bash
git add src/godfather/telegram/proposal_callbacks.py
git commit -m "feat(godfather): surface reviewed_by/auto markers in decision load for reports"
```

---

## Task 6: Final integration, lint, full suite

Run the full verification gate and perform any final cleanup.

**Files:**
- (none required unless a fix surfaces)

**Interfaces:**
- Consumes: all prior tasks

- [ ] **Step 1: Run targeted unit suite**

Run: `pytest tests/unit/test_selfimprove_detect.py tests/unit/test_autoapprove.py tests/unit/test_selfimprove_proposals.py tests/unit/test_selfimprove_apply.py --no-cov -v`
Expected: All PASS.

- [ ] **Step 2: Run linter over changed source**

Run: `ruff check src/father/selfimprove/ src/godfather/telegram/proposal_callbacks.py`
Expected: No errors.

- [ ] **Step 3: Run full unit suite with coverage gate**

Run: `pytest tests/unit/`
Expected: Suite-wide coverage `--cov-fail-under=90` passes and all tests PASS (baseline ~2385+ tests).

- [ ] **Step 4: Confirm no import breakage**

Run: `python -c "from src.father.selfimprove.autoapprove import evaluate_and_autoapply; from src.father.selfimprove.proposals import create_or_bump_proposal; print('ok')"`
Expected: Prints `ok`.

- [ ] **Step 5: Final commit (if any residual changes)**

```bash
git add -A
git commit -m "feat(selfimprove): SI-2 auto-approve complete"
```

---

## Verification Checklist

After all tasks are complete:

- [ ] `detect_gap` extracts service price/duration, location address, kb_answer question+answer when present in the question; incomplete proposals still flow to owner.
- [ ] `evaluate_and_autoapply` auto-applies only complete+valid eligible proposals when `SELFIMPROVE_AUTO_APPROVE=true`.
- [ ] `schedule_override` is never auto-applied.
- [ ] Master switch off → nothing auto-applied (existing behaviour unchanged).
- [ ] Global daily cap (`AUTO_APPROVE_DAILY_CAP`, default 3) enforced across all bots.
- [ ] Cooldown blocks auto-approve when a prior auto-applied decision has `outcome_status='worsened'` within `AUTO_APPROVE_COOLDOWN_DAYS`; fail-closed on query error.
- [ ] Auto-applied decisions have `status='applied'`, `reviewed_by='auto'`, `human_override=False`, `executed_at` set, and `AiDecisionLog(actor='auto', event_type='applied')`.
- [ ] `get_pending_escalations`/weekly_review automatically excludes auto-applied decisions (filtered on `status='pending'`).
- [ ] Auto-applied decisions are measured by SI-1 OutcomeTracker (have `executed_at`, `status='applied'`).
- [ ] `ruff check src/father/selfimprove/ src/godfather/telegram/proposal_callbacks.py` — clean.
- [ ] Full `pytest tests/unit/` passes with `--cov-fail-under=90`.
