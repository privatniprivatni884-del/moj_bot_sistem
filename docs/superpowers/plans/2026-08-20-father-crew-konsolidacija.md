# F5-14 Father Crew Konsolidacija — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ukloniti stari `_crew_loop` pozadinski tok i 4 mrtva modula (`src/father/owner_crew.py`, `client_crew.py`, `scope_filter.py`, `crew_db.py`) zajedno sa 5 test fajlova, ostavljajući `ai_monitor_loop` kao jedini AI/insight tok — sa regresionim testom koji sprečava povratak starog toka.

**Architecture:** Čišćenje mrtvog/dupliranog koda bez nove arhitekture. `ai_monitor_loop` (`src/crews/father/monitor.py`) je kompletna zamena za `_crew_loop` i već je testiran (9+ testova). Stari tok trči paralelno svakih ~60s zovući Groq bez `FATHER_AI_ENABLED` kapije — uklanja se radi eliminacije nepotrebnog LLM troška.

**Tech Stack:** Python 3.12, aiohttp, asyncio, SQLAlchemy, pytest, ruff.

## Global Constraints

- Test komanda: `./.venv/bin/pytest tests/unit tests/scripts -p no:cacheprovider` (iz korena repoa).
- Ruff: `./.venv/bin/python -m ruff check <fajl>` — mora biti čist (0 grešaka).
- Komit konvencija: `refactor(father): ...` za brisanje starog toka, `feat(tests): ...` za regresioni test.
- NE menjati ponašanje `ai_monitor_loop`, godfather tok, `selfimprove`, ili `groq_client.py`.
- NE brisati `src/father/groq_client.py` ni `src/father/selfimprove/` — koriste ih aktivni tok i handleri.

---

### Task 1: Regresioni test — `_crew_loop` ne sme biti među background taskovima

**Files:**
- Modify: `tests/unit/test_father_engine.py` (dodati novu test metodu u postojeću klasu koja sadrži `test_background_tasks_start_and_stop`)
- Test: `tests/unit/test_father_engine.py::test_background_tasks_exclude_crew_loop`

**Interfaces:**
- Consumes: `create_app` iz `src.bot.father` (registruje `_start_background_tasks` on_startup handler).
- Produces: regresiona zaštita — skup imena bg task korutina mora biti tačno `{_check_silent_bots, supervisor_loop, monthly_report_loop, _feature_request_pull_loop, _godfather_forward_loop, ai_monitor_loop}` (BEZ `_crew_loop`).

- [ ] **Step 1: Napisati test koji puca**

Dodati u `tests/unit/test_father_engine.py`, u istu klasu kao `test_background_tasks_start_and_stop`:

```python
async def test_background_tasks_exclude_crew_loop(self):
    with (
        patch("src.bot.father.get_engine"),
        patch("src.bot.father._load_db_config"),
    ):
        from src.bot.father import create_app

        app = create_app()

        for handler in app.on_startup:
            if handler.__name__ == "_start_background_tasks":
                await handler(app)

        bg_tasks = app.get("_bg_tasks", [])
        task_names = {t.get_coro().__qualname__ for t in bg_tasks}

        assert "_crew_loop" not in task_names
        assert task_names == {
            "_check_silent_bots",
            "supervisor_loop",
            "monthly_report_loop",
            "_feature_request_pull_loop",
            "_godfather_forward_loop",
            "ai_monitor_loop",
        }

        for handler in app.on_cleanup:
            if handler.__name__ == "_stop_background_tasks":
                await handler(app)
```

- [ ] **Step 2: Pokrenuti test i uveriti se da puca**

Run: `./.venv/bin/pytest tests/unit/test_father_engine.py::TestFatherEngine::test_background_tasks_exclude_crew_loop -v`
(Prilagoditi ime klase imenu klase koja sadrži `test_background_tasks_start_and_stop`.)

Expected: FAIL — `task_names` sadrži `_crew_loop`, pa obe asercije pucaju.

- [ ] **Step 3: Commit regresioni test (pre brisanja koda)**

```bash
git add tests/unit/test_father_engine.py
git commit -m "feat(tests): regresioni test — _crew_loop ne sme biti medju background taskovima"
```

---

### Task 2: Ukloniti `_crew_loop` iz `src/bot/father.py`

**Files:**
- Modify: `src/bot/father.py`
- Test: `tests/unit/test_father_engine.py` (Task 1 test + `test_background_tasks_start_and_stop`)

**Interfaces:**
- Consumes: `_start_background_tasks` (nema parametra osim `app`).
- Produces: `_start_background_tasks` kreira tačno 6 taskova: `_check_silent_bots`, `supervisor_loop`, `monthly_report_loop`, `_feature_request_pull_loop`, `_godfather_forward_loop`, `ai_monitor_loop`.

- [ ] **Step 1: Ukloniti importe starih modula (linije 20-22)**

U `src/bot/father.py`, obrisati ove tri linije:

```python
from src.father.client_crew import ClientCrew
from src.father.crew_db import get_clients_with_changes, get_owners_with_changes
from src.father.owner_crew import OwnerCrew
```

- [ ] **Step 2: Ukloniti konstante (linije 36-37)**

```python
CYCLE_INTERVAL = 60  # crew loop check interval (seconds)
MAX_PER_CYCLE = 10  # max LLM calls per cycle
```

- [ ] **Step 3: Ukloniti `_crew_loop` funkciju (linije 169-206)**

Obrisati ceo blok od `async def _crew_loop(app: web.Application) -> None:` do kraja funkcije (zaključno sa `logger.exception("Crew loop failed")` i praznim linijama pre sledeće definicije).

- [ ] **Step 4: Ukloniti poziv u `_start_background_tasks` (linija 326)**

Obrisati liniju:

```python
    tasks.append(asyncio.create_task(_crew_loop(app)))
```

- [ ] **Step 5: Pokrenuti regresioni test — treba da prođe**

Run: `./.venv/bin/pytest tests/unit/test_father_engine.py::TestFatherEngine::test_background_tasks_exclude_crew_loop -v`
(Prilagoditi ime klase imenu klase koja sadrži `test_background_tasks_start_and_stop`.)

Expected: PASS. (Napomena: `test_background_tasks_start_and_stop` će i dalje FAIL jer očekuje 7 taskova — to se rešava u Task 3, ne brinuti se.)

- [ ] **Step 6: Commit brisanje**

```bash
git add src/bot/father.py
git commit -m "refactor(father): uklonjen stari _crew_loop iz background taskova"
```

---

### Task 3: Ažurirati `test_background_tasks_start_and_stop` (7 → 6)

**Files:**
- Modify: `tests/unit/test_father_engine.py`
- Test: `tests/unit/test_father_engine.py::test_background_tasks_start_and_stop`

**Interfaces:**
- Consumes: `_start_background_tasks` (kreira 6 taskova posle Task 2).
- Produces: test verifikuje tačan broj taskova (6).

- [ ] **Step 1: Ažurirati očekivani broj taskova**

U `tests/unit/test_father_engine.py`, u `test_background_tasks_start_and_stop`, zameniti:

```python
            assert len(bg_tasks) == 7
```

sa:

```python
            assert len(bg_tasks) == 6
```

- [ ] **Step 2: Pokrenuti test da prođe**

Run: `./.venv/bin/pytest tests/unit/test_father_engine.py -k "background_tasks" -v`
Expected: PASS (oba testa).

- [ ] **Step 3: Commit**

```bash
git add tests/unit/test_father_engine.py
git commit -m "refactor(tests): background task count 7 -> 6 nakon uklanjanja _crew_loop"
```

---

### Task 4: Obrisati stare module i njihove testove

**Files:**
- Delete: `src/father/owner_crew.py`, `src/father/client_crew.py`, `src/father/scope_filter.py`, `src/father/crew_db.py`
- Delete: `tests/unit/test_owner_crew.py`, `tests/unit/test_client_crew.py`, `tests/unit/test_scope_filter.py`, `tests/unit/test_crew_db.py`, `tests/unit/test_father_crew.py`

**Interfaces:**
- Consumes: ništa (svi korisnici uklonjeni u Task 2).
- Produces: čista `src/father/` koja zadržava samo `groq_client.py`, `selfimprove/`, `routes/`.

- [ ] **Step 1: Obrisati 4 modula**

```bash
git rm src/father/owner_crew.py src/father/client_crew.py src/father/scope_filter.py src/father/crew_db.py
```

- [ ] **Step 2: Obrisati 5 test fajlova**

```bash
git rm tests/unit/test_owner_crew.py tests/unit/test_client_crew.py tests/unit/test_scope_filter.py tests/unit/test_crew_db.py tests/unit/test_father_crew.py
```

- [ ] **Step 3: Proveriti da nema preostalih referenci na uklonjene module**

Run: `grep -rn "src.father.owner_crew\|src.father.client_crew\|src.father.scope_filter\|src.father.crew_db" src/ tests/ --include="*.py"`
Expected: prazan izlaz (bez pogodaka).

- [ ] **Step 4: Commit brisanja**

```bash
git commit -m "refactor(father): uklonjeni mrtvi crew moduli (owner_crew, client_crew, scope_filter, crew_db) i njihovi testovi"
```

---

### Task 5: Verifikacija cele suite + lint

**Files:**
- (nema izmena — samo verifikacija)

**Interfaces:**
- Consumes: sve iz Task 1-4.
- Produces: potvrda da je čitav sistem zelen.

- [ ] **Step 1: Pokrenuti celu test suite**

Run: `./.venv/bin/pytest tests/unit tests/scripts -p no:cacheprovider 2>&1 | tail -5`
Expected: `X passed, 7 skipped` gde je X ≈ 2317 − 40 + 1 = ~2278 (40 izbrisanih testova, 1 dodati regresioni). Bez FAIL.

- [ ] **Step 2: Ruff na izmenjenim fajlovima**

Run: `./.venv/bin/python -m ruff check src/bot/father.py tests/unit/test_father_engine.py`
Expected: `All checks passed!`

- [ ] **Step 3: Verifikovati da se `src.bot.father` uvozi bez greške**

Run: `./.venv/bin/python -c "import src.bot.father"` (iz korena repoa)
Expected: bez greške (importi Task 2 su ispravni; nema preostalih referenci na uklonjene module).

- [ ] **Step 4: House-rules quick check**

Run: `bash scripts/check_house_rules.sh --quick`
Expected: `PASS` na svim proverama (0 FAIL).

- [ ] **Step 5: git diff pregled**

Run: `git diff HEAD~5 --stat`
Expected: prikazuje uklonjene fajlove i izmene; potvrditi da su uklonjeni tačno navedeni fajlovi.

---

### Task 6: Ažurirati dokumentaciju i backlog

**Files:**
- Modify: `docs/superpowers/backlog.md`
- (design spec već postoji: `docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`)

**Interfaces:**
- Consumes: rezultat svih prethodnih taskova.
- Produces: backlog odražava stanje — F5-14 Završeno, B2 rezolucija.

- [ ] **Step 1: Ažurirati backlog — F5-14 Završeno**

U `docs/superpowers/backlog.md`, u tabelu otvorenih stavki na vrhu, ukloniti F5-14 iz liste otvorenih. U samu stavku F5-14 (u sekciji Faza E / stavke) dodati:

```
- **Status: Završeno (2026-08-20).** Commit: <commit-ref>. Stari `_crew_loop` uklonjen iz
  father background taskova; stari moduli (owner_crew, client_crew, scope_filter, crew_db) i
  5 test fajlova obrisani; regresioni test sprečava povratak. Design:
  `docs/superpowers/specs/2026-08-20-father-crew-konsolidacija-design.md`.
```

- [ ] **Step 2: Ažurirati B2 stavku**

U sekciji koja pominje B2 / stari `_crew_loop` (npr. napomena uz stavku 4 ili P3), zameniti tekst da je stari `_crew_loop` **uklonjen** (ne više "čeka odluku vlasnika") — `ai_monitor_loop` je jedini tok.

- [ ] **Step 3: Commit dokumentacije**

```bash
git add docs/superpowers/backlog.md
git commit -m "docs(backlog): F5-14 Zavrseno — father crew konsolidacija, B2 rezolucija"
```