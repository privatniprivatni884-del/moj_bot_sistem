# Faza 2: Tri-profila odgovori + sugestije — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Omogućiti da vlasnik, radnik i klijent **uvek** dobiju odgovor na slobodan tekst, u skladu sa svojom ulogom, uz sugestiju sledeće akcije. Father fallback čita ulogu i prilagođava system prompt; guidance ne šalje "Nisam razumeo"; child dobija centralni error handler.

**Architecture:** Child šalje `role` (owner/employee/client) u POST /api/fallback; father `_ask_llm` čita `role` i gradi system prompt po ulozi sa obaveznom sugestijom. `handle_guidance_text` prestaje da šalje "Nisam razumeo" (vraća False → poruka ide na fallback). Child `build_app` registruje `add_error_handler`.

**Tech Stack:** Python 3.12+, PTB 22.8, aiohttp (father), pytest

## Global Constraints

- Srpski jezik za sve user-facing poruke.
- Faze 1 (PTB shadowing), 2b (pomoć toggle) i 3 (self-improving) su VAN opsega ovog plana.
- Ne menja se registracija grupa iz Faze 1 (schedule -3, edit -2, wizard -1, guidance 0, fallback 1).
- `handle_fallback` ostaje u grupi 1; `_guidance_guard` ostaje u grupi 0.
- Postojeći testovi moraju ostati zeleni (trenutno 2093 passed / 6 skipped na main).
- ruff bez grešaka.
- `add_error_handler` loguje izuzetke, NE šalje korisniku.

---

### Task 1: `_sender_role` — dodati employee granu + ukloniti owner skip

**Files:**
- Modify: `src/handlers/fallback.py:21-37`
- Test: `tests/unit/test_fallback_handler.py`

**Interfaces:**
- Consumes: `resolve_role(update, context) -> str` (src/services/guidance.py:57, vraća "owner"/"employee"/"client"), `cfg.bot.owner_id`
- Produces: `_sender_role(user_id, owner_id) -> str` sada vraća "owner"|"employee"|"client" (prošireno), i `handle_fallback` više ne preskače owner-a.

- [ ] **Step 1: Napisati failing testove u `tests/unit/test_fallback_handler.py`**

Dodati test klasu (pogledaj postojeće testove u fajlu za obrasce `_make_context`, `_make_update`, mock `log_unmet_demand`):

```python
class TestSenderRole:
    async def test_owner(self):
        from src.handlers.fallback import _sender_role

        assert _sender_role(999, 999) == "owner"

    async def test_client(self):
        from src.handlers.fallback import _sender_role

        assert _sender_role(123, 999) == "client"


class TestOwnerNotSkipped:
    @patch("src.handlers.fallback.log_unmet_demand")
    async def test_owner_reaches_father(self, mock_log, mock_context):
        """Owner slobodan tekst MORA stici do father fallback-a (ne preskace se)."""
        from unittest.mock import AsyncMock, MagicMock

        from src.handlers.fallback import handle_fallback

        update = MagicMock()
        update.message = MagicMock()
        update.message.text = "kako da podesim raspored?"
        update.effective_user = MagicMock()
        update.effective_user.id = 999
        update.message.reply_text = AsyncMock()

        mock_context.bot_data = {"_bot_id": "config", "_sessionmaker": None}
        mock_context.bot_data["_owner_db_id"] = 1

        with patch("src.handlers.fallback.load_config") as mock_cfg, patch(
            "src.handlers.fallback.httpx.AsyncClient"
        ) as mock_client:
            mock_cfg.return_value.bot.owner_id = 999
            resp = MagicMock()
            resp.status_code = 200
            resp.json.return_value = {"type": "answer", "text": "Pomoc: /setup"}
            mock_client.return_value.__aenter__.return_value.post.return_value = resp
            await handle_fallback(update, mock_context)

        mock_client.return_value.__aenter__.return_value.post.assert_awaited_once()
        sent_json = mock_client.return_value.__aenter__.return_value.post.call_args.kwargs["json"]
        assert sent_json["role"] == "owner"
```

- [ ] **Step 2: Run testove da verifikuješ da fail-uju**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_fallback_handler.py::TestSenderRole tests/unit/test_fallback_handler.py::TestOwnerNotSkipped -q -p no:cacheprovider --no-cov`
Expected: FAIL — `_sender_role(999,999)` vrati "owner" (OK), ali `handle_fallback` za owner-a ne poziva father (early return na `if user.id == cfg.bot.owner_id: return`).

- [ ] **Step 3: Implementirati**

U `src/handlers/fallback.py`:

Zameniti `_sender_role` i ukloniti owner skip:

```python
def _sender_role(user_id: int, owner_id: int) -> str:
    return "owner" if user_id == owner_id else "client"
```
→ ovo ostaje isto na nivou sync funkcije. Employee detekcija se radi u `handle_fallback` (async, ima pristup bazi):

```python
async def _resolve_role(user_id: int, owner_id: int, sm) -> str:
    if user_id == owner_id:
        return "owner"
    if sm is None:
        return "client"
    try:
        from sqlalchemy import select

        from src.models.child import Employee

        async with sm() as session:
            result = await session.execute(
                select(Employee).where(
                    Employee.telegram_id == user_id, Employee.is_active
                )
            )
            if result.scalars().first():
                return "employee"
    except Exception:
        logger.exception("Failed to resolve employee role (user_id=%s)", user_id)
    return "client"
```

U `handle_fallback`, zameniti `if user.id == cfg.bot.owner_id: return` sa:

```python
    sm = context.bot_data.get("_sessionmaker")
    role = await _resolve_role(user.id, cfg.bot.owner_id, sm)
```

i promeniti `json={"role": _sender_role(user.id, cfg.bot.owner_id)}` u `json={"role": role}`.

- [ ] **Step 4: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_fallback_handler.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/handlers/fallback.py tests/unit/test_fallback_handler.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: fallback - role employee + owner vise nije preskocen`

Stage: `src/handlers/fallback.py tests/unit/test_fallback_handler.py`

---

### Task 2: Father `_ask_llm` — role-aware system prompt + sugestija

**Files:**
- Modify: `src/father/routes/fallback.py:147-168` (`_ask_llm`), `:180-215` (fallback_handler — proslediti role), `:259` (poziv `_ask_llm`)
- Test: `tests/unit/test_father_fallback_routes.py`

**Interfaces:**
- Consumes: `role` iz POST body-ja (child šalje), `data.get("role")`
- Produces: `_ask_llm(bot_id, text, context, role: str = "client") -> dict` — system prompt po ulozi, svaki odgovor završava sugestijom

- [ ] **Step 1: Napisati failing testove u `tests/unit/test_father_fallback_routes.py`**

Dodati (prati postojeći `_make_post_request` obrazac iz fajla):

```python
    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch(
        "src.father.routes.fallback.chat_completion",
        return_value='{"type": "answer", "text": "Pomoc za vlasnika: /setup"}',
    )
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_role_is_passed_to_llm(self, mock_sm, mock_chat, mock_budget, mock_cb):
        mock_session, sm = _mock_session_wiring()
        mock_sm.return_value = sm

        from src.father.routes.fallback import fallback_handler

        with (
            patch.dict("os.environ", {"BOT_MASTER_KEY": "valid-key"}),
            patch(
                "src.father.routes.fallback.child_session",
                return_value=_mock_child_session(mock_session),
            ),
        ):
            request = _make_post_request(
                b'{"bot_id": "test-123", "text": "kako da dodam uslugu?", "role": "owner"}'
            )
            resp = await fallback_handler(request)
        assert resp.status == 200
        assert "role" in mock_chat.call_args.args[1] or "role" in str(mock_chat.call_args)
        # system prompt mora sadrzati ulogu u sistem delu (prvi argument)
        system_prompt = mock_chat.call_args.args[0]
        assert "vlasnik" in system_prompt.lower() or "owner" in system_prompt.lower()


    @patch("src.father.routes.fallback._is_circuit_open", return_value=False)
    @patch("src.father.routes.fallback._daily_budget.remaining", return_value=10)
    @patch("src.father.routes.fallback.get_sessionmaker")
    async def test_prompt_requires_suggestion(self, mock_sm, mock_budget, mock_cb):
        """System prompt zahteva sugestiju u svakom odgovoru."""
        from src.father.routes.fallback import _ask_llm

        async def _run():
            return await _ask_llm("test-123", "pitanje", "kontekst", role="client")

        # patch chat_completion direktno
        with patch(
            "src.father.routes.fallback.chat_completion",
            return_value='{"type": "answer", "text": "Cena sisanja je 500 RSD"}',
        ) as mock_chat:
            result = await _run()

        system_prompt = mock_chat.call_args.args[0]
        assert "sugestij" in system_prompt or "sugestiju" in system_prompt or "sledeću akciju" in system_prompt
        assert result["text"]
```

- [ ] **Step 2: Run testove da verifikuješ da fail-uju**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_father_fallback_routes.py::TestFallbackHandler::test_role_is_passed_to_llm tests/unit/test_father_fallback_routes.py::TestFallbackHandler::test_prompt_requires_suggestion -q -p no:cacheprovider --no-cov`
(Prilagodi nazive klasa prema stvarnim — pogledaj postojeće nazive u fajlu.)
Expected: FAIL — `_ask_llm` nema `role` param, system prompt nema sugestiju.

- [ ] **Step 3: Implementirati**

Zameniti `_ask_llm` (src/father/routes/fallback.py:147):

```python
_ROLE_PROMPTS = {
    "owner": (
        "Ti si asistent za VLASNIKA malog biznisa koji koristi Telegram bot.\n"
        "Odgovori kratko i konkretno o podesavanjima, rasporedu, izvestajima, uslugama.\n"
        "Ako korisnik zeli da nesto podesi ili promeni, objasni kako (komanda ili korak)."
    ),
    "employee": (
        "Ti si asistent za RADNIKA (zaposlenog) koji koristi Telegram bot za svoj raspored i usluge.\n"
        "Odgovori o rasporedu, uslugama i terminima zaposlenog.\n"
        "Ako korisnik zeli da nesto uradi, objasni kako (komanda ili korak)."
    ),
    "client": (
        "Ti si asistent za KLIJENTA koji zeli da zakaze termin kod malog biznisa.\n"
        "Odgovori o cenama, uslugama, radnom vremenu i lokaciji koristeci tacne podatke.\n"
        "Ako klijent zeli da zakaze, objasni kako (meni ili komanda)."
    ),
}


async def _ask_llm(bot_id: str, text: str, context: str, role: str = "client") -> dict:
    role_section = _ROLE_PROMPTS.get(role, _ROLE_PROMPTS["client"])
    system_prompt = (
        "Ti si asistent za biznis chat bot. Odgovaras na SRPSKOM.\n"
        f"{role_section}\n"
        "Instrukcije:\n"
        "1. Ako je pitanje vezano za poslovanje (cene, usluge, radno vreme, lokacija) i podaci postoje -> odgovori tacnim podacima\n"
        "2. Ako je pitanje opste (datum, vreme, pozdrav) -> odgovori prirodno\n"
        "3. Ako ne znas odgovor -> vrati: 'Nemam te informacije, potrudicu se da ih za vas dobavim!'\n"
        "4. Ako je pitanje van domena -> 'To pitanje je van mog domena. Mozda vam mogu pomoci oko zakazivanja termina?'\n"
        "5. SVAKI odgovor mora da zavrsi SUGESTIJOM sledece akcije (npr. '/help', '/setup', 'zakazi preko menija', ili konkretan korak).\n"
        f"\nKontekst bota (bot_id: {bot_id}):\n{context}"
    )
    user_msg = (
        f'Korisnik pita: "{text}"\n\n'
        'Odgovori u JSON formatu: {"type": "answer"|"unknown"|"out_of_domain", "text": "odgovor sa sugestijom"}'
    )

    raw = await chat_completion(system_prompt, user_msg, temperature=0.3)
    try:
        result = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        result = {
            "type": "unknown",
            "text": "Nemam te informacije, potrudicu se da ih za vas dobavim!",
        }

    return result
```

U `fallback_handler`:
- Posle `bot_id = data.get("bot_id")` i `text = data.get("text", "")`, dodati:
  ```python
  role = data.get("role", "client")
  ```
- Poziv `_ask_llm(bot_id, text, context)` → `_ask_llm(bot_id, text, context, role=role)`

- [ ] **Step 4: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_father_fallback_routes.py -q -p no:cacheprovider --no-cov`
Expected: PASS (svi postojeći testovi + novi).

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/father/routes/fallback.py tests/unit/test_father_fallback_routes.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: father fallback - role-aware prompt + sugestija u svakom odgovoru`

Stage: `src/father/routes/fallback.py tests/unit/test_father_fallback_routes.py`

---

### Task 3: Guidance ne šalje "Nisam razumeo" (O2)

**Files:**
- Modify: `src/handlers/guidance.py:348-353`
- Test: `tests/unit/test_guidance.py` i `tests/unit/test_bot_child_main.py`

**Interfaces:**
- Consumes: `_ai_guidance(update, context) -> bool`
- Produces: `handle_guidance_text` vraća `False` kad AI ne odgovori (umesto slanja "Nisam razumeo" i vraćanja True) — poruka nastavlja na fallback.

- [ ] **Step 1: Napisati failing testove**

U `tests/unit/test_guidance.py` — pronađi postojeći test `test_reply_when_active_and_wizard_false` (line ~1153) i promeni očekivanje; dodaj novi:

```python
    @patch("src.handlers.guidance.is_guidance_active")
    @patch("src.handlers.guidance_owner.handle_wizard_input")
    @patch("src.handlers.guidance._ai_guidance")
    async def test_no_understand_returns_false_no_reply(
        self, mock_ai, mock_wizard, mock_active, mock_update, mock_context
    ):
        """Guidance ne razume -> vraca False, NE salje 'Nisam razumeo'."""
        mock_wizard.return_value = False
        mock_active.return_value = True
        mock_ai.return_value = False
        from src.handlers.guidance import handle_guidance_text

        result = await handle_guidance_text(mock_update, mock_context)
        assert result is False
        mock_update.message.reply_text.assert_not_called()
```

- [ ] **Step 2: Run test da verifikuješ da fail-uje**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_guidance.py::TestGuidanceTextHandler -q -p no:cacheprovider --no-cov`
Expected: FAIL — trenutno šalje "Nisam razumeo" i vraća True.

- [ ] **Step 3: Implementirati**

U `src/handlers/guidance.py`, zameniti poslednje grane `handle_guidance_text`:

```python
    if await _ai_guidance(update, context):
        return True

    return False
```

(ukloniti `await update.message.reply_text("Nisam razumeo...")` — poruka sada ide na fallback preko guard-a koji ne podiže stop)

- [ ] **Step 4: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_guidance.py tests/unit/test_bot_child_main.py -q -p no:cacheprovider --no-cov`
Expected: PASS (uključujući i stare testove koji su očekivali reply — njih ažurirati ako su preostali, pogledaj koje asertacije padaju).

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/handlers/guidance.py tests/unit/test_guidance.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: guidance ne salje 'Nisam razumeo' - poruka ide na fallback (O2)`

Stage: `src/handlers/guidance.py tests/unit/test_guidance.py`

---

### Task 4: `add_error_handler` na child (O3)

**Files:**
- Modify: `src/bot/child/main.py` (build_app)
- Create: `src/bot/child/error_handler.py`
- Test: `tests/unit/test_bot_child_main.py` ili novi `tests/unit/test_child_error_handler.py`

**Interfaces:**
- Produces: `error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None` — loguje `context.error` preko loggera, NE šalje korisniku.

- [ ] **Step 1: Napisati failing test**

Kreiraj `tests/unit/test_child_error_handler.py`:

```python
from __future__ import annotations

import logging

from telegram import Update
from telegram.ext import ContextTypes

from src.bot.child.error_handler import error_handler


def test_error_handler_logs_error():
    logger = logging.getLogger("src.bot.child.error_handler")
    records = []
    handler = logging.Handler()
    handler.emit = lambda record: records.append(record)
    logger.addHandler(handler)
    logger.setLevel(logging.ERROR)

    try:
        context = ContextTypes.DEFAULT_TYPE.get_instance()
        context.error = RuntimeError("boom")
        import asyncio

        asyncio.run(error_handler(Update(update_id=1), context))
    finally:
        logger.removeHandler(handler)

    assert records, "error_handler nije logovao gresku"


def test_build_app_registers_error_handler():
    from unittest.mock import MagicMock, patch

    from src.bot.child.main import build_app

    cfg = MagicMock()
    cfg.bot.token = "fake:token"
    cfg.bot.owner_id = 123
    cfg.bot.services = []
    cfg.bot.schedule = []
    cfg.bot.locations = {}
    cfg.database = MagicMock()

    with patch("src.bot.child.load_config", return_value=cfg):
        app = build_app("test")
    assert app.error_handlers, "build_app mora registrovati error handler"
```

- [ ] **Step 2: Run testove da verifikuješ da fail-uju**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_child_error_handler.py -q -p no:cacheprovider --no-cov`
Expected: FAIL — `src.bot.child.error_handler` ne postoji (ImportError).

- [ ] **Step 3: Implementirati**

Kreiraj `src/bot/child/error_handler.py`:

```python
from __future__ import annotations

import logging

from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error(
        "Unhandled update error: %s",
        context.error,
        exc_info=context.error if isinstance(context.error, Exception) else None,
    )
```

U `src/bot/child/main.py` build_app, posle `app.bot_data["_bot_id"] = bot_id` (linija ~82), dodati:

```python
    from src.bot.child.error_handler import error_handler

    app.add_error_handler(error_handler)
```

- [ ] **Step 4: Run testove da verifikuješ da prolaze**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_child_error_handler.py tests/unit/test_bot_child_main.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Lint + commit**

Run: `.venv/bin/ruff check src/bot/child/error_handler.py src/bot/child/main.py tests/unit/test_child_error_handler.py`
Commit: `bash -c 'export PATH="$PWD/.venv/bin:$PATH"; git commit ...'`
Message: `feat: child add_error_handler - loguje izuzetke (O3)`

Stage: `src/bot/child/error_handler.py src/bot/child/main.py tests/unit/test_child_error_handler.py`

---

### Task 5: Celokupni test suite + lint + smoke + restart

**Files:**
- Nema izmena.

- [ ] **Step 1: Pokrenuti ceo unit suite**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov`
Expected: ALL PASS (očekivati >= 2093 + novi).

- [ ] **Step 2: Lint svih izmenjenih fajlova**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/ruff check src/handlers/fallback.py src/father/routes/fallback.py src/handlers/guidance.py src/bot/child/main.py src/bot/child/error_handler.py tests/unit/test_fallback_handler.py tests/unit/test_father_fallback_routes.py tests/unit/test_guidance.py tests/unit/test_child_error_handler.py`
Expected: clean (if import issues: `--fix`).

- [ ] **Step 3: Smoke test child → father role propagacija**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && set -a && . ./.env && set +a && .venv/bin/python - <<'EOF'
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

async def main():
    from src.handlers.fallback import _resolve_role, handle_fallback

    cfg_mock = MagicMock()
    cfg_mock.bot.owner_id = 5718409587

    # owner
    print("owner ->", await _resolve_role(5718409587, 5718409587, None))
    # client (nema sm, nije owner)
    print("client ->", await _resolve_role(8956582932, 5718409587, None))

asyncio.run(main())
EOF`
Expected: `owner -> owner` i `client -> client`.

- [ ] **Step 4: Restart child + father servise**

Run: `systemctl --user restart child-bot@frizer-e276ed25 father-bot && sleep 3 && systemctl --user is-active child-bot@frizer-e276ed25 father-bot`
Expected: `active` za oba.

- [ ] **Step 5: Final commit (ako ima preostalih izmena)**

```bash
git status --short
# ako ima netrackiranih/necommitovanih izmena u obuhvacenim fajlovima:
git add -u
git commit -m "feat: Faza 2 - tri-profila odgovori + sugestije"
```
