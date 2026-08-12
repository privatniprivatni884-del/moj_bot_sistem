# Godfather: Kreiranje child bota + propagacija profila + nadoknada poruka Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Godfather dobija mogućnost da kreira i publikuje child bot (template + vlasnički + radnički profil) kroz Web UI + bot komande, sa catch-up nadoknadom propuštenih poruka vlasniku.

**Architecture:** (1) Father API rute (`create-bot`, `publish-profile`, `profile`) koje pišu u child šemu kroz postojeći `_child_session`. (2) `bot_publisher.py` servis sa upsert logikom (reuse `create_bot.py`/`onboarding.py` pattern-a). (3) Godfather Web UI forme + Telegram bot komande kao rezerva. (4) `OwnerNotification` tabela za catch-up.

**Tech Stack:** Python 3.12, aiohttp, python-telegram-bot, SQLAlchemy (async), pytest, ruff.

**Povezani dokumenti:** [2026-08-11-godfather-bot-publish-design.md](../specs/2026-08-11-godfather-bot-publish-design.md) (spec).

## Global Constraints

- Autorizacija na svim novim rutama (`require_auth` / `require_web_session` — prati postojeći pattern u father/godfather).
- Pisanje u child šemu kroz `_child_session` (fallback.py:174) — NE otvarati novi engine; reuse pattern.
- Template propagacija: upsert (Service po nazivu, Owner po telegram_id, Employee po telegram_id) — NE duplirati zapise.
- Radnici hibrid: ako `employees` lista nije data → koristi postojeće Employee zapise.
- Catch-up: Telegram delivery (primarno, bez izmena) + `owner_notifications` tabela (safety net samo kad send vlasniku padne).
- **Rollback na grešku:** `publish_profile`/`create_bot` moraju biti u transakciji — ako bilo koji korak padne, rollback (nema polovično propagiranog stanja u child šemi).
- **Idempotencija `create_bot`:** ako `bot_id` već postoji u config-u ili BotRegistry → vrati 409 "bot_id već postoji", NE dupliraj.
- **Catch-up anti-duplikat:** `flush_undelivered` ne sme da pošalje isti sažetak/poruke 2× (markiraj `delivered_at` pre slanja ili koristi SELECT ... FOR UPDATE / transakcioni lock).
- **E2E test propagacije:** postoji integracioni test koji pokreće `publish_profile` na stvarnoj/izolovanoj child šemi (ne samo mock) i verifikuje da su Service/Owner/Employee upisani.
- Kućna pravila: bez komentara; `src/*.py` ≤ 400 linija; coverage ≥ 90%; ceo suite `python -m pytest -q` zelen; `ruff check src/ tests/` čist; korisnički vidljive poruke srpski; commit-i nepotpisani.

---

### Task 1: `OwnerNotification` model + catch-up servis

**Files:**
- Modify: `src/models/child.py` (nova tabela `OwnerNotification`)
- Create: `src/services/notifications.py` (catch-up logika)
- Test: `tests/unit/test_notifications.py`

**Interfaces:**
- Consumes: `Owner`/`Employee` modele, `_sessionmaker` u bot_data.
- Produces:
  - `OwnerNotification` model: `id`, `owner_id`, `bot_id`, `text`, `created_at`, `delivered_at` (nullable).
  - `record_undelivered(sm, owner_id, bot_id, text) -> None` — upiše poruku kad send padne.
  - `flush_undelivered(sm, owner_id, bot, cfg) -> int` — pošalje sažetak + pojedinačne poruke, markira `delivered_at`, vrati broj.

- [ ] **Step 1: Write the failing test**

```python
async def test_record_and_flush_undelivered():
    from src.services.notifications import record_undelivered, flush_undelivered
    from unittest.mock import AsyncMock, MagicMock

    session = AsyncMock()
    session.__aenter__.return_value = session
    session.add = MagicMock()
    result = MagicMock()
    result.scalars.return_value.all.return_value = []
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)

    await record_undelivered(sm, 1, "bot1", "Poruka")
    session.add.assert_called_once()

    # flush: nema nedostavljenih -> 0
    sent = await flush_undelivered(sm, 1, MagicMock(), MagicMock())
    assert sent == 0
```

Napomena: prilagodi prema stvarnoj strukturi upita. Ključno: record upisuje; flush sa praznom listom vraća 0.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_notifications.py -v`
Expected: FAIL — model i servis ne postoje.

- [ ] **Step 3: Add `OwnerNotification` to `src/models/child.py`**

```python
class OwnerNotification(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "owner_notifications"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
```

(Napomena: proveri kako `IdentifiedMixin`/`TimestampMixin` definišu `id`/`created_at` — reuse postojećeg pattern-a.)

- [ ] **Step 4: Create `src/services/notifications.py`**

```python
from __future__ import annotations

from sqlalchemy import select

from src.models.child import OwnerNotification


async def record_undelivered(sm, owner_id: int, bot_id: str, text: str) -> None:
    async with sm() as session:
        session.add(
            OwnerNotification(owner_id=owner_id, bot_id=bot_id, text=text)
        )
        await session.commit()


async def flush_undelivered(sm, owner_id: int, bot, cfg) -> int:
    async with sm() as session:
        result = await session.execute(
            select(OwnerNotification)
            .where(
                OwnerNotification.owner_id == owner_id,
                OwnerNotification.delivered_at.is_(None),
            )
            .order_by(OwnerNotification.created_at.asc())
        )
        pending = result.scalars().all()
        if not pending:
            return 0
        # Anti-duplikat: markiraj delivered_at PRE slanja, da konkurentan flush
        # ne pokupi iste poruke. Ako slanje padne, ostaju označene (pošalju se
        # samo jednom; sledeći pokušaj se ne ponavlja).
        for n in pending:
            n.delivered_at = _now()
        await session.commit()
        try:
            await bot.send_message(
                chat_id=cfg.bot.owner_id,
                text=f"📬 Dok ste bili nedostupni, propustili ste {len(pending)} poruku/a:",
            )
            for n in pending:
                await bot.send_message(chat_id=cfg.bot.owner_id, text=n.text)
            return len(pending)
        except Exception:
            return 0


def _now():
    from datetime import datetime, timezone

    return datetime.now(timezone.utc)
```

Napomena: `cfg.bot.owner_id` je Telegram ID vlasnika. Prilagodi `_now()` prema modelu (proveri da li TimestampMixin koristi naive ili aware datetime — koristi isto).

- [ ] **Step 5: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_notifications.py -v`
Expected: PASS.

- [ ] **Step 6: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 7: Commit**

```bash
git add src/models/child.py src/services/notifications.py tests/unit/test_notifications.py
git commit -m "feat: OwnerNotification model + catch-up servis"
```

---

### Task 2: `bot_publisher.py` — kreiranje bota + propagacija profila

**Files:**
- Create: `src/services/bot_publisher.py`
- Test: `tests/unit/test_bot_publisher.py`

**Interfaces:**
- Consumes: `load_template`, `apply_template_to_config`, `encrypt_token`, `generate_bot_id`, `_child_session` pattern, `Owner`/`Employee`/`Service`/`EmployeeSchedule` modele.
- Produces:
  - `create_bot(bot_id, token, owner_id, template, hosting) -> dict` — kreira config (reuse `scripts/create_bot.py` logike), enkriptuje token, registruje u father BotRegistry.
  - `publish_profile(bot_id, owner_telegram_id, template, employees: list | None) -> dict` — otvara child šemu, propagira template (Service), upsert Owner + Employee (+ EmployeeSchedule iz template-a), vrati `{"services_created": n, "owner": "...", "employees": [...]}`.
  - `get_profile(bot_id) -> dict` — vrati Owner, Employee, Service iz child šeme.

- [ ] **Step 1: Write the failing test**

```python
async def test_publish_profile_upserts_owner_and_services():
    from src.services.bot_publisher import publish_profile
    from unittest.mock import AsyncMock, MagicMock, patch

    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    owner = MagicMock()
    owner.id = 1
    owner_result = MagicMock()
    owner_result.scalar_one_or_none.return_value = owner
    empty_result = MagicMock()
    empty_result.scalar_one_or_none.return_value = None
    empty_result.scalars.return_value.all.return_value = []

    def _side(stmt):
        if "FROM owners" in str(stmt):
            return owner_result
        if "FROM services" in str(stmt):
            return empty_result
        return empty_result

    session.execute = AsyncMock(side_effect=_side)

    with (
        patch("src.services.bot_publisher.load_template", return_value={"bot": {}, "services": []}),
        patch("src.services.bot_publisher._child_session", return_value=MagicMock()),
    ):
        # prilagodi prema stvarnoj strukturi — testiraj da publish upsertuje
        pass
```

Napomena: ovo je okvir — prilagodi prema stvarnom API-ju. Ključni testovi: publish kreira Service iz template-a (upsert po nazivu), upsert Owner po telegram_id, upsert Employee iz liste. Probaj da testiraš kroz stvarni `_child_session` pattern sa mock session-om koji ima search_path. Ako je suviše kompleksno za mock, testiraj servis funkcije odvojeno (npr. `_upsert_services(session, owner_id, template_data)`).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_bot_publisher.py -v`
Expected: FAIL — `bot_publisher` ne postoji.

- [ ] **Step 3: Create `src/services/bot_publisher.py`**

```python
from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import select

from src.models.child import Employee, EmployeeSchedule, Owner, Service


def generate_bot_id(template: str) -> str:
    return f"{template}-{os.urandom(4).hex()}"


def create_config(
    bot_id: str,
    token: str,
    owner_id: int,
    template: str,
    config_dir: Path = Path("config"),
) -> Path:
    from src.profile_loader import apply_template_to_config
    from src.security import encrypt_token
    from src.templates import load_template

    import toml

    config_dir.mkdir(parents=True, exist_ok=True)
    encrypted = encrypt_token(token)
    template_data = load_template(template)
    cfg = {"bot": {"token_encrypted": encrypted, "owner_id": owner_id}, "log_level": "INFO"}
    cfg = apply_template_to_config(template_data, cfg)
    cfg["bot"]["template"] = template
    path = config_dir / f"{bot_id}.toml"
    with open(path, "w") as f:
        toml.dump(cfg, f)
    return path


async def create_bot(bot_id: str, token: str, owner_id: int, template: str, hosting: str) -> dict:
    config_path = create_config(bot_id, token, owner_id, template)
    from src.models.father import BotRegistry
    from src.database import get_sessionmaker
    from src.config import DatabaseConfig
    from src.father.auth import _get_master_key  # ili kako se dobija db_cfg

    # registracija u father (reuse register_bot logike iz father/routes/bots.py)
    # hosting: "client" | "hosted"
    return {"success": True, "bot_id": bot_id, "config_path": str(config_path), "hosting": hosting}
```

Napomena: ovo je okvir — prilagodi prema stvarnim importima. `register_bot` u father/routes/bots.py već ima upsert BotRegistry logiku — reuse je.

```python
async def _upsert_services(session, owner_id: int, template_data: dict) -> int:
    created = 0
    for svc in template_data.get("services", []):
        result = await session.execute(
            select(Service).where(Service.name == svc["name"], Service.owner_id == owner_id)
        )
        existing = result.scalar_one_or_none()
        if existing:
            continue
        session.add(
            Service(
                owner_id=owner_id,
                name=svc["name"],
                duration_minutes=svc.get("duration_minutes", 30),
                price=svc.get("price", 0.0),
                is_active=True,
            )
        )
        created += 1
    return created


async def publish_profile(bot_id, owner_telegram_id, template, employees=None) -> dict:
    from src.templates import load_template

    template_data = load_template(template)
    # kroz _child_session (otvori child šemu)
    # 1. Owner upsert
    # 2. _upsert_services
    # 3. Employee upsert (iz liste ili postojećih)
    # 4. EmployeeSchedule iz template rasporeda
    # vrati dict
    return {"services_created": 0, "owner": "", "employees": []}
```

Napomena: ovo je skelet — kompletiraj uz pravilan `_child_session` import i stvarni upsert tok. Pogledaj `onboarding.py` (već ima Owner/Service/Schedule upsert) i reuse pattern.

- [ ] **Step 4: Implement `get_profile(bot_id)`**

Vraća Owner, Employee (is_active), Service iz child šeme (kroz `_child_session`).

- [ ] **Step 4b: Rollback + idempotencija**

`publish_profile` i `create_bot` moraju koristiti `async with sm() as session:` sa transaction semantikom (SQLAlchemy async session auto-rollback pri izuzetku na `__aexit__`). Ako bilo koji upsert padne → cela transakcija se rollback-uje, nema polovičnog stanja.

`create_bot`: pre kreiranja config-a proveri da `bot_id` nije već u `BotRegistry` (father šema) ni u `config/{bot_id}.toml`. Ako postoji → vrati `{"success": False, "error": "bot_id već postoji", "code": 409}`. Testiraj: drugi poziv sa istim bot_id → 409, bez duplikata config-a.

- [ ] **Step 4c: E2E test propagacije**

Napiši integracioni test (u `tests/integration/test_publisher_e2e.py`) koji:
1. Kreira izolovanu child šemu (npr. `test_publisher_<random>` u testnoj bazi ili SQLite sa search_path).
2. Pozove `publish_profile(bot_id, owner_id, template, employees)` sa malim template-om (npr. "frizer" ili test fixture).
3. Verifikuje kroz direktan DB upit da su Service (po nazivu iz template-a), Owner (po telegram_id), Employee (iz liste) stvarno upisani.
4. Verifikuje rollback: mock da Employee upsert baci exception → proveri da Service/Owner nisu ostali (rollback).

(Napomena: ako izolovana šema nije praktična u testu, koristi SQLite bazu sa `create_all` na test modelima — cilj je da se propagacija stvarno izvrši, ne samo mock.)

- [ ] **Step 5: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_bot_publisher.py tests/integration/test_publisher_e2e.py -v`
Expected: PASS.

- [ ] **Step 6: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 7: Commit**

```bash
git add src/services/bot_publisher.py tests/unit/test_bot_publisher.py
git commit -m "feat: bot_publisher servis - kreiranje bota + propagacija profila"
```

---

### Task 3: Father API rute — create-bot, publish-profile, profile

**Files:**
- Modify: `src/father/routes/bots.py` (nove rute)
- Test: `tests/unit/test_father_routes.py` (ili postojeći test fajl za bots rute)

**Interfaces:**
- Consumes: `bot_publisher.create_bot`/`publish_profile`/`get_profile` (Task 2), `require_auth`, `_child_session`.
- Produces:
  - `POST /api/create-bot` → `create_bot(...)`
  - `POST /api/publish-profile` → `publish_profile(...)`
  - `GET /api/profile?bot_id=...` → `get_profile(...)`

- [ ] **Step 1: Write the failing test**

```python
async def test_publish_profile_route():
    from src.father.routes.bots import routes  # ili konkretna funkcija
    # Testiraj da POST /api/publish-profile sa validnim payloadom
    # poziva publish_profile i vraća 200 sa dict-om
```

Napomena: testiraj kroz aiohttp test client (aiohttp.test_utils) ili direktno pozovi handler sa mock request. Prilagodi prema postojećim father route testovima (pogledaj da li postoje u tests/).

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_father_routes.py -k "publish_profile" -v`
Expected: FAIL — ruta ne postoji.

- [ ] **Step 3: Add routes to `src/father/routes/bots.py`**

```python
@routes.post("/api/create-bot")
@require_auth
async def create_bot_route(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)
    bot_id = data.get("bot_id")
    token = data.get("token")
    owner_id = data.get("owner_telegram_id")
    template = data.get("template")
    hosting = data.get("hosting", "client")
    if not bot_id or not token or not owner_id or not template:
        return web.json_response({"error": "missing required fields"}, status=400)
    from src.services.bot_publisher import create_bot

    result = await create_bot(bot_id, token, owner_id, template, hosting)
    if result.get("code") == 409:
        return web.json_response(result, status=409)
    return web.json_response(result)


@routes.post("/api/publish-profile")
@require_auth
async def publish_profile_route(request: web.Request) -> web.Response:
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"error": "invalid json"}, status=400)
    bot_id = data.get("bot_id")
    owner_id = data.get("owner_telegram_id")
    template = data.get("template")
    employees = data.get("employees")
    if not bot_id or not owner_id or not template:
        return web.json_response({"error": "missing required fields"}, status=400)
    from src.services.bot_publisher import publish_profile

    result = await publish_profile(bot_id, owner_id, template, employees)
    return web.json_response(result)


@routes.get("/api/profile")
@require_auth
async def profile_route(request: web.Request) -> web.Response:
    bot_id = request.query.get("bot_id")
    if not bot_id:
        return web.json_response({"error": "bot_id required"}, status=400)
    from src.services.bot_publisher import get_profile

    result = await get_profile(bot_id)
    return web.json_response(result)
```

Napomena: prilagodi `require_auth` import (pogledaj kako druge rute u bots.py koriste `@require_auth`). Proveri da li `create_bot` treba i validaciju (is_valid_bot_id, template postoji) — dodaj.

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_father_routes.py -k "create_bot or publish_profile or profile" -q`
Expected: PASS.

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/father/routes/bots.py tests/unit/test_father_routes.py
git commit -m "feat: father API rute - create-bot, publish-profile, profile"
```

---

### Task 4: Godfather Web UI forme (kreiraj bot, uvedi bot, radnici, profil)

**Files:**
- Modify: `src/godfather/routes/web_ui.py` (nove rute)
- Create: `src/godfather/templates/create_bot.html`, `src/godfather/templates/publish_profile.html`, `src/godfather/templates/profile_view.html`
- Modify: `src/godfather/templates/base.html` (nav linkovi)
- Test: `tests/unit/test_godfather_web_ui.py`

**Interfaces:**
- Consumes: `require_web_session`, `get_template_list`, father API (poziva `create_bot`/`publish_profile`/`get_profile` direktno kroz servis).
- Produces: web forme koje renderuju forme i POST-uju ka servisima.

- [ ] **Step 1: Write the failing test**

```python
async def test_create_bot_page_renders():
    # render /create-bot stranice -> 200 i sadrži formu sa template dropdownom
    pass
```

Napomena: prilagodi prema postojećim godfather web UI testovima (ako postoje). Ključno: forme renderuju, POST radi.

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_godfather_web_ui.py -v`
Expected: FAIL — rute/forme ne postoje.

- [ ] **Step 3: Add web routes + templates**

U `src/godfather/routes/web_ui.py`, dodaj:

```python
@require_web_session
@aiohttp_jinja2.template("create_bot.html")
async def create_bot_page(request: web.Request) -> dict:
    from src.godfather.services import get_template_list

    templates = await get_template_list()
    return {"templates": templates}


@require_web_session
async def create_bot_submit(request: web.Request) -> web.Response:
    form = await request.post()
    from src.services.bot_publisher import create_bot

    result = await create_bot(
        form.get("bot_id") or None,
        form.get("token", ""),
        int(form.get("owner_telegram_id", 0) or 0),
        form.get("template", ""),
        form.get("hosting", "client"),
    )
    if result.get("success"):
        raise web.HTTPFound("/create-bot")
    raise web.HTTPBadRequest(text=result.get("error", "Unknown error"))
```

Napomena: prilagodi. Takođe dodaj `publish_profile_page` (forma: bot_id, template, owner_id, dinamička lista radnika), `publish_profile_submit`, `profile_view` (GET /api/profile prikaz). Dodaj linkove u `base.html` nav.

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_godfather_web_ui.py -v`
Expected: PASS.

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/godfather/routes/web_ui.py src/godfather/templates/ tests/unit/test_godfather_web_ui.py
git commit -m "feat: godfather web ui - kreiranje bota, publikovanje profila, pregled"
```

---

### Task 5: Godfather Telegram bot komande (rezerva)

**Files:**
- Modify: `src/godfather/telegram/handlers.py` (nove komande)
- Modify: `src/godfather/telegram/__init__.py` (registracija ako je potrebno)
- Test: `tests/unit/test_godfather_telegram.py`

**Interfaces:**
- Consumes: `cmd_*` pattern (postojeći), `bot_publisher` servis.
- Produces: `cmd_kreiraj_bot`, `cmd_publikuj_profil`, `cmd_profil`.

- [ ] **Step 1: Write the failing test**

```python
async def test_cmd_kreiraj_bot_start():
    # pokrene wizard, traži template
    pass
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_godfather_telegram.py -k "kreiraj_bot" -v`
Expected: FAIL.

- [ ] **Step 3: Implement komande**

Prati postojeći `confirm.py` pattern (cmd_propagiraj_start → cmd_propagiraj_confirm). Dodaj:
- `cmd_kreiraj_bot_start(update, context)` — pita template.
- `cmd_kreiraj_bot_confirm(update, context)` — traži token + owner_id, poziva `create_bot`.
- `cmd_publikuj_profil_start` → traži bot_id, pa vlasnik, pa radnici → `publish_profile`.
- `cmd_profil(update, context)` — `get_profile` → prikaz.

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_godfather_telegram.py -k "kreiraj_bot or publikuj or profil" -q`
Expected: PASS.

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/godfather/telegram/ tests/unit/test_godfather_telegram.py
git commit -m "feat: godfather bot komande - kreiraj bot, publikuj profil, pregled"
```

---

### Task 6: Catch-up integracija u child bot (record kad send padne)

**Files:**
- Modify: `src/services/notifications.py` (dodati poziv iz mesta gde se šalje vlasniku)
- Modify: `src/handlers/` (mesta gde se šalje poruka vlasniku — npr. notifikacije o novom terminu)
- Test: `tests/unit/test_notifications.py`

**Interfaces:**
- Consumes: `record_undelivered` (Task 1), mesta gde bot šalje poruku vlasniku.
- Produces: kad `send_message` vlasniku padne (except), poziva se `record_undelivered`.

- [ ] **Step 1: Identify where owner is notified**

Grep za `send_message(chat_id=cfg.bot.owner_id` ili `owner_telegram_id` u `src/handlers/` — nađi mesta gde bot šalje vlasniku.

- [ ] **Step 2: Write the failing test**

```python
async def test_failed_owner_send_is_recorded():
    # mock bot.send_message da baci exception
    # assert record_undelivered pozvan sa textom
    pass
```

- [ ] **Step 3: Wrap owner sends**

U nađenim mestima, obmotaj `send_message` u try/except; na except, pozovi `record_undelivered`. (Najmanje 2-3 ključna mesta — npr. notifikacija o novom terminu, izmena termina.)

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_notifications.py -q`
Expected: PASS.

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/services/notifications.py src/handlers/ tests/unit/test_notifications.py
git commit -m "feat: catch-up - record neisporucenih poruka vlasniku kad send padne"
```

---

### Task 7: Catch-up flush u reminder/health petlji

**Files:**
- Modify: `src/services/notifications.py` (dodati `flush_undelivered` poziv)
- Modify: `src/bot/child/startup.py` (ili postojeća petlja — reminder_loop)
- Test: `tests/unit/test_notifications.py`

**Interfaces:**
- Consumes: `flush_undelivered` (Task 1).
- Produces: pri svakom reminder ciklusu (ili na health), ako ima neisporučenih → pošalje sažetak vlasniku.

- [ ] **Step 1: Write the failing test**

```python
async def test_flush_sends_summary():
    # mock bot.send_message, session sa 2 pending poruke
    # assert flush vratio 2 i poslao sažetak + poruke
    pass
```

- [ ] **Step 2: Run test to verify it fails**

Run: `python -m pytest tests/unit/test_notifications.py -k "flush" -v`
Expected: FAIL ili ne postoji.

- [ ] **Step 3: Add flush to the loop**

U `reminder_loop` (startup.py) ili u `check_and_send_reminders`, na početku svakog ciklusa pozovi `flush_undelivered` (ako ima vlasnika). Prilagodi da ne blokira.

- [ ] **Step 4: Run tests to verify it passes**

Run: `python -m pytest tests/unit/test_notifications.py -k "flush" -q`
Expected: PASS.

- [ ] **Step 5: Full suite + ruff**

Run: `python -m pytest -q`, `ruff check src/ tests/`.

- [ ] **Step 6: Commit**

```bash
git add src/services/notifications.py src/bot/child/startup.py tests/unit/test_notifications.py
git commit -m "feat: catch-up - flush neisporucenih poruka u reminder petlji"
```

---

### Task 8: Dokumentacija + finalna verifikacija

**Files:**
- Modify: `docs/superpowers/specs/2026-08-11-godfather-bot-publish-design.md` (status → REALIZOVANO)
- Test: ceo suite + kućni red

**Interfaces:**
- Consumes: sve prethodne taskove.
- Produces: spec označen realizovan; kućni red PASS.

- [ ] **Step 1: Ažuriraj dizajn spec status**

U `docs/superpowers/specs/2026-08-11-godfather-bot-publish-design.md` promeni `Status: DIZAJN` → `Status: REALIZOVANO`.

- [ ] **Step 2: Finalna verifikacija**

Run: `python -m pytest -q` (green), `ruff check src/ tests/`, `bash scripts/check_house_rules.sh` (PASS 7/0), `python scripts/verify_commands.py` (OK).

- [ ] **Step 3: Commit**

```bash
git add docs/
git commit -m "docs: godfather publikovanje realizovano"
```

---

## Self-Review

**Spec coverage:**
- §1 Father API (create-bot, publish-profile, profile) → Task 2 (servis) + Task 3 (rute).
- §2 Godfather Web UI → Task 4.
- §3 Telegram bot komande → Task 5.
- §4 Catch-up → Task 1 (model+servis), Task 6 (record), Task 7 (flush).
- §Dva toka (A/B) → Task 2 (create_bot hosting param), Task 4 (forma hosting dropdown).
- §Testiranje → svaki task; §Kućna pravila → globalne.
- §Van opsega (Mini App, klijenti, hosting) → nije u planu.

**Redosled:** Task 1 (catch-up model) → Task 2 (publisher servis) → Task 3 (rute) → Task 4/5 (UI) → Task 6/7 (catch-up integracija) → Task 8 (docs). Task 2 mora pre Task 3 (rute koriste servis).

**Type consistency:** `record_undelivered(sm, owner_id, bot_id, text)`/`flush_undelivered(sm, owner_id, bot, cfg)` (Task 1, koristi se u 6/7); `create_bot`/`publish_profile`/`get_profile` (Task 2, koriste se u 3/4/5). Konzistentni.

**Napomene za implementera:**
- `_child_session` je u `src/father/routes/fallback.py` — za servis ga treba izdvojiti u zajedničko mesto (npr. `src/database.py`) ili importovati iz fallback.py. Preporuka: izdvojiti `child_session` u `src/database.py` (kako bi i bot_publisher i rute koristile isti).
- `onboarding.py` već ima upsert pattern za Owner/Service/Schedule — reuse.
- `create_bot.py` skripta ima `create_config` — prebaci/reuse u `bot_publisher`.
- Telegram bot token se ne generiše programski — `create_bot` prima token od korisnika (iz forme/komande).
