# Bot stabilnost — fix-ovi 2026-08-07 — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Popraviti tri bug-a otkrivena praćenjem botova 2026-08-07: godfather weekly review (SQL tip greška), father sync LLM klijent koji zamrzava HTTP server, i child DNS/ops problemi.

**Architecture:** Tri nezavisna taska (B1/B2/B3) — mogu se raditi paralelno, ne dele zajedničko stanje. B1 je čist bug fix (datetime umesto strftime). B2 prebacuje `FakeLLM` sa sync `Groq` na `AsyncGroq` i await-uje pozive (root cause: sync klijent u async event loop-u). B3 je ops (DNS, duplikati, log rotacija) — nema izmene koda.

**Tech Stack:** Python 3.11+, python-telegram-bot, SQLAlchemy 2.0 asyncio, asyncpg, groq (AsyncGroq), pytest.

## Global Constraints

- `src/*.py` ne sme preći 400 linija (provera u `scripts/check_house_rules.sh`).
- `ruff check src/ tests/` čisto pre commit-a; line-length 100.
- Bez komentara u kodu osim ako se traže; bez emoji-ja.
- Korisnički vidljive poruke: srpski.
- TDD: test se piše pre implementacije.
- Ceo suite zelen pre commit-a: `.venv/bin/python -m pytest -q` (coverage ≥ 90, `--cov-fail-under=90`).
- Nema promena šeme baze; nema brisanja podataka; nema dep upgrade-a.
- Commit message stil: konvencija postojećeg repositija (kratke imperative poruke).

---

## Task 1: B1 — Godfather weekly review SQL tip greška

**Files:**
- Modify: `src/crews/godfather/db.py:78-100` (`has_weekly_review_run_this_week`, `get_decisions_for_weekly_review`)
- Test: `tests/unit/test_crews_godfather_db.py`

**Interfaces:**
- Consumes: `datetime`, `timezone` (već importovani na vrhu `src/crews/godfather/db.py`)
- Produces: iste funkcije sa istim potpisima — `has_weekly_review_run_this_week(db_cfg) -> bool`, `get_decisions_for_weekly_review(db_cfg) -> list[dict]`

**Root cause:** `datetime.now(timezone.utc).strftime("%Y-%m-%d 00:00:00+00")` vraća string pa SQLAlchemy binduje parametar kao `$2::VARCHAR`. Kolona `created_at` je `DateTime(timezone=True)` (`src/models/base.py:12`). PostgreSQL nema operator `timestamptz >= varchar` → `UndefinedFunctionError`/`ProgrammingError`. Isti bug na liniji 95.

- [ ] **Step 1: Napiši failing test**

Dodati u `tests/unit/test_crews_godfather_db.py`:

```python
import datetime
from unittest.mock import AsyncMock, MagicMock, patch

from src.crews.godfather.db import has_weekly_review_run_this_week


@pytest.mark.asyncio
async def test_weekly_review_uses_datetime_not_string():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    result_mock = MagicMock()
    result_mock.scalar_one_or_none.return_value = None
    session.execute.return_value = result_mock
    sm = MagicMock(return_value=session)

    with (
        patch("src.crews.godfather.db.get_sessionmaker", return_value=sm),
        patch("src.crews.godfather.db.datetime", spec=datetime.datetime) as mock_dt,
    ):
        mock_dt.now.return_value.replace.return_value = datetime.datetime(
            2026, 8, 7, 0, 0, tzinfo=datetime.timezone.utc
        )
        result = await has_weekly_review_run_this_week(db_cfg)

    assert result is False
    assert mock_dt.now.return_value.strftime.call_count == 0
    assert mock_dt.now.return_value.replace.call_count >= 1
```

- [ ] **Step 2: Pokreni test i potvrdi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_godfather_db.py::test_weekly_review_uses_datetime_not_string -v`
Expected: FAIL (trenutni kod poziva `strftime`, ne `replace`).

- [ ] **Step 3: Implementiraj fix**

U `src/crews/godfather/db.py`, zameniti obe `strftime` upotrebe datetime objekatom:

```python
async def has_weekly_review_run_this_week(db_cfg: DatabaseConfig) -> bool:
    from src.models.father import AiDecisionLog

    week_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecisionLog)
            .where(
                AiDecisionLog.event_type == "weekly_review",
                AiDecisionLog.created_at >= week_start,
            )
            .limit(1)
        )
        return result.scalar_one_or_none() is not None


async def get_decisions_for_weekly_review(db_cfg: DatabaseConfig) -> list[dict]:
    week_start = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(AiDecision)
            .where(AiDecision.created_at >= week_start)
            .order_by(AiDecision.created_at.desc())
            .limit(100)
        )
        items = result.scalars().all()
    return [
        {
            "id": d.id,
            "decision_type": d.decision_type,
            "status": d.status,
            "summary": d.summary,
            "reviewed_by": d.reviewed_by,
            "created_at": d.created_at.isoformat() if d.created_at else None,
        }
        for d in items
    ]
```

- [ ] **Step 4: Pokreni testove i potvrdi da prolaze**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_godfather_db.py -v`
Expected: PASS (svi testovi u fajlu).

- [ ] **Step 5: Pokreni ceo suite**

Run: `.venv/bin/python -m pytest -q`
Expected: svi zeleni, coverage ≥ 90.

- [ ] **Step 6: Ruff**

Run: `.venv/bin/ruff check src/crews/godfather/db.py tests/unit/test_crews_godfather_db.py`
Expected: čisto.

- [ ] **Step 7: Commit**

```bash
git add src/crews/godfather/db.py tests/unit/test_crews_godfather_db.py
git commit -m "fix: godfather weekly review prosledjuje datetime umesto stringa"
```

---

## Task 2: B2 — Father LLM: sync Groq → AsyncGroq (zamrzavanje HTTP servera)

**Files:**
- Modify: `src/crews/father/config.py:16-35` (`FakeLLM.generate` → `async`)
- Modify: `src/crews/father/owner_crew.py:33` (`raw = _llm.generate(prompt)` → `await`)
- Modify: `src/crews/father/client_crew.py:33` (isto)
- Modify: `src/crews/godfather/analyst.py`, `src/crews/godfather/strategist_crew.py`, `src/crews/godfather/grand_grandfather.py` (svi `llm.generate(...)` pozivi → `await`)
- Test: `tests/unit/test_crews_father_config.py`, `tests/unit/test_crews_client.py`, `tests/unit/test_owner_crew.py`, `tests/unit/test_crews_analyst.py`, `tests/unit/test_crews_strategist.py`, `tests/unit/test_crews_grand_grandfather.py`

**Interfaces:**
- Consumes: `AsyncGroq` iz `groq` paketa (već u zavisnostima, koristi se u `src/father/groq_client.py:6`); `os.environ["GROQ_API_KEY"]`
- Produces: `FakeLLM.generate(prompt: str) -> Awaitable[str]` (async metoda), `llm.last_usage` atribut sa `prompt_tokens`/`completion_tokens`

**Root cause:** `FakeLLM.generate` (config.py:22-29) koristi sync `Groq` klijent. `groq` sync klijent interno retry-uje sa `time.sleep(58)` na 429, što blokira aiohttp event loop ~1 min. Postojeći `AsyncGroq` u `src/father/groq_client.py` ne koristi se u novom `src/crews/father/` kodu.

- [ ] **Step 1: Napiši failing test**

U `tests/unit/test_crews_father_config.py` zameniti `test_fake_llm_stores_last_usage`:

```python
@pytest.mark.asyncio
async def test_fake_llm_stores_last_usage():
    mock_usage = MagicMock()
    mock_usage.prompt_tokens = 50
    mock_usage.completion_tokens = 30
    mock_completion = MagicMock()
    mock_completion.choices[0].message.content = '{"ok": true}'
    mock_completion.usage = mock_usage

    with patch("groq.AsyncGroq") as mock_groq:
        mock_client = mock_groq.return_value
        mock_client.chat.completions.create = AsyncMock(return_value=mock_completion)
        llm = father_get_llm()
        result = await llm.generate("test prompt")

    assert result == '{"ok": true}'
    assert llm.last_usage is not None
    assert llm.last_usage.prompt_tokens == 50
    assert llm.last_usage.completion_tokens == 30
```

- [ ] **Step 2: Pokreni test i potvrdi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_father_config.py -v`
Expected: FAIL (generate je sync; `await` na MagicMock rezultat ne radi, ili `groq.AsyncGroq` nije korišćen).

- [ ] **Step 3: Implementiraj fix — `src/crews/father/config.py`**

```python
from __future__ import annotations

import os
from typing import Awaitable


GROQ_MODEL_PRICING: dict[str, tuple[float, float]] = {
    "llama-3.3-70b-versatile": (0.59, 0.79),
    "llama-3.1-8b-instant": (0.05, 0.08),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    prices = GROQ_MODEL_PRICING.get(model, (0.59, 0.79))
    return (input_tokens * prices[0] + output_tokens * prices[1]) / 1_000_000


class FakeLLM:
    """Lightweight async LLM wrapper (no crewai package due to Python 3.14)."""

    def __init__(self, model: str, api_key: str | None = None):
        self.model = model
        self.api_key = api_key or ""
        self.last_usage = None

    async def generate(self, prompt: str) -> Awaitable[str]:
        from groq import AsyncGroq

        client = AsyncGroq(api_key=self.api_key or os.environ.get("GROQ_API_KEY", ""))
        completion = await client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": prompt}],
            response_format={"type": "json_object"},
        )
        self.last_usage = completion.usage
        return completion.choices[0].message.content or ""


def father_get_llm() -> FakeLLM:
    model = os.environ.get("FATHER_AI_MODEL", "llama-3.3-70b-versatile")
    return FakeLLM(model=model)
```

- [ ] **Step 4: Ažuriraj pozivaoce na `await`**

`src/crews/father/owner_crew.py:33`:
```python
raw = await _llm.generate(prompt)
```
`src/crews/father/client_crew.py:33`:
```python
raw = await _llm.generate(prompt)
```

Pronaći i promeniti sve ostale `llm.generate(...)` pozive u `src/crews/godfather/` (analyst.py, strategist_crew.py, grand_grandfather.py):
```bash
grep -rn "\.generate(" src/crews/ | grep -v __pycache__
```
Svaki `raw = llm.generate(prompt)` → `raw = await llm.generate(prompt)`. Kontekst mora biti `async` funkcija — svi pozivaoci su async (`analyze_escalation`, `run_weekly_review`, itd.).

- [ ] **Step 5: Ažuriraj testove koji mock-uju `.generate`**

Postojeći testovi koriste `mock_llm = MagicMock()` i `mock_llm.generate.return_value = "..."`. Zameniti na:

```python
mock_llm = MagicMock()
mock_llm.generate = AsyncMock(return_value='{"action": "nothing", "message": "Sve OK", "client_name": "Marko", "severity": "info"}')
```

Primeniti na:
- `tests/unit/test_crews_client.py` (2 testa)
- `tests/unit/test_owner_crew.py`
- `tests/unit/test_crews_analyst.py` (4 testa)
- `tests/unit/test_crews_strategist.py` (5 testova)
- `tests/unit/test_crews_grand_grandfather.py`

Za testove sa `side_effect = Exception("LLM down")` koristiti `mock_llm.generate = AsyncMock(side_effect=Exception("LLM down"))`.

- [ ] **Step 6: Pokreni pogođene testove**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_father_config.py tests/unit/test_crews_client.py tests/unit/test_owner_crew.py tests/unit/test_crews_analyst.py tests/unit/test_crews_strategist.py tests/unit/test_crews_grand_grandfather.py -v`
Expected: PASS.

- [ ] **Step 7: Pokreni ceo suite**

Run: `.venv/bin/python -m pytest -q`
Expected: svi zeleni, coverage ≥ 90.

- [ ] **Step 8: Ruff**

Run: `.venv/bin/ruff check src/crews/ tests/unit/`
Expected: čisto.

- [ ] **Step 9: Commit**

```bash
git add src/crews/father/config.py src/crews/father/owner_crew.py src/crews/father/client_crew.py src/crews/godfather/ tests/unit/
git commit -m "fix: father/godfather LLM prebacen na AsyncGroq (bez zamrzavanja servera)"
```

---

## Task 3: B3 — Child DNS flaping + duplikati (ops)

**Files:** nema izmene koda — verifikacija i ops.

**Root cause:** sistemski DNS flapiovao (`Temporary failure in name resolution`, 16×), child bot je u više navrata izgubio konekciju ka `api.telegram.org`. Father smatra child "tihim" jer daily report ne stiže. 2× `Conflict` ukazuje na moguću duplu instancu bota ranije.

- [ ] **Step 1: Proveri sistemski DNS**

Run: `cat /etc/resolv.conf`, `systemctl status systemd-resolved --no-pager 2>&1 | head -20`, `nslookup api.telegram.org`
Cilj: utvrditi da li je resolver stabilan (retest sa `getent hosts api.telegram.org` nekoliko puta).

- [ ] **Step 2: Uveri se da je samo jedan process po tokenu**

Run: `pgrep -fa "src.bot.child"; pgrep -fa "src.bot" | grep -v grep`
Cilj: tačno jedan process za `frizer-e276ed25`. Ako ih je više, zabeležiti PID-ove i predložiti gašenje starijih (nije automatski ubijati bez odobrenja vlasnika).

- [ ] **Step 3: Potvrdi da daily report ponovo stiže**

Run: prati `/tmp/bot_child.log` i `/tmp/bot_father.log`:
```bash
tail -f /tmp/bot_child.log
```
Cilj: dočekati sledeći daily report (scheduled 22:00 lokalno) i potvrditi da father više ne javlja `Silent bot`. Ako se pojave nove `ConnectError` linije, uzrok je i dalje DNS — dokumentovati.

- [ ] **Step 4: Restart child bota (čist start)**

```bash
kill <child-pid>
cd /home/dju/ai-workspace/development/moj_bot_sistem
nohup .venv/bin/python -c "from src.bot.child import main; main('frizer-e276ed25')" >> /tmp/bot_child.log 2>&1 &
```
Cilj: svež long-poll; potom `pgrep -fa "src.bot.child"` da je tačno jedan.

- [ ] **Step 5: Dokumentuj nalaze u backlog**

Dodati u `docs/superpowers/backlog.md` (B3 sekcija) status: DNS potvrđen/još flapiuje, broj aktivnih procesa, da li daily report stiže.

- [ ] **Step 6: Commit (ako je dokumentovano u backlog.md)**

```bash
git add docs/superpowers/backlog.md
git commit -m "docs: ops nalazi za child bot DNS"
```

---

## Task 4: Log rotacija za /tmp/bot_*.log

**Files:**
- Create: `/home/dju/.config/systemd/user/logrotate-bots.service` (opciono) ili dokumentovati ručni pristup
- Modify: `docs/superpowers/backlog.md` (napomena o rotaciji)

**Root cause:** `/tmp/bot_*.log` se ne rotira. Stari `bot-2026-08-04_07-15-14_24182.log` je 1.3 GB sa 5.2M error linija (iz ranije inkarnacije pre fiksa B2). Trka diska i otežano čitanje logova.

- [ ] **Step 1: Obriši gigantski stari log**

```bash
rm /home/dju/ai-workspace/development/opencode-telegram-bot/logs/bot-2026-08-04_07-15-14_24182.log
```
**Napomena:** traži odobrenje vlasnika pre brisanja (AGENTS.md: brisanje podataka zahteva odobrenje).

- [ ] **Step 2: Dokumentuj preporuku za rotaciju**

Dodati u `docs/superpowers/backlog.md` napomenu: koristiti `logrotate` ili restart skripte da se `/tmp/bot_*.log` rotiraju (npr. dnevno, zadrži 7). Zaseban plan ako se uradi.

---

## Self-Review

**1. Spec coverage:**
- B1 godfather SQL → Task 1 ✅
- B2 father sync→async → Task 2 ✅
- B3 child DNS/duplikati → Task 3 ✅
- Log rotacija (sporedno otkriveno) → Task 4 ✅

**2. Placeholder scan:** Nema TBD/TODO; svaki korak ima konkretan kod ili komandu. Step 4 u Tasku 3 koristi `grep` za pronalaženje poziva — ovo je namerno jer broj fajlova u `src/crews/godfather/` treba potvrditi u momentu izvršavanja, ali svi poznati pozivaoci su eksplicitno navedeni u Tasku 2 Files.

**3. Type consistency:** `FakeLLM.generate` u Tasku 2 postaje `async` — svi pozivaoci i mock-ovi u testovima se ažuriraju zajedno. `has_weekly_review_run_this_week` i `get_decisions_for_weekly_review` zadržavaju iste potpise.
