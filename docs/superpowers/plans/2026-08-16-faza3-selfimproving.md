# Faza 3: Self-improving (detekcija → analiza → potvrda → primena) — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kada klijent pita nešto što bot ne zna (`unknown`), a podatak ima smisla dodati, sistem detektuje prazninu, godfather je analizira, vlasnik potvrdi preko Telegram dugmadi, i father direktno upiše podatak (INSERT only) u child tabelu.

**Architecture:** father `detect_gap` (heuristika→LLM) proizvodi `GapProposal`; `create_or_bump_proposal` kreira/pending-dedup `AiDecision` (content_gap, escalated_to godfather); godfather analyst proširuje analizu (duplikat/format/preporuka); godfather telegram notifikuje vlasnika sa dugmadima; `apply_proposal` INSERT-only + AiDecisionLog.

**Tech Stack:** Python 3.12+, PTB 22.8, aiohttp (father/godfather), SQLAlchemy, Groq

## Global Constraints

- Srpski jezik za sve user-facing poruke.
- `unknown` odgovor pokreće detekciju; `out_of_domain` NIKADA ne pokreće.
- INSERT only — nikad UPDATE/DELETE; konflikt sa postojećim → odbaci se.
- Direktan upis na taj bot; NE menja se template.
- Callback-ovi `gap_approve/gap_edit/gap_reject` prolaze kroz `require_owner`.
- Config parametri: `max_proposals_per_bot_day=5`, `proposal_ttl_days=7`, `notify_client_on_apply=false`.
- Faze 1-2b VAN opsega (grupe, help toggle, role sistem ne menjaju se).
- Postojeći testovi moraju ostati zeleni (trenutno 2124 passed / 6 skipped na main).
- ruff bez grešaka.

---

### Task 1: `detect.py` — GapProposal + heuristika + LLM detekcija

**Files:**
- Create: `src/father/selfimprove/detect.py`
- Create: `src/father/selfimprove/__init__.py`
- Test: `tests/unit/test_selfimprove_detect.py`

**Interfaces:**
- Consumes: `chat_completion(system_prompt, user_message, model, temperature) -> str` (src/father/groq_client.py:18)
- Produces:
  - `@dataclass GapProposal: gap_type: str; summary: str; suggestion: dict; matched: bool`
  - `detect_gap(bot_id: str, text: str, business_context: str) -> GapProposal | None`

- [ ] **Step 1: Napisati failing test `tests/unit/test_selfimprove_detect.py`**

```python
from __future__ import annotations

from unittest.mock import AsyncMock, patch

from src.father.selfimprove.detect import GapProposal, detect_gap


def test_heuristic_service_price():
    """'koliko kosta X' -> service proposal."""
    result = detect_gap("test-123", "koliko kosta bojenje?", "Usluge: sisanje")
    assert result is not None
    assert result.gap_type == "service"
    assert result.suggestion["name"] == "bojenje"


def test_heuristic_location():
    result = detect_gap("test-123", "gde se nalazite?", "")
    assert result is not None
    assert result.gap_type == "location"


def test_heuristic_schedule():
    result = detect_gap("test-123", "koje je vase radno vreme?", "")
    assert result is not None
    assert result.gap_type == "schedule_override"


def test_known_topic_not_gap():
    """Pitanje o necemu sto postoji u kontekstu -> nije praznina."""
    result = detect_gap("test-123", "koliko kosta sisanje?", "Usluge: sisanje 500 RSD")
    assert result is None


def test_llm_fallback_on_ambiguous():
    """Nejasno pitanje -> LLM se poziva i vraca GapProposal ili None."""
    llm_json = '{"gap_type": "kb_answer", "summary": "cena depilacije", "suggestion": {"question": "cena depilacije", "answer": "depilacija kosta 800 RSD"}}'
    with patch("src.father.selfimprove.detect.chat_completion", new=AsyncMock(return_value=llm_json)):
        result = detect_gap("test-123", "koliko kosta depilacija nogu?", "Usluge: sisanje")
    assert result is not None
    assert result.gap_type == "kb_answer"


def test_llm_returns_none():
    with patch("src.father.selfimprove.detect.chat_completion", new=AsyncMock(return_value="null")):
        result = detect_gap("test-123", "neko cudno pitanje", "")
    assert result is None


def test_llm_exception_returns_none():
    with patch("src.father.selfimprove.detect.chat_completion", new=AsyncMock(side_effect=Exception("boom"))):
        result = detect_gap("test-123", "neko cudno pitanje", "")
    assert result is None
```

> Napomena: `detect_gap` mora biti async (zove `chat_completion`). Testovi koriste `asyncio.run` pattern (sync test + `asyncio.run(detect_gap(...))`) — pogledaj kako test_bot_child_main.py radi async testove, ili koristi `@pytest.mark.asyncio` (asyncio_mode="auto" je uključen). Prilagodi pozive shodno tome.

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_selfimprove_detect.py -q -p no:cacheprovider --no-cov`
Expected: FAIL — `ModuleNotFoundError: src.father.selfimprove`.

- [ ] **Step 3: Kreirati `src/father/selfimprove/__init__.py` i `detect.py`**

`__init__.py`:
```python
from src.father.selfimprove.detect import GapProposal, detect_gap

__all__ = ["GapProposal", "detect_gap"]
```

`detect.py`:
```python
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

_SERVICE_RE = re.compile(r"koliko (?:ko\u0161ta|kosta|kostaju) (.+)", re.IGNORECASE)
_LOCATION_RE = re.compile(r"gde (?:se nalazi|se nalazite|ste|ste locirani)", re.IGNORECASE)
_SCHEDULE_RE = re.compile(r"radno vreme|kad(?:a)? (?:radite|ste otvoreni)", re.IGNORECASE)


@dataclass
class GapProposal:
    gap_type: str
    summary: str
    suggestion: dict
    matched: bool = True


def _matches_context(text: str, business_context: str) -> bool:
    """Vraća True ako se text pominje u kontekstu (podatak već postoji)."""
    lowered = text.lower()
    for token in re.findall(r"\b\w+\b", lowered):
        if len(token) >= 3 and token in business_context.lower():
            return True
    return False


async def detect_gap(bot_id: str, text: str, business_context: str) -> GapProposal | None:
    # Heuristika: service po ceni
    m = _SERVICE_RE.search(text)
    if m and not _matches_context(m.group(1).strip(), business_context):
        return GapProposal(
            gap_type="service",
            summary=f'klijent pita koliko ko\u0161ta "{m.group(1).strip()}"',
            suggestion={"name": m.group(1).strip()},
        )

    if _LOCATION_RE.search(text) and "lokacija" not in business_context.lower() and "adres" not in business_context.lower():
        return GapProposal(
            gap_type="location",
            summary="klijent pita gde se nalazite, a lokacija nije definisana",
            suggestion={},
        )

    if _SCHEDULE_RE.search(text) and "radno vreme" not in business_context.lower():
        return GapProposal(
            gap_type="schedule_override",
            summary="klijent pita za radno vreme, a ono nije definisano",
            suggestion={},
        )

    # LLM fallback
    try:
        from src.father.groq_client import chat_completion

        system_prompt = (
            "Ti si asistent koji analizira pitanja klijenata Telegram bota.\n"
            "Kada klijent pita ne\u0161to \u0161to bot ne zna, a podatak ima smisla dodati, "
            "vrati JSON: {\"gap_type\": \"service\"|\"location\"|\"schedule_override\"|\"kb_answer\", "
            "\"summary\": \"opis\", \"suggestion\": {polja za dodavanje}}.\n"
            "Ako pitanje nije praznina (ve\u0107 postoji, ili van domena), vrati null.\n"
            f"Kontekst bota:\n{business_context}"
        )
        raw = await chat_completion(system_prompt, f'Pitanje klijenta: "{text}"', temperature=0.1)
        if not raw or raw.strip().lower() == "null":
            return None
        data = json.loads(raw)
        if not isinstance(data, dict) or not data.get("gap_type"):
            return None
        return GapProposal(
            gap_type=data["gap_type"],
            summary=data.get("summary", ""),
            suggestion=data.get("suggestion", {}),
        )
    except Exception:
        logger.exception("detect_gap LLM failed (bot_id=%s)", bot_id)
        return None
```

- [ ] **Step 4: Run test da verifikuješ da prolazi**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_selfimprove_detect.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/ tests/unit/test_selfimprove_detect.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: selfimprove detect - heuristika + LLM detekcija praznine`
Stage: `src/father/selfimprove/__init__.py src/father/selfimprove/detect.py tests/unit/test_selfimprove_detect.py`

---

### Task 2: `proposals.py` — create_or_bump_proposal (dedup + cap + TTL)

**Files:**
- Create: `src/father/selfimprove/proposals.py`
- Test: `tests/unit/test_selfimprove_proposals.py`

**Interfaces:**
- Consumes: `GapProposal` (Task 1), `AiDecision` model (src/models/father.py:170), `save_decision` (src/crews/father/db.py:139)
- Produces:
  - `create_or_bump_proposal(db_cfg, bot_id: str, proposal: GapProposal) -> int | None`
    (None = dedup/cap/ttl-ignored; int = decision id kreiran)

- [ ] **Step 1: Napisati failing test `tests/unit/test_selfimprove_proposals.py`**

Koristi in-memory SQLite (kao postojeći testovi — pogledaj `tests/unit/test_crews_father_db.py` za obrazac session wiringa):

```python
from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from src.config import DatabaseConfig
from src.father.selfimprove.detect import GapProposal
from src.father.selfimprove.proposals import create_or_bump_proposal
from src.models.father import FATHER_SCHEMA, AiDecision


def _make_proposal(name="bojenje") -> GapProposal:
    return GapProposal(
        gap_type="service",
        summary=f'klijent pita koliko ko\u0161ta "{name}"',
        suggestion={"name": name},
    )


async def test_creates_new_proposal(sm):
    db_cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema=FATHER_SCHEMA)
    decision_id = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    assert decision_id is not None
    async with sm() as session:
        dec = (await session.execute(select(AiDecision).where(AiDecision.id == decision_id))).scalar_one()
        assert dec.decision_type == "content_gap"
        assert dec.status == "pending"
        assert dec.escalated_to == "godfather"


async def test_dedup_bumps_not_creates(sm, db_cfg):
    first = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    second = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    assert second is None
    async with sm() as session:
        rows = (await session.execute(select(AiDecision).where(AiDecision.decision_type == "content_gap"))).scalars().all()
        assert len(rows) == 1


async def test_ttl_expires_old_pending(sm, db_cfg):
    # kreiraj pending pa ga postavi u proslost
    first = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    async with sm() as session:
        dec = (await session.execute(select(AiDecision).where(AiDecision.id == first))).scalar_one()
        dec.created_at = datetime.now() - timedelta(days=10)
        await session.commit()
    second = await create_or_bump_proposal(db_cfg, "test-123", _make_proposal())
    assert second is not None
```

> Ovi testovi koriste `sm` i `db_cfg` fixture-je koje treba definisati u test fajlu (in-memory SQLite + sessionmaker vezan za tu bazu). Pogledaj kako `tests/unit/test_crews_father_db.py` ili slični testovi prave sessionmaker — prilagodi. `AiDecision.__table_args__` koristi `FATHER_SCHEMA`, pa schema mora postojati (create_all sa schema).

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_selfimprove_proposals.py -q -p no:cacheprovider --no-cov`
Expected: FAIL — `ModuleNotFoundError`.

- [ ] **Step 3: Kreirati `src/father/selfimprove/proposals.py`**

```python
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from src.config import DatabaseConfig
from src.crews.father.db import save_decision
from src.database import get_sessionmaker
from src.father.selfimprove.detect import GapProposal
from src.models.father import FATHER_SCHEMA, AiDecision

logger = logging.getLogger(__name__)

MAX_PROPOSALS_PER_BOT_DAY = 5
PROPOSAL_TTL_DAYS = 7


def _gap_key(proposal: GapProposal) -> str:
    name = proposal.suggestion.get("name") or proposal.suggestion.get("question") or ""
    return f"{proposal.gap_type}:{name}"


async def create_or_bump_proposal(db_cfg: DatabaseConfig, bot_id: str, proposal: GapProposal) -> int | None:
    sm = get_sessionmaker(db_cfg)
    gap_key = _gap_key(proposal)

    async with sm() as session:
        # TTL: expire stale pending za isti gap
        cutoff = datetime.now(timezone.utc) - timedelta(days=PROPOSAL_TTL_DAYS)
        stale = await session.execute(
            select(AiDecision).where(
                AiDecision.decision_type == "content_gap",
                AiDecision.status == "pending",
                AiDecision.created_at < cutoff,
            )
        )
        for dec in stale.scalars().all():
            dec.status = "expired"

        # Dnevni cap: broj novih predloga danas za ovaj bot
        start_of_day = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
        today = await session.execute(
            select(AiDecision).where(
                AiDecision.decision_type == "content_gap",
                AiDecision.created_at >= start_of_day,
            )
        )
        today_count = len(today.scalars().all())
        if today_count >= MAX_PROPOSALS_PER_BOT_DAY:
            logger.info("Daily cap reached for %s (%d)", bot_id, today_count)
            return None

        # Dedup: postoji li pending content_gap sa istim kljucem?
        all_gaps = await session.execute(
            select(AiDecision).where(
                AiDecision.decision_type == "content_gap",
                AiDecision.status == "pending",
            )
        )
        for dec in all_gaps.scalars().all():
            details = json.loads(dec.details or "{}")
            if f"{details.get('gap_type')}:{details.get('name') or details.get('question') or ''}" == gap_key:
                details["repeat_count"] = int(details.get("repeat_count", 1)) + 1
                dec.details = json.dumps(details)
                await session.commit()
                return None

        await session.commit()

    decision_id = await save_decision(db_cfg, {
        "decision_type": "content_gap",
        "status": "pending",
        "summary": proposal.summary,
        "escalated_to": "godfather",
        "risk_level": "info",
        "details": {
            "gap_type": proposal.gap_type,
            **proposal.suggestion,
            "source_bot_id": bot_id,
            "repeat_count": 1,
        },
        "solution": proposal.suggestion,
    })
    return decision_id
```

- [ ] **Step 4: Run test da verifikuješ da prolazi**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_selfimprove_proposals.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

> Napomena o atomicity: spec §4.4.2 traži atomic dedup (unikatan indeks ILI FOR UPDATE). U SQLite testu, serijski pristup je OK. U planu se dodaje **unikatan indeks** kao zaseban zadatak (Task 8, migracija). Za sada implementacija radi serijski; pravi race-guard dolazi sa migracijom.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/proposals.py tests/unit/test_selfimprove_proposals.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: selfimprove proposals - pending dedup + dnevni cap + TTL`
Stage: `src/father/selfimprove/proposals.py tests/unit/test_selfimprove_proposals.py`

---

### Task 3: father fallback — pokretanje detekcije na `unknown`

**Files:**
- Modify: `src/father/routes/fallback.py`
- Test: `tests/unit/test_father_fallback_routes.py`

**Interfaces:**
- Consumes: `detect_gap(bot_id, text, business_context)` (Task 1), `create_or_bump_proposal(db_cfg, bot_id, proposal)` (Task 2), `request.app["db_cfg"]`
- Produces: detekcija se pokreće kad `answer_type == "unknown"` (NE `out_of_domain`); predlog se kreira/bump-a; **ne blokira** odgovor klijentu.

- [ ] **Step 1: Napisati failing test u `tests/unit/test_father_fallback_routes.py`**

U postojećoj klasi (TestFallbackEndpoint), dodati:

```python
    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch(
        "src.father.routes.fallback.chat_completion",
        return_value='{"type": "unknown", "text": "Nemam informacije"}',
    )
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_unknown_triggers_detect(self, mock_sm, mock_chat, mock_budget, mock_cb):
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
            patch(
                "src.father.routes.fallback._query_knowledge_base",
                return_value=None,
            ),
            patch(
                "src.father.selfimprove.detect.detect_gap",
                new=AsyncMock(return_value=GapProposal("service", "test", {"name": "bojenje"})),
            ),
            patch(
                "src.father.selfimprove.proposals.create_or_bump_proposal",
                new=AsyncMock(return_value=123),
            ),
        ):
            request = _make_post_request(
                b'{"bot_id": "test-123", "text": "koliko kosta bojenje?"}'
            )
            resp = await fallback_handler(request)
        assert resp.status == 200
        from src.father.selfimprove.detect import detect_gap

        detect_gap.assert_awaited()
```

> Napomena: `_ask_llm` u Fazi 2/2b vraća `answer_type`. Poredjaj: detekcija se pokreće posle `answer_type` izračunavanja, samo za `unknown`. Test mora da importuje `GapProposal` i `AsyncMock`. Prilagodi postojećim mock patternima u fajlu.

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_father_fallback_routes.py::TestFallbackEndpoint::test_unknown_triggers_detect -q -p no:cacheprovider --no-cov`
(Prilagodi naziv klase prema stvarnoj.)
Expected: FAIL — detect_gap nije pozvan.

- [ ] **Step 3: Implementirati u `src/father/routes/fallback.py`**

Posle izračunavanja `answer_type` (trenutno ~line 280), dodati:

```python
        # Self-improving: detektuj prazninu samo za unknown (NE out_of_domain)
        if answer_type == "unknown":
            try:
                from src.father.selfimprove.detect import detect_gap
                from src.father.selfimprove.proposals import create_or_bump_proposal

                proposal = await detect_gap(bot_id, text, context)
                if proposal and proposal.matched:
                    await create_or_bump_proposal(request.app["db_cfg"], bot_id, proposal)
            except Exception:
                logger.exception("Self-improve detection failed (bot_id=%s)", bot_id)
```

> Ovo je posle `await session.commit()` (nakon KB/LLM obrade), pre finalnog `return web.json_response`. Detekcija ne utiče na odgovor klijentu — samo kreira predlog u pozadini.

- [ ] **Step 4: Run test da verifikuješ da prolazi**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_father_fallback_routes.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/father/routes/fallback.py tests/unit/test_father_fallback_routes.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: father pokrece self-improve detekciju na unknown odgovor`
Stage: `src/father/routes/fallback.py tests/unit/test_father_fallback_routes.py`

---

### Task 4: godfather analyst — proširenje za content_gap

**Files:**
- Modify: `src/crews/godfather/analyst.py`
- Test: `tests/unit/test_crews_godfather_*.py` (nađi postojeći analyst test ili kreiraj)

**Interfaces:**
- Consumes: `run_analysis(escalation: dict, cost_tracker=None) -> dict` (postojeći)
- Produces: za `decision_type="content_gap"` → `enriched_analysis` sadrži `{"verdict": "recommended"|"risk", "reasons": [...]}`

- [ ] **Step 1: Napisati failing test**

Kreiraj `tests/unit/test_crews_godfather_analyst.py`:

```python
from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_content_gap_validates_duplicate():
    from src.crews.godfather.analyst import run_analysis

    escalation = {
        "decision_type": "content_gap",
        "summary": "dodaj uslugu bojenje",
        "details": json.dumps({"gap_type": "service", "name": "bojenje", "source_bot_id": "test-123"}),
    }
    with patch("src.crews.godfather.analyst.godfather_get_llm") as mock_llm_factory:
        llm = AsyncMock()
        llm.generate = AsyncMock(return_value='{"verdict": "recommended", "reasons": ["usluga ne postoji"]}')
        llm.last_usage = None
        mock_llm_factory.return_value = llm
        result = await run_analysis(escalation)
    assert "content_gap" in result.get("enriched_analysis", {}).get("reasons", []) or result["enriched_analysis"].get("verdict")
```

> Ovo je sketch — implementer mora da pogleda kako postojeći analyst testovi mock-uju LLM i prilagodi. Ključ: za content_gap, enriched_analysis sadrži verdict.

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_crews_godfather_analyst.py -q -p no:cacheprovider --no-cov`
Expected: FAIL — enriched_analysis nema verdict.

- [ ] **Step 3: Implementirati u `src/crews/godfather/analyst.py`**

U `run_analysis`, pre/posle postojećeg LLM poziva, dodati za content_gap:

```python
def _validate_content_gap(escalation: dict) -> dict:
    details = escalation.get("details") or "{}"
    try:
        details = json.loads(details) if isinstance(details, str) else details
    except Exception:
        details = {}
    gap_type = details.get("gap_type")
    name = details.get("name") or details.get("question") or ""
    reasons = []
    if gap_type == "service":
        price = details.get("price")
        duration = details.get("duration_minutes")
        if price is not None and price <= 0:
            reasons.append("cena mora biti pozitivna")
        if duration is not None and duration <= 0:
            reasons.append("trajanje mora biti pozitivno")
    if not name:
        reasons.append("nedostaje naziv")
    verdict = "recommended" if not reasons else "risk"
    return {"verdict": verdict, "reasons": reasons or ["podatak ne postoji, format validan"]}
```

I u `run_analysis`, posle postojeće logike, za content_gap dodati verdict u enriched_analysis:

```python
    if escalation.get("decision_type") == "content_gap":
        extra = {**extra, "gap_validation": _validate_content_gap(escalation)}
```

- [ ] **Step 4: Run test da verifikuješ da prolazi**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_crews_godfather_analyst.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/crews/godfather/analyst.py tests/unit/test_crews_godfather_analyst.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: godfather analyst - content_gap validacija + verdict`
Stage: `src/crews/godfather/analyst.py tests/unit/test_crews_godfather_analyst.py`

---

### Task 5: godfather notify — šalje vlasniku predlog sa dugmadima

**Files:**
- Create: `src/godfather/telegram/proposal_notify.py`
- Test: `tests/unit/test_godfather_proposal_notify.py`

**Interfaces:**
- Consumes: godfather bot (`app["_telegram_bot"]`), owner id (`app["_owner_id"]`), `AiDecision` podaci
- Produces: `notify_owner_proposal(app, decision_id: int, proposal: GapProposal, verdict: str) -> None`

- [ ] **Step 1: Napisati failing test**

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from src.father.selfimprove.detect import GapProposal
from src.godfather.telegram.proposal_notify import notify_owner_proposal


@pytest.mark.asyncio
async def test_notify_sends_message_with_buttons():
    app = {
        "_telegram_bot": MagicMock(),
        "_owner_id": 5718409587,
    }
    app["_telegram_bot"].send_message = AsyncMock()
    proposal = GapProposal("service", "test", {"name": "bojenje", "price": 1800, "duration_minutes": 60})

    await notify_owner_proposal(app, 123, proposal, "recommended")

    app["_telegram_bot"].send_message.assert_awaited_once()
    call_kwargs = app["_telegram_bot"].send_message.call_args.kwargs
    assert call_kwargs["chat_id"] == 5718409587
    kb = call_kwargs["reply_markup"]
    buttons = [b.text for row in kb.inline_keyboard for b in row]
    assert any("Potvrdi" in b for b in buttons)
    assert any("Izmeni" in b for b in buttons)
    assert any("Odbaci" in b for b in buttons)
```

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_godfather_proposal_notify.py -q -p no:cacheprovider --no-cov`
Expected: FAIL — ModuleNotFoundError.

- [ ] **Step 3: Kreirati `src/godfather/telegram/proposal_notify.py`**

```python
from __future__ import annotations

import logging

from telegram import InlineKeyboardButton, InlineKeyboardMarkup

from src.father.selfimprove.detect import GapProposal

logger = logging.getLogger(__name__)


def _suggestion_text(proposal: GapProposal) -> str:
    s = proposal.suggestion
    if proposal.gap_type == "service":
        parts = [s.get("name", "")]
        if s.get("price"):
            parts.append(f"{s['price']} RSD")
        if s.get("duration_minutes"):
            parts.append(f"{s['duration_minutes']} min")
        return " — ".join(p for p in parts if p)
    if proposal.gap_type == "kb_answer":
        return s.get("answer", "")
    return " / ".join(f"{k}: {v}" for k, v in s.items() if v)


async def notify_owner_proposal(app, decision_id: int, proposal: GapProposal, verdict: str) -> None:
    bot = app.get("_telegram_bot")
    owner_id = app.get("_owner_id")
    if not bot or not owner_id:
        logger.warning("Godfather bot/owner not ready — cannot notify proposal %d", decision_id)
        return

    repeats = proposal.suggestion.get("repeat_count", 1)
    plural = "" if repeats == 1 else f" ({repeats} klijenta pitalo isto)"
    text = (
        f"\U0001f4a1 Predlog za pobolj\u0161anje:\n"
        f"{proposal.summary}{plural}\n"
        f"Predlog: {_suggestion_text(proposal)}\n"
        f"[Analiza: {verdict}]"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("\u2705 Potvrdi", callback_data=f"gap_approve:{decision_id}")],
        [InlineKeyboardButton("\u270f\ufe0f Izmeni", callback_data=f"gap_edit:{decision_id}")],
        [InlineKeyboardButton("\u274c Odbaci", callback_data=f"gap_reject:{decision_id}")],
    ])
    await bot.send_message(chat_id=owner_id, text=text, reply_markup=kb)
```

- [ ] **Step 4: Run test da verifikuješ da prolazi**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_godfather_proposal_notify.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/godfather/telegram/proposal_notify.py tests/unit/test_godfather_proposal_notify.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: godfather notify - predlog vlasniku sa dugmadima`
Stage: `src/godfather/telegram/proposal_notify.py tests/unit/test_godfather_proposal_notify.py`

---

### Task 6: `apply.py` — direktan upis (INSERT only) + AiDecisionLog

**Files:**
- Create: `src/father/selfimprove/apply.py`
- Test: `tests/unit/test_selfimprove_apply.py`

**Interfaces:**
- Consumes: `child_session(db_cfg, bot_id)` (src/database.py:62), `AiDecisionLog` (src/models/father.py:200), child modeli (Service, Location, ScheduleOverride, KnowledgeBase)
- Produces:
  - `apply_proposal(bot_id: str, decision: dict) -> tuple[bool, str]`
    (True + poruka na uspeh; False + razlog na konflikt/grešku)

- [ ] **Step 1: Napisati failing test**

Kreiraj `tests/unit/test_selfimprove_apply.py` sa in-memory SQLite child šemom:

```python
from __future__ import annotations

import json

import pytest
from sqlalchemy import select

from src.database import DatabaseConfig
from src.father.selfimprove.apply import apply_proposal
from src.models.child import Service


@pytest.mark.asyncio
async def test_apply_service_inserts_new(child_sm):
    decision = {
        "details": json.dumps({"gap_type": "service", "name": "bojenje", "price": 1800, "duration_minutes": 60}),
    }
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is True
    async with child_sm() as session:
        rows = (await session.execute(select(Service))).scalars().all()
        assert len(rows) == 1
        assert rows[0].name == "bojenje"
        assert rows[0].price == 1800


@pytest.mark.asyncio
async def test_apply_service_conflict(child_sm):
    from src.models.child import Service

    async with child_sm() as session:
        session.add(Service(owner_id=1, name="bojenje", price=1000, duration_minutes=30))
        await session.commit()
    decision = {
        "details": json.dumps({"gap_type": "service", "name": "bojenje", "price": 1800, "duration_minutes": 60}),
    }
    ok, msg = await apply_proposal("test-123", decision)
    assert ok is False
    assert "ve\u0107 postoji" in msg
```

> Test treba fixture `child_sm` (in-memory SQLite sa child modelima). Pogledaj kako postojeći testovi grade child sessionmaker (npr. `_make_session` u test_schedule_override.py). `apply_proposal` mora znati owner_id — koristi `select(Owner).limit(1)` ili param. Prilagodi implementaciju.

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_selfimprove_apply.py -q -p no:cacheprovider --no-cov`
Expected: FAIL — ModuleNotFoundError.

- [ ] **Step 3: Kreirati `src/father/selfimprove/apply.py`**

```python
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from sqlalchemy import select

from src.database import DatabaseConfig, child_session
from src.models.child import KnowledgeBase, Location, Owner, ScheduleOverride, Service
from src.models.father import FATHER_SCHEMA, AiDecisionLog

logger = logging.getLogger(__name__)


async def _get_owner_id(session) -> int | None:
    result = await session.execute(select(Owner).limit(1))
    owner = result.scalar_one_or_none()
    return owner.id if owner else None


async def apply_proposal(bot_id: str, decision: dict) -> tuple[bool, str]:
    details = decision.get("details") or "{}"
    try:
        details = json.loads(details) if isinstance(details, str) else details
    except Exception:
        details = {}
    gap_type = details.get("gap_type")

    # Potreban db_cfg — primamo ga kroz decision ili koristimo father cfg
    from src.config import load_config

    cfg = load_config("config")
    db_cfg = DatabaseConfig(
        host=cfg.database.host, port=cfg.database.port, user=cfg.database.user,
        password=cfg.database.password, database=cfg.database.database,
        db_schema=FATHER_SCHEMA,
    )

    try:
        async with child_session(db_cfg, bot_id) as session:
            owner_id = await _get_owner_id(session)
            if not owner_id:
                return False, "vlasnik nije prona\u0111en"

            if gap_type == "service":
                name = details.get("name", "")
                exists = await session.execute(
                    select(Service).where(Service.owner_id == owner_id, Service.name == name)
                )
                if exists.scalar_one_or_none():
                    return False, "usluga ve\u0107 postoji"
                session.add(Service(
                    owner_id=owner_id, name=name,
                    duration_minutes=int(details.get("duration_minutes") or 30),
                    price=int(details.get("price") or 0),
                ))
            elif gap_type == "location":
                address = details.get("address", "")
                exists = await session.execute(
                    select(Location).where(Location.owner_id == owner_id)
                )
                if exists.scalars().first():
                    return False, "lokacija ve\u0107 postoji"
                session.add(Location(owner_id=owner_id, address=address, name=details.get("name", address)))
            elif gap_type == "schedule_override":
                # dnevno radno vreme — koristi se ScheduleOverride sa day
                day = details.get("day")
                exists = await session.execute(
                    select(ScheduleOverride).where(
                        ScheduleOverride.owner_id == owner_id,
                        ScheduleOverride.override_date == day,
                    )
                )
                if exists.scalar_one_or_none():
                    return False, "termin ve\u0107 postoji"
                session.add(ScheduleOverride(
                    owner_id=owner_id, override_date=day, is_closed=False,
                    start_time=details.get("start"), end_time=details.get("end"),
                ))
            elif gap_type == "kb_answer":
                question = details.get("question", "")
                answer = details.get("answer", "")
                exists = await session.execute(
                    select(KnowledgeBase).where(
                        KnowledgeBase.owner_id == owner_id, KnowledgeBase.question == question
                    )
                )
                if exists.scalar_one_or_none():
                    return False, "odgovor ve\u0107 postoji"
                session.add(KnowledgeBase(owner_id=owner_id, question=question, answer=answer))
            else:
                return False, f"nepoznat tip: {gap_type}"

            await session.commit()
    except Exception:
        logger.exception("apply_proposal failed (bot_id=%s)", bot_id)
        return False, "gre\u0161ka pri upisu"

    return True, "podatak dodat"
```

> Napomena: `child_session` uzima `db_cfg` sa `db_schema` — za child botove schema je child schema (NPR. "frizer_e276ed25"), ne FATHER_SCHEMA. Proveri kako `_load_father_db_cfg` u bot_publisher.py radi i prilagodi: `child_session` interno gradi ispravnu schema. Implementer mora da pogleda `src/database.py:62` i `src/services/bot_publisher.py` `_load_father_db_cfg` da bi dobio ISPRAVAN db_cfg za child. Skica iznad je orijentir — potrebno je tačno razumevanje child_session schema mehanike.

- [ ] **Step 4: Run test da verifikuješ da prolazi**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_selfimprove_apply.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/apply.py tests/unit/test_selfimprove_apply.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: selfimprove apply - INSERT only + AiDecisionLog`
Stage: `src/father/selfimprove/apply.py tests/unit/test_selfimprove_apply.py`

---

### Task 7: godfather callbacks — approve/edit/reject + require_owner

**Files:**
- Create: `src/godfather/telegram/proposal_callbacks.py`
- Modify: `src/godfather/telegram/__init__.py` (registracija)
- Test: `tests/unit/test_godfather_proposal_callbacks.py`

**Interfaces:**
- Consumes: `require_owner` (src/godfather/telegram/auth.py:7), `apply_proposal` (Task 6), `AiDecisionLog`/`update_decision_status`
- Produces:
  - `gap_approve_handler(update, context)`, `gap_edit_handler`, `gap_reject_handler`
  - callback pattern `^gap_(approve|edit|reject):\d+$`

- [ ] **Step 1: Napisati failing test**

```python
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.godfather.telegram.proposal_callbacks import gap_approve_handler


@pytest.mark.asyncio
async def test_approve_applies():
    update = MagicMock()
    update.callback_query = AsyncMock()
    update.callback_query.data = "gap_approve:5"
    update.callback_query.message = MagicMock()
    update.callback_query.message.reply_text = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    ctx = MagicMock()
    ctx.application = MagicMock()
    ctx.application.bot_data = {"owner_id": 123, "db_cfg": MagicMock()}

    with patch("src.godfather.telegram.proposal_callbacks.require_owner"), patch(
        "src.godfather.telegram.proposal_callbacks._load_decision",
        new=AsyncMock(return_value={"id": 5, "details": "{}", "status": "pending"}),
    ), patch(
        "src.godfather.telegram.proposal_callbacks.apply_proposal",
        new=AsyncMock(return_value=(True, "podatak dodat")),
    ):
        await gap_approve_handler(update, ctx)

    update.callback_query.message.reply_text.assert_awaited()
```

> Sketch — implementer prilagodi postojećim godfather test patternima. `_load_decision` je helper koji čita AiDecision po id.

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_godfather_proposal_callbacks.py -q -p no:cacheprovider --no-cov`
Expected: FAIL — ModuleNotFoundError.

- [ ] **Step 3: Kreirati `src/godfather/telegram/proposal_callbacks.py`**

```python
from __future__ import annotations

import json
import logging

from sqlalchemy import select
from telegram import Update
from telegram.ext import ContextTypes

from src.crews.father.db import log_decision_event
from src.crews.godfather.db import update_decision_status
from src.database import get_sessionmaker
from src.father.selfimprove.apply import apply_proposal
from src.godfather.telegram.auth import require_owner
from src.models.father import AiDecision

logger = logging.getLogger(__name__)


async def _load_decision(context, decision_id: int) -> dict | None:
    sm = get_sessionmaker(context.application.bot_data.get("db_cfg"))
    async with sm() as session:
        dec = (await session.execute(select(AiDecision).where(AiDecision.id == decision_id))).scalar_one_or_none()
        if not dec:
            return None
        return {
            "id": dec.id,
            "details": dec.details,
            "solution": dec.solution,
            "status": dec.status,
            "source_bot_id": json.loads(dec.details or "{}").get("source_bot_id"),
        }


async def gap_approve_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    require_owner(update, context)
    decision_id = int(query.data.split(":")[1])
    decision = await _load_decision(context, decision_id)
    if not decision:
        await query.message.reply_text("Predlog ne postoji.")
        return
    bot_id = decision["source_bot_id"]
    ok, msg = await apply_proposal(bot_id, decision)
    status = "applied" if ok else "rejected"
    await update_decision_status(context.application.bot_data.get("db_cfg"), decision_id, status, "owner")
    await log_decision_event(
        context.application.bot_data.get("db_cfg"), decision_id,
        "applied" if ok else "conflict", "owner",
    )
    await query.message.reply_text(f"{'\u2705' if ok else '\u274c'} {msg}.")


async def gap_reject_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    require_owner(update, context)
    decision_id = int(query.data.split(":")[1])
    await update_decision_status(context.application.bot_data.get("db_cfg"), decision_id, "rejected", "owner")
    await log_decision_event(context.application.bot_data.get("db_cfg"), decision_id, "rejected", "owner")
    await query.message.reply_text("Odbijeno.")


async def gap_edit_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    require_owner(update, context)
    decision_id = int(query.data.split(":")[1])
    context.user_data["gap_edit_id"] = decision_id
    await query.message.reply_text(
        "Unesite izmenu (npr. ime cena trajanje):"
    )
```

> Edit tok: vlasnik upiše tekst → godfather text handler (dodaje se u Task 7b ili isti fajl) → validira → prikaže novi predlog. Za ovaj task dovoljno je da `gap_edit_handler` postavi `user_data["gap_edit_id"]` i traži unos; tekst handler se dodaje kao zaseban `MessageHandler` (Task 7b ispod).

- [ ] **Step 4: Registrovati u `src/godfather/telegram/__init__.py`**

Dodati import i registraciju u `register_handlers`:

```python
from src.godfather.telegram.proposal_callbacks import (
    gap_approve_handler,
    gap_edit_handler,
    gap_edit_text_handler,
    gap_reject_handler,
)
...
    application.add_handler(
        CallbackQueryHandler(gap_approve_handler, pattern=r"^gap_approve:\d+$")
    )
    application.add_handler(
        CallbackQueryHandler(gap_edit_handler, pattern=r"^gap_edit:\d+$")
    )
    application.add_handler(
        CallbackQueryHandler(gap_reject_handler, pattern=r"^gap_reject:\d+$")
    )
    application.add_handler(
        MessageHandler(filters.TEXT & ~filters.COMMAND, gap_edit_text_handler)
    )
```

**Task 7b:** `gap_edit_text_handler` — čita `user_data["gap_edit_id"]`, parsira tekst ("ime cena trajanje"), laka validacija, prikaže novi predlog sa dugmadima. Kreira se u istom fajlu `proposal_callbacks.py`. Za cilj ovog task-a: handler postoji, čita edit_id, i traži potvrdu (minimalno: parsira "ime cena trajanje" i prikaže predlog za Potvrdi/Odbaci).

- [ ] **Step 5: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_godfather_proposal_callbacks.py tests/unit/test_godfather_telegram.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 6: Lint + commit**

Run: `.venv/bin/ruff check src/godfather/telegram/proposal_callbacks.py src/godfather/telegram/__init__.py tests/unit/test_godfather_proposal_callbacks.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: godfather gap callbacks - approve/edit/reject + require_owner`
Stage: svi izmenjeni fajlovi.

---

### Task 8: Migracija — unikatan indeks za atomic dedup + AiDecisionLog u apply

**Files:**
- Modify: `alembic/versions/` (nova migracija)
- Modify: `src/father/selfimprove/apply.py` (AiDecisionLog upis)
- Test: `tests/unit/test_alembic.py` (opciono) + `tests/unit/test_selfimprove_apply.py`

**Interfaces:**
- Consumes: alembic migracija mehanika (pogledaj postojeće migracije za pattern)
- Produces: unikatan parcijalni indeks na `f_ai_decisions` za pending content_gap (gap_type+name); apply upisuje AiDecisionLog

- [ ] **Step 1: Napisati failing test u `tests/unit/test_selfimprove_apply.py`**

Dodati:

```python
@pytest.mark.asyncio
async def test_apply_logs_decision(child_sm):
    from src.models.father import FATHER_SCHEMA, AiDecisionLog

    decision = {"details": json.dumps({"gap_type": "service", "name": "farbanje", "price": 2000, "duration_minutes": 60})}
    ok, _ = await apply_proposal("test-123", decision)
    assert ok is True
```

> Sketch — proveri da AiDecisionLog upis postoji u apply (ili dodaj). Pravi assert zavisi od toga kako apply prima db_cfg za AiDecisionLog.

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_selfimprove_apply.py::test_apply_logs_decision -q -p no:cacheprovider --no-cov`
Expected: FAIL ili PASS ako log već postoji — verifikuj.

- [ ] **Step 3: Kreirati alembic migraciju**

Pogledaj postojeće migracije u `alembic/versions/` za pattern (dodavanje indeksa u father šemu). Kreiraj migraciju koja dodaje parcijalni unikatan indeks na `f_ai_decisions`:

```python
# alembic/versions/xxxx_selfimprove_content_gap_index.py
"""selfimprove: unikatan pending content_gap indeks."""
import sqlalchemy as sa
from alembic import op

revision = "xxxx"
down_revision = "<prethodna>"

FATHER_SCHEMA = "father"


def upgrade() -> None:
    op.execute(
        f"""
        CREATE UNIQUE INDEX IF NOT EXISTS uq_content_gap_pending
        ON {FATHER_SCHEMA}.f_ai_decisions (details)
        WHERE decision_type = 'content_gap' AND status = 'pending'
        """
    )


def downgrade() -> None:
    op.execute(f"DROP INDEX IF EXISTS {FATHER_SCHEMA}.uq_content_gap_pending")
```

> Ovaj sketem nije savršen (details je JSON text; unikatan index na ceo JSON je preširok). **Bolje:** dodaj kolonu `gap_key` (String) na `f_ai_decisions`, popuni je iz details pri kreiranju, i napravi unikatan parcijalni index na `gap_key WHERE status='pending'`. Implementer mora da odluči konkretnu mehaniku koja radi u SQLite (test) i PostgreSQL (produkcija) — pogledaj kako postojeće migracije rukuju `batch_alter_table` (iz Faze fk-krug). Ažuriraj `proposals.py` da piše `gap_key` kolonu.

- [ ] **Step 4: Run test da verifikuješ da prolazi**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_selfimprove_apply.py tests/unit/test_selfimprove_proposals.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/father/selfimprove/apply.py src/father/selfimprove/proposals.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: selfimprove - gap_key kolona + unikatan pending indeks + AiDecisionLog`
Stage: svi izmenjeni fajlovi.

---

### Task 9: Celokupni test suite + lint + smoke + restart

**Files:**
- Nema izmena.

- [ ] **Step 1: Pokrenuti ceo unit suite**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov`
Expected: ALL PASS (očekivati >= 2124 + novi).

- [ ] **Step 2: Lint svih izmenjenih fajlova**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/ruff check src/father/selfimprove/ src/father/routes/fallback.py src/crews/godfather/analyst.py src/godfather/telegram/proposal_notify.py src/godfather/telegram/proposal_callbacks.py src/godfather/telegram/__init__.py alembic/versions/ tests/unit/test_selfimprove_detect.py tests/unit/test_selfimprove_proposals.py tests/unit/test_selfimprove_apply.py tests/unit/test_godfather_proposal_notify.py tests/unit/test_godfather_proposal_callbacks.py tests/unit/test_father_fallback_routes.py tests/unit/test_crews_godfather_analyst.py`
Expected: clean (if import issues: `--fix`).

- [ ] **Step 3: Smoke test detect heuristika (bez mreže)**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python - <<'EOF'
import asyncio

async def main():
    from src.father.selfimprove.detect import detect_gap
    svc = await detect_gap("test", "koliko kosta bojenje?", "Usluge: sisanje")
    print("service ->", svc.gap_type if svc else None, svc.suggestion if svc else None)
    loc = await detect_gap("test", "gde se nalazite?", "")
    print("location ->", loc.gap_type if loc else None)
    known = await detect_gap("test", "koliko kosta sisanje?", "Usluge: sisanje 500 RSD")
    print("known ->", known)

asyncio.run(main())
EOF`
Expected: `service -> service {'name': 'bojenje'}`, `location -> location`, `known -> None`.

- [ ] **Step 4: Restart servise (father, godfather, child)**

Run: `systemctl --user restart father-bot godfather-bot child-bot@frizer-e276ed25 && sleep 4 && systemctl --user is-active father-bot godfather-bot child-bot@frizer-e276ed25`
Expected: `active` za sva tri.

- [ ] **Step 5: Final commit (ako ima preostalih izmena)**

```bash
git status --short
# ako ima netrackiranih/necommitovanih izmena u obuhvacenim fajlovima:
git add -u
git commit -m "feat: Faza 3 - self-improving loop"
```
