# Heuristički monitor loop sa rezervisanim LLM-om — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Zameniti LLM pozive u `ai_monitor_loop` determinističkim heuristikama, uz config flag `FATHER_AI_ENABLED` koji rezerviše LLM putanju za budućnost, i popraviti Telegram token bug.

**Architecture:** Novi modul `src/crews/father/rules.py` sa čistim heurističkim funkcijama. `monitor.py` grana po `FATHER_AI_ENABLED` (default `false` → heuristika). Novo `src/services/telegram_sender.py` za slanje poruka sa decrypt-ovanim tokenom; `monthly_report.py` se prepravlja da koristi taj modul (bugfix). DB dobija `get_upcoming_appointments` i `save_insight_dedupe`.

**Tech Stack:** Python 3.11+, SQLAlchemy 2.0 asyncio, asyncpg, aiohttp, pytest.

## Global Constraints

- `src/*.py` ne sme preći 400 linija (provera u `scripts/check_house_rules.sh`).
- `ruff check src/ tests/` čisto pre commit-a; line-length 100.
- Bez komentara u kodu osim ako se traže; bez emoji-ja.
- Korisnički vidljive poruke: srpski.
- TDD: test se piše pre implementacije.
- Ceo suite zelen pre commit-a: `.venv/bin/python -m pytest -q` (coverage ≥ 90).
- Nema promena šeme baze osim onoga što već postoji; nema dep upgrade-a.
- Commit stil: postojeća konvencija (kratke imperative poruke, pre-commit hook radi).

---

## Task 1: `rules.py` — heurističke funkcije

**Files:**
- Create: `src/crews/father/rules.py`
- Test: `tests/unit/test_crews_rules.py`

**Interfaces:**
- Consumes: `get_owner_data` rezultat (`business_name`, `service_count`, `employee_count`, `bot_id`, `timezone`), `get_client_candidates` rezultat (`client_name`, `cancellations`, `no_shows`), `get_upcoming_appointments` rezultat (`today`, `tomorrow`)
- Produces:
  - `evaluate_client_risk(cancellations: int, no_shows: int) -> tuple[str, str]` → `(action, severity)`; `action` ∈ {`alert_client`, `suggest_reminder`, `escalate`, `nothing`}
  - `check_client_rules(client: dict) -> list[dict]` → list od `{action, severity, message, client_name}`
  - `check_owner_rules(owner: dict) -> list[dict]` → list od `{action, severity, message}`
  - `check_booking_level(upcoming: dict) -> list[dict]` → list od `{action, severity, message}`
  - `build_owner_message(business_name: str) -> str` — koristi se u porukama

- [ ] **Step 1: Napiši failing test**

```python
from src.crews.father.rules import (
    build_owner_message,
    check_booking_level,
    check_client_rules,
    check_owner_rules,
    evaluate_client_risk,
)


def test_evaluate_client_risk_thresholds():
    assert evaluate_client_risk(3, 0) == ("alert_client", "warning")
    assert evaluate_client_risk(2, 2) == ("suggest_reminder", "warning")
    assert evaluate_client_risk(5, 0) == ("escalate", "critical")
    assert evaluate_client_risk(0, 4) == ("escalate", "critical")
    assert evaluate_client_risk(0, 0) == ("nothing", "info")


def test_check_client_rules_ok():
    result = check_client_rules(
        {"client_name": "Marko", "cancellations": 0, "no_shows": 0}
    )
    assert result == []


def test_check_client_rules_alert():
    result = check_client_rules(
        {"client_name": "Marko", "cancellations": 3, "no_shows": 0}
    )
    assert len(result) == 1
    assert result[0]["action"] == "alert_client"
    assert result[0]["client_name"] == "Marko"


def test_check_owner_rules_complete():
    result = check_owner_rules(
        {"business_name": "Salon", "service_count": 3, "employee_count": 2}
    )
    assert result == []


def test_check_owner_rules_incomplete():
    result = check_owner_rules(
        {"business_name": "", "service_count": 0, "employee_count": 0}
    )
    assert len(result) >= 3


def test_check_booking_level_today_only():
    result = check_booking_level({"today": 0, "tomorrow": 2})
    assert len(result) == 1
    assert result[0]["severity"] == "warning"
    assert "danas" in result[0]["message"]


def test_build_owner_message():
    assert "Salon" in build_owner_message("Salon")
```

- [ ] **Step 2: Pokreni test i potvrdi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_rules.py -v --no-cov`
Expected: FAIL (modul `src.crews.father.rules` ne postoji).

- [ ] **Step 3: Implementiraj `src/crews/father/rules.py`**

```python
from __future__ import annotations


def evaluate_client_risk(cancellations: int, no_shows: int) -> tuple[str, str]:
    if cancellations >= 5 or no_shows >= 4:
        return "escalate", "critical"
    if cancellations >= 3:
        return "alert_client", "warning"
    if no_shows >= 2:
        return "suggest_reminder", "warning"
    return "nothing", "info"


def build_owner_message(business_name: str) -> str:
    name = business_name or "tvoj biznis"
    return f"Upozorenje za {name}:"


def check_client_rules(client: dict) -> list[dict]:
    action, severity = evaluate_client_risk(
        client.get("cancellations", 0), client.get("no_shows", 0)
    )
    if action == "nothing":
        return []
    messages = {
        "alert_client": "Klijent cesto otkazuje — razmotri razgovor.",
        "suggest_reminder": "Klijent cesto ne dolaazi — predlozi podsetnik.",
        "escalate": "Klijent ima ozbiljan obrazac otkazivanja — poslato dalje.",
    }
    return [
        {
            "action": action,
            "severity": severity,
            "message": messages[action],
            "client_name": client.get("client_name", ""),
        }
    ]


def check_owner_rules(owner: dict) -> list[dict]:
    results: list[dict] = []
    if owner.get("service_count", 0) == 0:
        results.append(
            {
                "action": "alert",
                "severity": "warning",
                "message": "Nemas usluga — dodaj ih preko menija.",
            }
        )
    if owner.get("employee_count", 0) == 0:
        results.append(
            {
                "action": "alert",
                "severity": "info",
                "message": "Nemas zaposlenih — dodaj zaposlene.",
            }
        )
    if not owner.get("business_name"):
        results.append(
            {
                "action": "alert",
                "severity": "info",
                "message": "Postavi ime biznisa u podesavanjima.",
            }
        )
    return results


def check_booking_level(upcoming: dict) -> list[dict]:
    results: list[dict] = []
    if upcoming.get("today", 0) == 0:
        results.append(
            {
                "action": "alert",
                "severity": "warning",
                "message": "Danas nemas nijedan termin.",
            }
        )
    if upcoming.get("tomorrow", 0) == 0:
        results.append(
            {
                "action": "alert",
                "severity": "info",
                "message": "Sutra nemas nijedan termin.",
            }
        )
    return results
```

- [ ] **Step 4: Pokreni test i potvrdi da prolazi**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_rules.py -v --no-cov`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/crews/father/rules.py tests/unit/test_crews_rules.py
git commit -m "feat: heuristic rules za father monitor loop"
```

---

## Task 2: `get_upcoming_appointments` + `save_insight_dedupe` u `db.py`

**Files:**
- Modify: `src/crews/father/db.py`
- Test: `tests/unit/test_father_engine.py` (ili novi `tests/unit/test_crews_father_db.py` — postojeći fajl proveri)

**Interfaces:**
- Consumes: `DatabaseConfig`, `get_sessionmaker`, schema `bot_id.replace("-", "_")`, tabela `appointments` (kolone `appointment_date`, `status`, `client_name`), `f_ai_insights` preko `AiInsight` modela
- Produces:
  - `get_upcoming_appointments(db_cfg, bot_id: str, days: int = 2) -> dict` → `{"today": int, "tomorrow": int}`
  - `save_insight_dedupe(db_cfg, bot_id: str, insight: MentorInsight | ClientInsight | dict) -> bool` → `True` ako je upisan novi red, `False` ako je samo osveženo

- [ ] **Step 1: Napiši failing test**

Dodati u test fajl (npr. `tests/unit/test_crews_father_db.py`):

```python
from datetime import date, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.father.db import get_upcoming_appointments, save_insight_dedupe


@pytest.mark.asyncio
async def test_get_upcoming_appointments_returns_counts():
    db_cfg = MagicMock()
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.all.return_value = [("today", 2), ("tomorrow", 3)]
    session.execute.return_value = session
    sm = MagicMock(return_value=session)

    with patch("src.crews.father.db.get_sessionmaker", return_value=sm):
        result = await get_upcoming_appointments(db_cfg, "frizer-e276ed25")

    assert result["today"] == 2
    assert result["tomorrow"] == 3


@pytest.mark.asyncio
async def test_get_upcoming_appointments_uses_timezone():
    db_cfg = MagicMock()
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.all.return_value = []
    session.execute.return_value = session
    sm = MagicMock(return_value=session)

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.now_aware", return_value=date.today()) as mock_now,
    ):
        await get_upcoming_appointments(db_cfg, "frizer-e276ed25", tz="Europe/Belgrade")

    mock_now.assert_called_once()
```

*(Napomena: ako `now_aware` koristi `date.today()`, uskladiti tip — u implementaciji koristiti `datetime` u vlasnikovoj zoni i `.date()`.)*

- [ ] **Step 2: Pokreni test i potvrdi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_father_db.py -v --no-cov`
Expected: FAIL (`get_upcoming_appointments` ne postoji).

- [ ] **Step 3: Implementiraj u `src/crews/father/db.py`**

Dodati funkcije (importi `date`, `timedelta`, `now_aware` — proveri postojeće):

```python
async def get_upcoming_appointments(
    db_cfg: DatabaseConfig, bot_id: str, days: int = 2, tz: str = "Europe/Belgrade"
) -> dict:
    from src.services.timezone import now_aware

    sm = get_sessionmaker(db_cfg)
    preparer = get_engine(db_cfg).dialect.identifier_preparer
    q = preparer.quote_schema(bot_id.replace("-", "_"))
    today = now_aware(tz).date()
    dates = [today + timedelta(days=i) for i in range(days)]
    async with sm() as session:
        result = await session.execute(
            sa_text(f"""
                SELECT a.appointment_date, COUNT(*)
                FROM {q}.appointments a
                WHERE a.status = 'confirmed'
                  AND a.appointment_date IN :dates
                GROUP BY a.appointment_date
            """).bindparams(dates=tuple(dates))
        )
        rows = dict(result.all())
    return {str(d): int(rows.get(d, 0)) for d in dates}
```

Za `save_insight_dedupe` (prilagoditi na postojeći `save_insight` u istom fajlu):

```python
async def save_insight_dedupe(
    db_cfg: DatabaseConfig,
    bot_id: str,
    insight: MentorInsight | ClientInsight,
) -> bool:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        existing = await session.execute(
            select(AiInsight).where(
                AiInsight.bot_id == bot_id,
                AiInsight.insight_type == insight.action,
                AiInsight.dismissed_at.is_(None),
            )
        )
        row = existing.scalar_one_or_none()
        if row:
            row.updated_at = datetime.now(timezone.utc)
            await session.commit()
            return False
        record = AiInsight(
            bot_id=bot_id,
            insight_type=insight.action,
            severity=insight.severity,
            title=insight.action,
            message=insight.message,
            action_required=insight.action not in ("nothing",),
        )
        session.add(record)
        await session.commit()
        return True
```

- [ ] **Step 4: Pokreni testove i potvrdi da prolaze**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_father_db.py -v --no-cov`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add src/crews/father/db.py tests/unit/test_crews_father_db.py
git commit -m "feat: get_upcoming_appointments i save_insight_dedupe"
```

---

## Task 3: `telegram_sender.py` + bugfix u `monthly_report.py`

**Files:**
- Create: `src/services/telegram_sender.py`
- Modify: `src/services/monthly_report.py` (koristi `send_telegram` sa decrypt-ovanim tokenom)
- Test: `tests/unit/test_telegram_sender.py`, `tests/unit/test_monthly_report.py`

**Interfaces:**
- Consumes: `src.security.decrypt_token`, `BotRegistry.token_encrypted` / `BotConfig.token`
- Produces:
  - `send_telegram(token: str, owner_id: int, text: str) -> bool`
  - `send_owner_alert(decrypted_token: str, owner_id: int, message: str) -> bool` — alias sa zaštitom
  - `recent_insight_sent(db_cfg, bot_id: str, insight_type: str, hours: int) -> bool` — anti-spam provera

- [ ] **Step 1: Napiši failing test**

```python
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.services.telegram_sender import recent_insight_sent, send_telegram


@pytest.mark.asyncio
async def test_send_telegram_posts_decrypted_token():
    with patch("aiohttp.ClientSession") as mock_session:
        resp = MagicMock()
        resp.status = 200
        resp.__aenter__.return_value = resp
        resp.__aexit__ = AsyncMock()
        mock_session.return_value.__aenter__.return_value.post = AsyncMock(
            return_value=resp
        )
        ok = await send_telegram("REAL_TOKEN", 123, "poruka")

    assert ok is True
    mock_session.return_value.__aenter__.return_value.post.assert_called_once()


@pytest.mark.asyncio
async def test_recent_insight_sent_true():
    db_cfg = MagicMock()
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.scalar_one_or_none.return_value = object()
    sm = MagicMock(return_value=session)

    with patch(
        "src.services.telegram_sender.get_sessionmaker", return_value=sm
    ):
        ok = await recent_insight_sent(db_cfg, "frizer-e276ed25", "alert", 6)

    assert ok is True
```

- [ ] **Step 2: Pokreni test i potvrdi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_telegram_sender.py -v --no-cov`
Expected: FAIL (modul ne postoji).

- [ ] **Step 3: Implementiraj `src/services/telegram_sender.py`**

```python
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from aiohttp import ClientSession
from sqlalchemy import select

from src.database import get_sessionmaker
from src.models.father import AiInsight

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org/bot"


async def send_telegram(token: str, owner_id: int, text: str) -> bool:
    url = f"{TELEGRAM_API}{token}/sendMessage"
    try:
        async with ClientSession() as cs:
            async with cs.post(
                url,
                json={"chat_id": owner_id, "text": text, "parse_mode": "Markdown"},
                timeout=10,
            ) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    logger.error("Telegram send failed: %s", body)
                    return False
                return True
    except Exception as exc:
        logger.exception("Telegram API error for owner %s: %s", owner_id, exc)
        return False


async def recent_insight_sent(
    db_cfg, bot_id: str, insight_type: str, hours: int
) -> bool:
    sm = get_sessionmaker(db_cfg)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    async with sm() as session:
        result = await session.execute(
            select(AiInsight.id)
            .where(
                AiInsight.bot_id == bot_id,
                AiInsight.insight_type == insight_type,
                AiInsight.created_at >= cutoff,
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None
```

- [ ] **Step 4: Bugfix u `monthly_report.py`**

Promeniti `generate_and_send_monthly` da koristi `send_telegram` sa decrypt-ovanim tokenom:

```python
from src.security import decrypt_token
from src.services.telegram_sender import send_telegram

# u generate_and_send_monthly:
ok = await send_telegram(
    decrypt_token(bot.token_encrypted), bot.owner_telegram_id, text
)
```

Ukloniti staru `_send_telegram` definiciju iz `monthly_report.py` (preuzeta je u `telegram_sender.py`). Ažurirati import `aiohttp` ako više nije korišćen.

- [ ] **Step 5: Pokreni pogođene testove**

Run: `.venv/bin/python -m pytest tests/unit/test_telegram_sender.py tests/unit/test_monthly_report.py -v --no-cov`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add src/services/telegram_sender.py src/services/monthly_report.py tests/unit/test_telegram_sender.py tests/unit/test_monthly_report.py
git commit -m "fix: telegram slanje koristi decrypt-ovan token; novo telegram_sender"
```

---

## Task 4: `monitor.py` — grananje na heuristiku/LLM

**Files:**
- Modify: `src/crews/father/monitor.py`
- Modify: `src/crews/father/config.py` (dodati `father_ai_enabled()` helper)
- Test: `tests/unit/test_crews_father_monitor.py`

**Interfaces:**
- Consumes: `father_ai_enabled() -> bool` (čita `FATHER_AI_ENABLED`), `rules.check_owner_rules`, `rules.check_client_rules`, `rules.check_booking_level`, `db.get_upcoming_appointments`, `db.save_insight_dedupe`, `telegram_sender.send_telegram`, `telegram_sender.recent_insight_sent`, `src.security.decrypt_token`, `EscalationManager`
- Produces: ponašanje `ai_monitor_loop` koje grana na osnovu flaga

- [ ] **Step 1: Napiši failing test**

Dodati u `tests/unit/test_crews_father_monitor.py`:

```python
from src.crews.father.config import father_ai_enabled


def test_father_ai_enabled_default_false():
    assert father_ai_enabled() is False


def test_father_ai_enabled_true_when_env_set(monkeypatch):
    monkeypatch.setenv("FATHER_AI_ENABLED", "true")
    assert father_ai_enabled() is True
```

*(Za loop grananje: test da kada je flag `false`, `analyze_owner` NIJE pozvan, a `check_owner_rules` JESTE.)*

- [ ] **Step 2: Pokreni test i potvrdi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_father_monitor.py::test_father_ai_enabled_default_false -v --no-cov`
Expected: FAIL (`father_ai_enabled` ne postoji).

- [ ] **Step 3: Implementiraj u `src/crews/father/config.py`**

```python
def father_ai_enabled() -> bool:
    return os.environ.get("FATHER_AI_ENABLED", "").lower() == "true"
```

- [ ] **Step 4: Izmeni `ai_monitor_loop` u `monitor.py`**

U petlji, za svakog bota, umesto direktnog poziva `analyze_owner`/`analyze_clients`:

```python
from src.crews.father.config import father_ai_enabled
from src.crews.father import rules
from src.crews.father.db import (
    get_bots_with_pending_events,
    get_client_candidates,
    get_owner_data,
    get_upcoming_appointments,
    mark_events_processed,
    save_insight_dedupe,
    should_analyze,
    update_analyzed_at,
)
from src.services.telegram_sender import recent_insight_sent, send_telegram
from src.security import decrypt_token

ANTI_SPAM_HOURS = {"warning": 6, "critical": 24, "info": 24}


async def _notify_owner(db_cfg, bot_id: str, result: dict) -> None:
    hours = ANTI_SPAM_HOURS.get(result.get("severity", "info"), 24)
    if await recent_insight_sent(db_cfg, bot_id, result["action"], hours):
        return
    owner = await get_owner_data(db_cfg, bot_id)
    if not owner or not owner.get("telegram_id"):
        return
    from src.models.father import BotRegistry
    from src.database import get_sessionmaker
    from sqlalchemy import select

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        bot = (
            await session.execute(
                select(BotRegistry).where(BotRegistry.bot_id == bot_id)
            )
        ).scalar_one_or_none()
    if not bot:
        return
    try:
        token = decrypt_token(bot.token_encrypted)
    except Exception:
        logger.exception("Token decrypt failed for %s", bot_id)
        return
    await send_telegram(token, owner["telegram_id"], result["message"])
```

U glavnoj petlji, grananje:

```python
use_llm = father_ai_enabled()

# ... za svakog bota:
if use_llm:
    # postojeća LLM putanja (analyze_owner / analyze_clients + save_insight)
    ...
else:
    owner = await get_owner_data(db_cfg, bot_id)
    if owner:
        for res in rules.check_owner_rules(owner):
            if res["action"] == "escalate":
                req = EscalationRequest(
                    source_bot_id=bot_id,
                    reason=res["message"],
                    severity=res["severity"],
                )
                await manager.push(db_cfg, req)
            else:
                insight = MentorInsight(action=res["action"], message=res["message"],
                                        severity=res["severity"])
                await save_insight_dedupe(db_cfg, bot_id, insight)
                await _notify_owner(db_cfg, bot_id, res)
    for client in (await get_client_candidates(db_cfg, bot_id))[:CLIENT_LIMIT_PER_BOT]:
        for res in rules.check_client_rules(client):
            insight = ClientInsight(action=res["action"], message=res["message"],
                                    client_name=res["client_name"], severity=res["severity"])
            await save_insight_dedupe(db_cfg, bot_id, insight)
    upcoming = await get_upcoming_appointments(db_cfg, bot_id)
    for res in rules.check_booking_level(upcoming):
        insight = MentorInsight(action=res["action"], message=res["message"],
                                severity=res["severity"])
        await save_insight_dedupe(db_cfg, bot_id, insight)
        await _notify_owner(db_cfg, bot_id, res)
```

Prilagoditi tačno postojećoj strukturi `monitor.py` (varijable `manager`, postojeći importi). Postojeći testovi `test_monitor_loop_runs_analysis`, `test_ai_monitor_loop_escalates_owner`, `test_ai_monitor_loop_saves_owner_insight` mock-uju LLM putanju — treba ih ažurirati da mock-uju i `father_ai_enabled` (return `False`) i heurističke funkcije.

- [ ] **Step 5: Ažuriraj postojeće monitor testove**

U `tests/unit/test_crews_father_monitor.py`, u svim `with patch(...)` blokovima dodati:

```python
patch("src.crews.father.monitor.father_ai_enabled", return_value=False),
```

a heurističke funkcije mock-ovati da vraćaju prazne liste (da loop završi). Za test `test_ai_monitor_loop_escalates_owner`, umesto LLM insight-a, mock-ovati `rules.check_owner_rules` da vrati escalat-resultat.

- [ ] **Step 6: Pokreni testove i potvrdi da prolaze**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_father_monitor.py tests/unit/test_crews_rules.py -v --no-cov`
Expected: PASS.

- [ ] **Step 7: Pokreni ceo suite**

Run: `.venv/bin/python -m pytest -q`
Expected: svi zeleni, coverage ≥ 90.

- [ ] **Step 8: Ruff**

Run: `.venv/bin/ruff check src/ tests/`
Expected: čisto.

- [ ] **Step 9: Commit**

```bash
git add src/crews/father/monitor.py src/crews/father/config.py tests/unit/test_crews_father_monitor.py
git commit -m "feat: father monitor loop grana na heuristiku (LLM rezervisan flagom)"
```

---

## Task 5: Docs i backlog

**Files:**
- Modify: `docs/superpowers/backlog.md` (označiti B2 i dodati status heuristike)
- Modify: `docs/superpowers/plans/2026-08-07-bot-stabilnost-fixovi.md` (ukoliko je relevantno)

- [ ] **Step 1: Ažuriraj backlog**

U `docs/superpowers/backlog.md`, u sekciji `B2`, dodati napomenu:

```markdown
- **Status:** LLM analiza rezervisana preko `FATHER_AI_ENABLED` (default `false`).
  Heurističke provere rade u međuvremenu (vidi design `2026-08-07-heuristic-monitor-loop-design.md`).
  Preostaje: odluka vlasnika o Groq tier-u/modelu kad se LLM ponovo uključi.
```

- [ ] **Step 2: Commit**

```bash
git add docs/superpowers/backlog.md
git commit -m "docs: status heuristike i LLM rezerve u backlogu"
```

---

## Self-Review

**1. Spec coverage:**
- rules.py sa 3 heuristike → Task 1 ✅
- get_upcoming_appointments (timezone) → Task 2 ✅
- save_insight_dedupe → Task 2 ✅
- telegram_sender + decrypt bugfix → Task 3 ✅
- anti-spam → Task 3 (recent_insight_sent) + Task 4 (usage) ✅
- monitor grananje po flagu → Task 4 ✅
- escalate kroz EscalationManager → Task 4 ✅
- config flag FATHER_AI_ENABLED → Task 4 ✅

**2. Placeholder scan:** Nema TBD/TODO. Neki SQL izrazi (bindparams za IN) su opisani — pri implementaciji prilagoditi sintaksi SQLAlchemy `sa_text` (možda `tuple(dates)` ili eksplicitna `IN` provera), što je deo normalnog TDD podešavanja. Sve funkcije imaju pune potpise u Interfaces blokovima.

**3. Type consistency:** `check_client_rules` vraća dict sa `client_name`; Task 4 koristi `res["client_name"]` konzistentno. `save_insight_dedupe` prima `MentorInsight | ClientInsight`; Task 4 kreira te instance pre poziva. `father_ai_enabled()` vraća bool i koristi se u Task 4. Anti-spam mapiranje `severity → hours` je na jednom mestu.
