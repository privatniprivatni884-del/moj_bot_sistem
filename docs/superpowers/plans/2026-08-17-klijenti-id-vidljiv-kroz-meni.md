# Klijenti — ID vidljiv kroz meni: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Vlasnik kroz meni može da sazna Telegram ID klijenta — `/moji_klijenti` i `/klijent_pretraga` ga prikazuju, a `/klijent` prihvata ime.

**Architecture:** Samo izmene u `src/handlers/client_commands.py` (3 komande) + prateće izmene testova u `tests/unit/test_client_commands.py`. Ništa se ne dira u modelima, rutama ni UI — komande se pozivaju kao i do sada.

**Tech Stack:** Python 3.12, python-telegram-bot (MessageHandler), SQLAlchemy 2 async (`select`/`ilike`), pytest (unittest.mock).

## Global Constraints

- TDD: test se piše prvo, pokaže da pada, pa minimalan kod, pa test prolazi.
- Ceo suite zelen pre commit-a: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov`
- Pokrivenost ≥ 90% (`--cov-fail-under=90` u `pyproject.toml`); nova funkcija ne sme da obori ukupnu.
- `ruff check src/ tests/` čisto. Fajl `src/*.py` ne sme preći 400 linija (ciljni fajl sada ima 217).
- Korisnički vidljive poruke: srpski. Bez komentara osim ako se traže. Bez emoji-ja u kodu.
- Ne menjati ponašanje `/oznaci_dolazak` ni ostalih komandi.
- Commit style: conventional (e.g. `feat(klijenti): prikaz telegram ID-a u listi`), pre-commit hook pokrenuti preko `PATH=$PWD/.venv/bin:$PATH`.

---

### Task 1: `/moji_klijenti` prikazuje Telegram ID

**Files:**
- Modify: `src/handlers/client_commands.py:108-113` (`cmd_my_clients` petlja)
- Modify: `tests/unit/test_client_commands.py:172-195` (`TestCmdMyClients::test_shows_client_list`)

**Interfaces:**
- Consumes: `ClientHistory.client_telegram_id: int | None` (model, `src/models/child.py:226`, postoji i nullable)
- Produces: `/moji_klijenti` lista — `• Ime (ID: <telegram_id>) — N poseta (cena)` kada je `client_telegram_id` setovan, inače stari oblik bez ID-ja

- [ ] **Step 1: Write the failing test**

U `test_shows_client_list` dodati `client_telegram_id=1001` za Anu i proveriti da se `(ID: 1001)` pojavljuje u tekstu:

```python
    async def test_shows_client_list(self):
        clients = [
            ClientHistory(
                owner_id=1, client_name="Ana", total_visits=3,
                total_spent=45.0, client_telegram_id=1001,
            ),
            ClientHistory(owner_id=1, client_name="Bojan", total_visits=1, total_spent=15.0),
        ]
        owner_r = _make_owner_result(1)
        list_r = MagicMock()
        list_r.scalars.return_value.all.return_value = clients

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, list_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=[])
        context.bot_data["_sessionmaker"] = sm

        await cmd_my_clients(update, context)

        text = update.message.reply_text.call_args[0][0]
        assert "Ana" in text
        assert "Bojan" in text
        assert "45 RSD" in text
        assert "(ID: 1001)" in text
        assert "Bojan (ID:" not in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_client_commands.py::TestCmdMyClients::test_shows_client_list -q -p no:cacheprovider --no-cov`
Expected: FAIL (tekst nema `(ID: 1001)`).

- [ ] **Step 3: Write minimal implementation**

U `cmd_my_clients`, petlja za klijente:

```python
    lines = ["📋 Moji klijenti:", ""]
    cfg = load_config(context.bot_data.get("_bot_id", "config"))
    for c in clients:
        spent_text = await format_price(c.total_spent, cfg)
        tg = f" (ID: {c.client_telegram_id})" if c.client_telegram_id else ""
        line = f"• {c.client_name}{tg} — {c.total_visits} poseta ({spent_text})"
        lines.append(line)
```

- [ ] **Step 4: Run test to verify it passes**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_client_commands.py::TestCmdMyClients -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
source .env && git add src/handlers/client_commands.py tests/unit/test_client_commands.py
PATH=/home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin:$PATH git commit -m "feat(klijenti): prikaži telegram ID u /moji_klijenti"
```

---

### Task 2: `/klijent` prihvata ime

**Files:**
- Modify: `src/handlers/client_commands.py:29-82` (`cmd_client`: parsiranje args, upit)
- Modify: `tests/unit/test_client_commands.py:90-93` (`test_rejects_non_numeric` → zamenjeno sa `test_lookup_by_name`), dodati `test_lookup_by_name_with_spaces`

**Interfaces:**
- Consumes: `ClientHistory.client_name.ilike(...)` — SQLAlchemy `ilike` za pretragu po imenu
- Produces: `/klijent <broj>` traži po `client_telegram_id`; `/klijent <ime...>` traži po imenu (`ilike("%name%")`); bez argumenata → format_error; nerazvedeno ime → `Klijent nije pronađen.`

- [ ] **Step 1: Write the failing tests**

Zameniti `test_rejects_non_numeric`:

```python
    async def test_lookup_by_name(self):
        ch = ClientHistory(
            owner_id=1,
            client_telegram_id=12345,
            client_name="Marko",
            total_visits=5,
            total_spent=75.0,
            first_visit=datetime(2026, 1, 15),
            last_visit=datetime(2026, 7, 20, 14, 30),
        )
        owner_r = _make_owner_result(1)
        ch_r = MagicMock()
        ch_r.scalar_one_or_none.return_value = ch

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, ch_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=["Marko"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_client(update, context)

        text = update.message.reply_text.call_args[0][0]
        assert "Marko" in text
        assert "Telegram ID: 12345" in text
```

I dodati novi test za ime od više reči (args se spajaju):

```python
    async def test_lookup_by_name_with_spaces(self):
        ch = ClientHistory(
            owner_id=1,
            client_telegram_id=999,
            client_name="Marko Markovic",
            total_visits=2,
            total_spent=30.0,
        )
        owner_r = _make_owner_result(1)
        ch_r = MagicMock()
        ch_r.scalar_one_or_none.return_value = ch

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, ch_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=["Marko", "Markovic"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_client(update, context)

        text = update.message.reply_text.call_args[0][0]
        assert "Marko Markovic" in text
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_client_commands.py::TestCmdClient -q -p no:cacheprovider --no-cov`
Expected: `test_lookup_by_name` FAIL (poruka `ID mora biti broj.`). `test_lookup_by_name_with_spaces` FAIL. Ostali u `TestCmdClient` PASS.

- [ ] **Step 3: Write minimal implementation**

Zameniti parsiranje i upit u `cmd_client` (od naslova `try:` pa do `ch_r` bloka):

```python
    lookup = " ".join(args)
    try:
        criteria = ClientHistory.client_telegram_id == int(lookup)
    except ValueError:
        criteria = ClientHistory.client_name.ilike(f"%{lookup}%")

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greška: baza podataka nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, update.effective_user.id)
    if not owner_id:
        await update.message.reply_text("Greška: vlasnik nije pronađen.")
        return

    async with sm() as session:
        result = await session.execute(
            select(ClientHistory).where(
                ClientHistory.owner_id == owner_id,
                criteria,
            )
        )
        ch = result.scalar_one_or_none()

    if not ch:
        await update.message.reply_text("Klijent nije pronađen.")
        return
```

Takođe, uskladiti `format_error` tekst (korišćenje i primer):

```python
        await update.message.reply_text(
            format_error(
                "Neispravan format.",
                "/klijent <ime ili ID>",
                "/klijent Marko",
            )
        )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_client_commands.py::TestCmdClient -q -p no:cacheprovider --no-cov`
Expected: PASS (uključujući `test_shows_client_info`, `test_not_found`, `test_requires_id_arg`).

- [ ] **Step 5: Commit**

```bash
source .env && git add src/handlers/client_commands.py tests/unit/test_client_commands.py
PATH=/home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin:$PATH git commit -m "feat(klijenti): /klijent prihvata ime klijenta"
```

---

### Task 3: `/klijent_pretraga` prikazuje ID bez `@` prefiksa

**Files:**
- Modify: `src/handlers/client_commands.py:211-216` (`cmd_client_search` petlja)
- Modify: `tests/unit/test_client_commands.py:380-408` (`TestCmdClientSearch::test_shows_matching_clients`)

**Interfaces:**
- Consumes: `ClientHistory.client_telegram_id: int | None`
- Produces: `/klijent_pretraga` rezultati — `• Ime (ID: <telegram_id>) — N poseta (cena)`; bez ID-ja stari oblik

- [ ] **Step 1: Write the failing test**

U `test_shows_matching_clients` dodati proveru novog formata (klijent sa ID-jem ima `(ID: 123)`, klijent bez ID-ja nema `(ID:`):

```python
    async def test_shows_matching_clients(self):
        clients = [
            ClientHistory(
                owner_id=1,
                client_name="Marko",
                total_visits=3,
                total_spent=45.0,
                client_telegram_id=123,
            ),
            ClientHistory(owner_id=1, client_name="Marija", total_visits=5, total_spent=75.0),
        ]
        owner_r = _make_owner_result(1)
        search_r = MagicMock()
        search_r.scalars.return_value.all.return_value = clients

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_r, search_r])
        cm = _make_cm(session)
        sm = MagicMock()
        sm.side_effect = [cm, cm]

        update, context = _make_update(user_id=5718409587, args=["Mar"])
        context.bot_data["_sessionmaker"] = sm

        await cmd_client_search(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Marko" in text
        assert "Marija" in text
        assert "45 RSD" in text
        assert "Marko (ID: 123)" in text
        assert "Marija (ID:" not in text
        assert "@123" not in text
```

- [ ] **Step 2: Run test to verify it fails**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_client_commands.py::TestCmdClientSearch::test_shows_matching_clients -q -p no:cacheprovider --no-cov`
Expected: FAIL (tekst ima `@123` umesto `(ID: 123)`).

- [ ] **Step 3: Write minimal implementation**

U `cmd_client_search`, petlja za rezultate:

```python
    for c in clients:
        tg = f" (ID: {c.client_telegram_id})" if c.client_telegram_id else ""
        spent_text = await format_price(c.total_spent, cfg)
        lines.append(f"• {c.client_name}{tg} — {c.total_visits} poseta ({spent_text})")
```

- [ ] **Step 4: Run test to verify it passes**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_client_commands.py::TestCmdClientSearch -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
source .env && git add src/handlers/client_commands.py tests/unit/test_client_commands.py
PATH=/home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin:$PATH git commit -m "feat(klijenti): /klijent_pretraga bez @ prefiksa ispred telegram ID-a"
```

---

### Task 4: Verifikacija (ceo fajl + ceo suite + ruff + health gate)

**Files:**
- None (samo komande)

**Interfaces:**
- Consumes: sve iz Task 1-3
- Produces: potvrda da je ceo sistem zelen

- [ ] **Step 1: Run full client_commands test module**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit/test_client_commands.py -q -p no:cacheprovider --no-cov`
Expected: PASS.

- [ ] **Step 2: Run ruff on changed files**

Run: `./.venv/bin/ruff check src/handlers/client_commands.py tests/unit/test_client_commands.py`
Expected: clean (no output, exit 0).

- [ ] **Step 3: Run full unit suite**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --no-cov`
Expected: PASS (trenutno 2202 passed / 6 skipped; broj se može povećati za nove testove).

- [ ] **Step 4: Coverage check (ne sme oboriti ukupnu)**

Run: `env -u DATABASE_URL .venv/bin/python -m pytest tests/unit -q -p no:cacheprovider --cov=src --cov-report=term-missing --cov-fail-under=90`
Expected: ≥ 90% i nijedan nekaverglovan unos u `client_commands.py`.

- [ ] **Step 5: Commit (ako nije već, npr. pre ostalih komandi)**

Plani komit se radi po Task-u; u slučaju dodatne izmene u ovom task-u:

```bash
source .env && git add -A
PATH=/home/dju/ai-workspace/development/moj_bot_sistem/.venv/bin:$PATH git commit -m "test(klijenti): pokriće novih ponašanja klijent komandi"
```

---

## Self-Review

**Spec coverage:** Backlog stavka "Klijenti — ID nije vidljiv kroz meni" — 3 checkbox stavke mapirane na Task 1 (`/moji_klijenti` ID), Task 2 (`/klijent` podrška za ime), Task 3 (`/klijent_pretraga` format). Testovi u svakom tasku. Task 4 = suite + ruff + coverage gate.

**Placeholder scan:** Nema TBD/TODO; svaki step ima kompletan kod i očekivani ishod.

**Type consistency:** `ClientHistory.client_telegram_id` int|None dosledno; `ilike` kriterijum preko SQLAlchemy; format `(ID: <n>)` dosledan u Task 1 i Task 3; funkcije se ne menjaju (isti nazivi `cmd_client`, `cmd_client_search`, `cmd_my_clients` — postožeći importi u spec_data_child.py i testovima ostaju važeći).