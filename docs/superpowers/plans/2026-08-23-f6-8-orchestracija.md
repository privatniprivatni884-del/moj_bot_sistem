# F6-8 Father Orkestracija — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Godfather sam upravlja populacijom fathera — bira fathera pri kreiranju bota, spawnuje novog kad se dostigne limit, prati zdravlje i preusmerava botove kad father padne.

**Architecture:** Novi modul `src/godfather/orchestrator.py` (pick_father, spawn_father, health loop, takeover) živi u godfather procesu. Father postaje multi-instance preko CLI argumenata (`--father-id/--port/--schema`). Childovi dobijaju `[father] api_url` u svom TOML-u umesto hardkodiranog `FATHER_API_URL`.

**Tech Stack:** Python 3.12+, aiohttp, SQLAlchemy async, pytest-asyncio, alembic, toml.

## Global Constraints

- Python 3.12+ sintaksa (`X | Y` unioni, `Mapped` tipizacija)
- Bez novih eksternih zavisnosti
- `ruff check .` mora ostati čist posle svakog taska
- Postojeći unit suite (2268 passed baseline) ne sme pasti — `pytest tests/unit -q --no-cov | tail -1`
- Defaulti zadržani: `create_app()` bez argumenata ≡ današnje ponašanje; child TOML bez `[father]` sekcije radi nepromenjen
- Šeme se u SQL formate kao validirani identifikatori `[a-z0-9_]` nikad korisnički input bez provere
- ORM model `BotRegistry` je fiksan na šemu `father` (`src/models/father.py`) — upisi u druge father šeme idu kroz schema-kvalifikovan raw SQL (`text()`), nikad kroz ORM sesiju tog modela
- TDD: test pre implementacije u svakom tasku

---

### Task 1: FatherConfig + registry_client parametrizacija

**Files:**
- Modify: `src/config.py` (posle `GodfatherConfig`, ~l.66; `Config` ~l.77)
- Modify: `src/services/registry_client.py:16` (konstanta) i funkcije `register_with_father` (:96), `send_analytics_to_father` (~:140), `_post_aggregate`, `_post_event`
- Modify: `src/bot/child/startup.py:78-80`
- Test: `tests/unit/test_registry_client_url.py` (novi)

**Interfaces:**
- Produces: `src.config.DEFAULT_FATHER_API_URL: str`, `src.config.FatherConfig(api_url=...)`; `Config.father: FatherConfig`; `register_with_father(bot_id, bot_cfg, db_cfg, father_api_url: str | None = None) -> bool`; isto za `send_analytics_to_father`, `_post_aggregate`, `_post_event`
- Consumes: ništa novo

- [ ] **Step 1: Napiši failing test**

```python
# tests/unit/test_registry_client_url.py
"""F6-8: father_api_url parametar — URL se prosleđuje, ne hardkodira."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.config import DEFAULT_FATHER_API_URL, Config, FatherConfig


def test_default_constant_moved_to_config():
    assert DEFAULT_FATHER_API_URL == "http://127.0.0.1:8001"


def test_config_has_father_section_default():
    cfg_dict = {
        "bot": {"token_encrypted": "x", "owner_id": 1},
    }
    cfg = Config(**cfg_dict)
    assert cfg.father.api_url == DEFAULT_FATHER_API_URL


def test_config_father_section_override():
    cfg = Config(**{
        "bot": {"token_encrypted": "x", "owner_id": 1},
        "father": {"api_url": "http://127.0.0.1:9999"},
    })
    assert cfg.father.api_url == "http://127.0.0.1:9999"


@pytest.mark.asyncio
async def test_register_with_father_custom_url():
    posted_urls = []

    class FakeResp:
        status = 200

        async def json(self):
            return {"status": "registered"}

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

    class FakePostCtx:
        def __init__(self, url, **kw):
            posted_urls.append(url)

        async def __aenter__(self):
            return FakeResp()

        async def __aexit__(self, *a):
            return None

    class FakeSession:
        def post(self, url, **kw):
            return FakePostCtx(url, **kw)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return None

    from src.services import registry_client

    bot_cfg = type("B", (), {"token_encrypted": "tok", "owner_id": 5})()
    db_cfg = type("D", (), {})()
    with (
        patch.dict("os.environ", {"BOT_MASTER_KEY": "k"}),
        patch.object(registry_client.aiohttp, "ClientSession", return_value=FakeSession()),
    ):
        ok = await registry_client.register_with_father(
            "b1", bot_cfg, db_cfg, father_api_url="http://127.0.0.1:8765"
        )
    assert ok is True
    assert posted_urls == ["http://127.0.0.1:8765/api/register"]
```

- [ ] **Step 2: Pokreni test — očekivan FAIL**

Run: `.venv/bin/pytest tests/unit/test_registry_client_url.py -q --no-cov`
Expected: FAIL — `ImportError: cannot import name 'DEFAULT_FATHER_API_URL'`

- [ ] **Step 3: Implementacija**

`src/config.py` — dodaj iznad `GodfatherConfig`:

```python
DEFAULT_FATHER_API_URL = "http://127.0.0.1:8001"


class FatherConfig(BaseModel):
    api_url: str = DEFAULT_FATHER_API_URL
```

U `Config` dodaj polje (između `database` i `log_level`):

```python
    father: FatherConfig = Field(default_factory=FatherConfig)
```

`src/services/registry_client.py`:

1. Zamani liniju 16 `FATHER_API_URL = "http://127.0.0.1:8001"` sa:

```python
from src.config import DEFAULT_FATHER_API_URL, BotConfig, DatabaseConfig  # proširi postojeći import

# Back-compat alias (spoljni kod/testovi mogu referencirati staro ime):
FATHER_API_URL = DEFAULT_FATHER_API_URL
```

2. `register_with_father` — nova potpis i URL linija:

```python
async def register_with_father(
    bot_id: str,
    bot_cfg: BotConfig,
    db_cfg: DatabaseConfig,
    father_api_url: str | None = None,
) -> bool:
    base_url = father_api_url or DEFAULT_FATHER_API_URL
```

i zamani `f"{FATHER_API_URL}/api/register"` sa `f"{base_url}/api/register"`.

3. `send_analytics_to_father`, `_post_aggregate`, `_post_event` — dodaj
   `father_api_url: str | None = None` kao POSLEDNJI parametar i u telu:
   `base_url = father_api_url or DEFAULT_FATHER_API_URL` uz zamenu
   `f"{FATHER_API_URL}/..."` → `f"{base_url}/..."`.

`src/bot/child/startup.py` — linije 78-80:

```python
        from src.services.registry_client import register_with_father

        await register_with_father(
            bot_id, cfg.bot, cfg.database, father_api_url=cfg.father.api_url
        )
```

- [ ] **Step 4: Pokreni testove**

Run: `.venv/bin/pytest tests/unit/test_registry_client_url.py tests/unit/test_child.py tests/unit/test_godfather_forwarder.py -q --no-cov | tail -1`
Expected: sve passed (novi 4 testa + postojeći netaknuti)

- [ ] **Step 5: Commit**

```bash
git add src/config.py src/services/registry_client.py src/bot/child/startup.py tests/unit/test_registry_client_url.py
git commit -m "feat(f6-8): FatherConfig sekcija + registry_client father_api_url parametar"
```

---

### Task 2: Father multi-instance — CLI argumenti i create_app parametri

**Files:**
- Modify: `src/bot/father.py` (`create_app` :299, `main` :311, `_load_db_config` :35, `_init_db_sync`/`_init_db` :44-60)
- Test: `tests/unit/test_father_multiinstance.py` (novi)

**Interfaces:**
- Produces: `create_app(father_id: str = "father1", port: int = FATHER_PORT, schema: str = FATHER_SCHEMA)`; `app["father_id"]`, `app["port"]`, `app["schema"]` u aplikacionom state-u; `main(argv)` CLI
- Consumes: Task 1 ništa ne traži od ovog taska

- [ ] **Step 1: Napiši failing test**

```python
# tests/unit/test_father_multiinstance.py
"""F6-8: father radi sa proizvoljnim father_id/port/schema."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch


def test_create_app_defaults_unchanged():
    from src.bot.father import create_app

    app = create_app()
    assert app["father_id"] == "father1"
    assert app["schema"] == "father"


def test_create_app_custom_instance():
    from src.bot.father import create_app

    app = create_app("father2", 8011, "father2")
    assert app["father_id"] == "father2"
    assert app["port"] == 8011
    assert app["schema"] == "father2"
    db_cfg = app.get("_db_probe") or _probe_cfg(app)
    assert db_cfg.db_schema == "father2"


def _probe_cfg(app):
    """db_cfg se setuje tek u startup hooku — ovde čitamo ono što je
    create_app stavio u app pre startupa (app['_pending_db_cfg'])."""
    return app["_pending_db_cfg"]


def test_main_parses_cli_args():
    from src.bot.father import main

    with (
        patch("src.bot.father.create_app") as mk,
        patch("src.bot.father.web.run_app") as run,
    ):
        main(["--father-id", "father9", "--port", "8055", "--schema", "father9"])
    mk.assert_called_once_with("father9", 8055, "father9")
    run.assert_called_once()
    assert run.call_args.kwargs["port"] == 8055
```

- [ ] **Step 2: Pokreni — očekivan FAIL**

Run: `.venv/bin/pytest tests/unit/test_father_multiinstance.py -q --no-cov`
Expected: FAIL — `TypeError: create_app() takes 0 positional arguments`

- [ ] **Step 3: Implementacija**

`src/bot/father.py`:

1. `_load_db_config` primi šemu:

```python
def _load_db_config(schema: str = FATHER_SCHEMA) -> DatabaseConfig:
    from src.config import load_config

    default_cfg = load_config("config")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=schema,
    )
```

2. `create_app` — parametri + state:

```python
def create_app(
    father_id: str = "father1",
    port: int = FATHER_PORT,
    schema: str = FATHER_SCHEMA,
) -> web.Application:
    app = web.Application()
    app["father_id"] = father_id
    app["port"] = port
    app["schema"] = schema
    _init_db_sync(app)
    app["_bg_tasks"] = []
    app.add_routes(routes)
    app.on_startup.append(_init_db)
    app.on_startup.append(_start_background_tasks)
    app.on_cleanup.append(_close_db)
    app.on_cleanup.append(_stop_background_tasks)
    return app
```

3. `_init_db_sync` i `_init_db`: gde god se koristi `FATHER_SCHEMA` za
   `db_schema=` ili `init_schema(engine, ...)` ili filter tabela
   (`t.schema == FATHER_SCHEMA`), zameni sa `schema = app["schema"]`.
   Konkretno u `_init_db_sync`: `app["_pending_db_cfg"] = _load_db_config(app["schema"])`,
   a `_init_db` čita `db_cfg = app["_pending_db_cfg"]` (umesto ponovnog
   poziva `_load_db_config()`), pa `init_schema(engine, schema)` i
   `[t for t in Base.metadata.sorted_tables if t.schema == schema]`.

4. `main`:

```python
def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description="Father coordination service")
    parser.add_argument("--father-id", default="father1")
    parser.add_argument("--port", type=int, default=FATHER_PORT)
    parser.add_argument("--schema", default=FATHER_SCHEMA)
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    app = create_app(args.father_id, args.port, args.schema)
    logger.info("Father %s starting on port %s", args.father_id, args.port)
    web.run_app(app, port=args.port, host="127.0.0.1")
```

Ako `argparse` već nije importovan na nivou modula, lokalni import je OK.

- [ ] **Step 4: Pokreni nove + stare father testove**

Run: `.venv/bin/pytest tests/unit/test_father_multiinstance.py tests/unit/test_father_engine.py -q --no-cov | tail -1`
Expected: sve passed — postojeći testovi pozivaju `create_app()` bez argumenata i moraju raditi

- [ ] **Step 5: Commit**

```bash
git add src/bot/father.py tests/unit/test_father_multiinstance.py
git commit -m "feat(f6-8): father multi-instance — --father-id/--port/--schema CLI"
```

---

### Task 3: FatherRegistry kolone + alembic migracija

**Files:**
- Modify: `src/models/godfather.py:11-22` (`FatherRegistry`)
- Create: `alembic/versions/c8d9e0f1a3b4_f68_father_registry_orkestracija_kolone.py`
- Test: `tests/unit/test_father_registry_columns.py` (novi)

**Interfaces:**
- Produces: `FatherRegistry.port: int | None`, `.schema_name: str | None`, `.managed_by: str` (default "static"), `.fail_count: int` (default 0); alembic head `c8d9e0f1a3b4`
- Consumes: ništa

- [ ] **Step 1: Napiši failing test**

```python
# tests/unit/test_father_registry_columns.py
"""F6-8: nove kolone FatherRegistry za orkestraciju."""
from src.models.godfather import FatherRegistry


def test_new_columns_exist_on_model():
    cols = {c.name for c in FatherRegistry.__table__.columns}
    assert {"port", "schema_name", "managed_by", "fail_count"} <= cols


def test_defaults():
    f = FatherRegistry(father_id="fx", api_key_hash="")
    assert f.managed_by == "static"
    assert f.fail_count == 0
    assert f.port is None
    assert f.schema_name is None
```

- [ ] **Step 2: Pokreni — FAIL**

Run: `.venv/bin/pytest tests/unit/test_father_registry_columns.py -q --no-cov`
Expected: FAIL — `AssertionError` na `{"port", ...} <= cols`

- [ ] **Step 3: Implementacija**

`src/models/godfather.py` — u `FatherRegistry` dodaj posle `child_bot_count`:

```python
    port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    schema_name: Mapped[str | None] = mapped_column(String(63), nullable=True)
    managed_by: Mapped[str] = mapped_column(String(20), default="static", server_default="static")
    fail_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
```

Nova migracija `alembic/versions/c8d9e0f1a3b4_f68_father_registry_orkestracija_kolone.py`
(prati stil postojećih — `revision = "c8d9e0f1a3b4"`,
`down_revision = "c7d8e9f0a1b2"`):

```python
"""F6-8 father_registry orkestracija kolone

Revision ID: c8d9e0f1a3b4
Revises: c7d8e9f0a1b2
Create Date: 2026-08-23
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c8d9e0f1a3b4"
down_revision: str | Sequence[str] | None = "c7d8e9f0a1b2"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TABLE = "father_registry"
SCHEMA = "godfather"


def upgrade() -> None:
    op.add_column(TABLE, sa.Column("port", sa.Integer(), nullable=True), schema=SCHEMA)
    op.add_column(TABLE, sa.Column("schema_name", sa.String(length=63), nullable=True), schema=SCHEMA)
    op.add_column(
        TABLE,
        sa.Column("managed_by", sa.String(length=20), server_default="static", nullable=False),
        schema=SCHEMA,
    )
    op.add_column(
        TABLE,
        sa.Column("fail_count", sa.Integer(), server_default="0", nullable=False),
        schema=SCHEMA,
    )


def downgrade() -> None:
    op.drop_column(TABLE, "fail_count", schema=SCHEMA)
    op.drop_column(TABLE, "managed_by", schema=SCHEMA)
    op.drop_column(TABLE, "schema_name", schema=SCHEMA)
    op.drop_column(TABLE, "port", schema=SCHEMA)
```

- [ ] **Step 4: Pokreni + verifikuj head**

Run: `.venv/bin/pytest tests/unit/test_father_registry_columns.py -q --no-cov | tail -1 && .venv/bin/python -c "from alembic.config import Config; from alembic.script import ScriptDirectory; s=ScriptDirectory.from_config(Config('alembic.ini')); print(s.get_current_head())"`
Expected: `1 passed` i `c8d9e0f1a3b4`

- [ ] **Step 5: Commit**

```bash
git add src/models/godfather.py alembic/versions/c8d9e0f1a3b4_f68_father_registry_orkestracija_kolone.py tests/unit/test_father_registry_columns.py
git commit -m "feat(f6-8): FatherRegistry kolone port/schema_name/managed_by/fail_count + migracija"
```

---

### Task 4: orchestrator.pick_father + max_bots_per_father

**Files:**
- Modify: `src/config.py` (`GodfatherConfig`)
- Create: `src/godfather/orchestrator.py`
- Test: `tests/unit/test_orchestrator_pick.py` (novi)

**Interfaces:**
- Produces: `GodfatherConfig.max_bots_per_father: int = 10`;
  `orchestrator.pick_father(db_cfg: DatabaseConfig) -> tuple[str, str, str] | None`
  (vraća `(father_id, api_url, db_schema)` ili `None`);
  `orchestrator.OrchestratorError(RuntimeError)`
- Consumes: Task 3 (kolone FatherRegistry), Task 1 (`DEFAULT_FATHER_API_URL`)

- [ ] **Step 1: Napiši failing test**

Test koristi SQLite in-memory sa ATTACH aliasima (isti obrazac kao
`tests/integration/conftest.py` — `SqliteDbCfg` + `register`):

```python
# tests/unit/test_orchestrator_pick.py
"""F6-8: pick_father bira najmanje opterećenog aktivnog fathera pod limitom."""
from __future__ import annotations

import pytest
from sqlalchemy import event, text

from src.config import DatabaseConfig
from src.database import _engine_key, _engines, _sessionmakers, get_engine, get_sessionmaker, register
from src.godfather.orchestrator import pick_father
from src.models.base import Base
from src.models.godfather import FatherRegistry


def _sqlite_cfg(tmp_path, schema: str) -> DatabaseConfig:
    return DatabaseConfig(
        host="", port=0, user="", password="",
        db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{tmp_path}/t.db",
    )


@pytest.fixture
async def db(tmp_path):
    cfg = _sqlite_cfg(tmp_path, "father")
    gf_cfg = _sqlite_cfg(tmp_path, "godfather")

    from src.database import _engine_key

    key = _engine_key(cfg)
    engine = get_engine(cfg)
    register(cfg)

    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        for alias in ("father", "godfather"):
            dbapi_conn.execute(
                f"ATTACH DATABASE '{tmp_path}/t.db' AS {alias}"
            )

    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync: Base.metadata.create_all(
                sync, tables=[t for t in Base.metadata.sorted_tables
                              if t.schema in ("father", "godfather")]
            )
        )
    yield cfg
    from src.database import _engines, _sessionmakers
    _engines.pop(key, None)
    _sessionmakers.pop(key, None)


async def seed_father(cfg, father_id, schema, bots=0, status="active"):
    sm = get_sessionmaker(cfg)
    async with sm() as s:
        s.add(FatherRegistry(
            father_id=father_id, api_key_hash="", status=status,
            port=8001 if schema == "father" else 8010,
            schema_name=schema,
        ))
        for i in range(bots):
            s.execute(text(
                f"INSERT INTO \"{schema}\".bot_registry "
                "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active) "
                f"VALUES ('{father_id}-b{i}', 't', 1, '', 'active', 1)"
            ))
        await s.commit()


@pytest.mark.asyncio
async def test_picks_least_loaded_under_limit(db, monkeypatch):
    from src.config import Config

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 2
    monkeypatch.setattr("src.godfather.orchestrator._gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=2)   # pun
    await seed_father(db, "father2", "father2", bots=0)  # prazan

    got = await pick_father(db)
    assert got == ("father2", "http://127.0.0.1:8010", "father2")


@pytest.mark.asyncio
async def test_returns_none_when_all_full(db, monkeypatch):
    from src.config import Config

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 1
    monkeypatch.setattr("src.godfather.orchestrator._gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=1)

    assert await pick_father(db) is None


@pytest.mark.asyncio
async def test_skips_dead_and_inactive(db, monkeypatch):
    from src.config import Config

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 5
    monkeypatch.setattr("src.godfather.orchestrator._gf_cfg", lambda: fake)

    await seed_father(db, "father1", "father", bots=0, status="dead")

    assert await pick_father(db) is None
```

- [ ] **Step 2: Pokreni — FAIL**

Run: `.venv/bin/pytest tests/unit/test_orchestrator_pick.py -q --no-cov`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.godfather.orchestrator'`

- [ ] **Step 3: Implementacija**

`src/config.py` — `GodfatherConfig` dodaje:

```python
    max_bots_per_father: int = 10
```

Novi fajl `src/godfather/orchestrator.py` (ovo su samo delovi za Task 4;
Tasks 5-6 dopisuju ostatak u isti modul):

```python
"""F6-8: Orkestracija father instanci (izbor, spawn, health, takeover)."""
from __future__ import annotations

import logging

from sqlalchemy import func, select, text

import src.config as config_mod
from src.config import DEFAULT_FATHER_API_URL, DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import FATHER_SCHEMA
from src.models.godfather import FatherRegistry

logger = logging.getLogger(__name__)


class OrchestratorError(RuntimeError):
    """Greška orkestracije father instanci."""


def _safe_schema(name: str) -> str:
    if not name or not all(c.isalnum() and c.isascii() for c in name) or name[0].isdigit():
        raise OrchestratorError(f"neispravno ime šeme: {name!r}")
    return name


def _gf_cfg() -> config_mod.Config:
    return config_mod.load_config("config")


def _api_url(row: FatherRegistry) -> str:
    return f"http://127.0.0.1:{row.port}" if row.port else DEFAULT_FATHER_API_URL


async def pick_father(db_cfg: DatabaseConfig) -> tuple[str, str, str] | None:
    """Aktivni father sa najmanje botova ispod limita → (id, api_url, schema)."""
    max_bots = _gf_cfg().godfather.max_bots_per_father
    sm = get_sessionmaker(db_cfg)
    best: tuple[str, str, str] | None = None
    best_count = -1
    async with sm() as session:
        rows = (
            await session.execute(
                select(FatherRegistry).where(
                    FatherRegistry.is_active.is_(True),
                    FatherRegistry.status.in_(("active", "starting")),
                )
            )
        ).scalars().all()
        for row in rows:
            schema = _safe_schema(row.schema_name or FATHER_SCHEMA)
            count = (
                await session.execute(
                    text(f'SELECT COUNT(*) FROM "{schema}".bot_registry')
                )
            ).scalar_one()
            if count >= max_bots:
                continue
            if best is None or count < best_count:
                best = (row.father_id, _api_url(row), schema)
                best_count = count
    return best
```

- [ ] **Step 4: Pokreni**

Run: `.venv/bin/pytest tests/unit/test_orchestrator_pick.py -q --no-cov | tail -1`
Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add src/config.py src/godfather/orchestrator.py tests/unit/test_orchestrator_pick.py
git commit -m "feat(f6-8): orchestrator.pick_father — izbor fathera pod limitom"
```

---

### Task 5: orchestrator.spawn_father + shutdown cleanup

**Files:**
- Modify: `src/godfather/orchestrator.py` (dopuna)
- Modify: `src/bot/godfather.py:create_app` (registruje `_father_procs` i cleanup hook)
- Test: `tests/unit/test_orchestrator_spawn.py` (novi)

**Interfaces:**
- Produces: `orchestrator.spawn_father(db_cfg, procs: dict | None = None) -> dict`
  `{"father_id", "api_url", "db_schema"}` (diže `OrchestratorError` pri neuspehu);
  `orchestrator.stop_managed_fathers(app)` (aiohttp cleanup hook);
  `orchestrator.HEALTH_INTERVAL_S = 30`, `SPAWN_HEALTH_WAIT_S = 15`
- Consumes: Task 4 (OrchestratorError, _gf_cfg), Task 2 (father CLI args)

- [ ] **Step 1: Napiši failing test**

```python
# tests/unit/test_orchestrator_spawn.py
"""F6-8: spawn_father — subprocess + health wait + cleanup pri neuspehu."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.config import DatabaseConfig
from src.godfather import orchestrator as orch


@pytest.fixture
def db_cfg():
    return DatabaseConfig(
        host="", port=0, user="", password="", db_schema="godfather",
        url_override="sqlite+aiosqlite://",
    )


def _proc_mock(alive: bool):
    p = MagicMock()
    p.returncode = None if alive else 1
    p.terminate = MagicMock()
    p.kill = MagicMock()
    p.wait = AsyncMock(return_value=0)
    return p


@pytest.mark.asyncio
async def test_spawn_success_sets_active(db_cfg, monkeypatch):
    proc = _proc_mock(alive=True)
    monkeypatch.setattr(
        orch.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )

    async def fake_health_ok(url, **kw):
        return True

    monkeypatch.setattr(orch, "_wait_healthy", fake_health_ok)
    monkeypatch.setattr(orch, "_free_port", lambda start=8001: 8077)
    # DB sloj mock — spawn upisuje FatherRegistry red:
    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    ctx.__aenter__.return_value = MagicMock()
    monkeypatch.setattr(orch, "get_sessionmaker", lambda cfg: sm)

    got = await orch.spawn_father(db_cfg)
    assert got["api_url"] == "http://127.0.0.1:8077"
    assert got["db_schema"].startswith("father")
    proc.terminate.assert_not_called()


@pytest.mark.asyncio
async def test_spawn_failure_cleans_up(db_cfg, monkeypatch):
    proc = _proc_mock(alive=False)  # proces odmah umro
    monkeypatch.setattr(
        orch.asyncio, "create_subprocess_exec", AsyncMock(return_value=proc)
    )

    async def fake_health_no(url, **kw):
        return False

    monkeypatch.setattr(orch, "_wait_healthy", fake_health_no)
    monkeypatch.setattr(orch, "_free_port", lambda start=8001: 8078)
    deleted = []

    sm = MagicMock()
    ctx = AsyncMock()
    sm.return_value = ctx
    session = MagicMock()
    session.delete = AsyncMock(side_effect=lambda row: deleted.append(row))
    ctx.__aenter__.return_value = session
    monkeypatch.setattr(orch, "get_sessionmaker", lambda cfg: sm)

    with pytest.raises(orch.OrchestratorError):
        await orch.spawn_father(db_cfg)
    proc.terminate.assert_called_once()


def test_free_port_skips_busy(monkeypatch):
    real_bind = __import__("socket").socket.bind

    busy = {8010}

    def fake_bind(self, addr):
        if addr[1] in busy:
            raise OSError("busy")
        return real_bind(self, addr)

    monkeypatch.setattr("socket.socket.bind", fake_bind)
    assert orch._free_port(start=8010) == 8011
```

- [ ] **Step 2: Pokreni — FAIL**

Run: `.venv/bin/pytest tests/unit/test_orchestrator_spawn.py -q --no-cov`
Expected: FAIL — `AttributeError: module 'src.godfather.orchestrator' has no attribute 'spawn_father'`

- [ ] **Step 3: Implementacija**

Dopuna `src/godfather/orchestrator.py`:

```python
import asyncio
import socket
import sys
from pathlib import Path

import aiohttp

HEALTH_INTERVAL_S = 30
HEALTH_TIMEOUT_S = 5
HEALTH_MAX_FAILS = 3
SPAWN_HEALTH_WAIT_S = 15


def _free_port(start: int = 8001) -> int:
    port = start
    while True:
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                port += 1


async def _wait_healthy(url: str, deadline_s: float = SPAWN_HEALTH_WAIT_S) -> bool:
    loop = asyncio.get_running_loop()
    end = loop.time() + deadline_s
    async with aiohttp.ClientSession() as http:
        while loop.time() < end:
            try:
                async with http.get(
                    f"{url}/health", timeout=aiohttp.ClientTimeout(total=2)
                ) as resp:
                    if resp.status == 200:
                        return True
            except Exception:
                pass
            await asyncio.sleep(0.5)
    return False


async def spawn_father(
    db_cfg: DatabaseConfig,
    procs: dict[str, asyncio.subprocess.Process] | None = None,
) -> dict:
    """Kreira novu father instancu: registar red + subprocess + health wait."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        n = (
            await session.execute(select(func.count()).select_from(FatherRegistry))
        ).scalar_one()
        father_id = f"father{n + 1}"
        while (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == father_id)
            )
        ).scalar_one_or_none() is not None:
            n += 1
            father_id = f"father{n + 1}"
        port = _free_port()
        schema = _safe_schema(father_id)
        session.add(
            FatherRegistry(
                father_id=father_id,
                api_key_hash="",
                status="starting",
                managed_by="orchestrator",
                port=port,
                schema_name=schema,
            )
        )
        await session.commit()

    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "src.bot.father",
        "--father-id", father_id, "--port", str(port), "--schema", schema,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    if procs is not None:
        procs[father_id] = proc

    url = f"http://127.0.0.1:{port}"
    if await _wait_healthy(url):
        async with sm() as session:
            row = (
                await session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == father_id)
                )
            ).scalar_one()
            row.status = "active"
            await session.commit()
        logger.info("Spawnovan father %s na portu %s", father_id, port)
        return {"father_id": father_id, "api_url": url, "db_schema": schema}

    if proc.returncode is None:
        proc.terminate()
    async with sm() as session:
        row = (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == father_id)
            )
        ).scalar_one_or_none()
        if row is not None:
            await session.delete(row)
            await session.commit()
    raise OrchestratorError(f"father {father_id} nije startovao na portu {port}")


async def stop_managed_fathers(app) -> None:
    """aiohttp cleanup: SIGTERM spawnovanim fatherima ovog procesa."""
    procs: dict = app.get("_father_procs") or {}
    for fid, proc in list(procs.items()):
        if proc.returncode is None:
            proc.terminate()
        try:
            await asyncio.wait_for(proc.wait(), timeout=5)
        except asyncio.TimeoutError:
            proc.kill()
        procs.pop(fid, None)
    sm = get_sessionmaker(app["db_cfg"])
    async with sm() as session:
        rows = (
            await session.execute(
                select(FatherRegistry).where(
                    FatherRegistry.managed_by == "orchestrator",
                    FatherRegistry.status.notin_(("stopped", "dead")),
                )
            )
        ).scalars().all()
        for row in rows:
            row.status = "stopped"
        await session.commit()
```

`src/bot/godfather.py:create_app` — posle `app["_bg_tasks"] = []` dodaj:

```python
    app["_father_procs"] = {}
    from src.godfather.orchestrator import stop_managed_fathers

    app.on_cleanup.append(stop_managed_fathers)
```

- [ ] **Step 4: Pokreni**

Run: `.venv/bin/pytest tests/unit/test_orchestrator_spawn.py tests/unit/test_godfather_bot.py -q --no-cov | tail -1`
Expected: sve passed (ako `test_godfather_bot.py` ne postoji, pokreni `pytest tests/unit -q --no-cov -k godfather | tail -1`)

- [ ] **Step 5: Commit**

```bash
git add src/godfather/orchestrator.py src/bot/godfather.py tests/unit/test_orchestrator_spawn.py
git commit -m "feat(f6-8): spawn_father subprocess menadžment + shutdown cleanup"
```

---

### Task 6: Health loop + takeover + žica u godfather app

**Files:**
- Modify: `src/godfather/orchestrator.py` (dopuna)
- Modify: `src/bot/godfather.py` (`_start_background_tasks`)
- Test: `tests/unit/test_orchestrator_health.py` (novi)

**Interfaces:**
- Produces: `orchestrator.check_all_fathers(db_cfg, config_dir=Path("config")) -> list[str]`
  (vraća ID-eve fathera koji su OVOM proverom palи u `dead`);
  `orchestrator.takeover(db_cfg, dead_father_id: str, config_dir=Path("config")) -> dict`
  `{"moved": int, "target": str}`;
  `orchestrator.update_child_father_url(bot_id, api_url, config_dir=Path("config")) -> bool`;
  `orchestrator.health_loop(app)` (background coroutine)
- Consumes: Tasks 4-5

- [ ] **Step 1: Napiši failing test**

```python
# tests/unit/test_orchestrator_health.py
"""F6-8: health tranzicije fail_count→dead i takeover flow."""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
from sqlalchemy import event, select, text

from src.config import Config, DatabaseConfig
from src.database import _engine_key, _engines, _sessionmakers, get_engine, get_sessionmaker, register
from src.godfather import orchestrator as orch
from src.models.base import Base
from src.models.father import BotRegistry
from src.models.godfather import FatherRegistry


def _cfg(tmp_path, schema):
    return DatabaseConfig(
        host="", port=0, user="", password="", db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{tmp_path}/h.db",
    )


@pytest.fixture
async def db(tmp_path):
    cfg = _cfg(tmp_path, "father")
    key = _engine_key(cfg)
    engine = get_engine(cfg)
    register(cfg)

    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        for alias in ("father", "godfather", "father2"):
            dbapi_conn.execute(
                f"ATTACH DATABASE '{tmp_path}/h.db' AS {alias}"
            )

    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync: Base.metadata.create_all(
                sync, tables=[t for t in Base.metadata.sorted_tables
                              if t.schema in ("father", "godfather")]
            )
        )
    yield cfg
    _engines.pop(key, None)
    _sessionmakers.pop(_engine_key(cfg), None)


async def add_father(cfg, fid, schema, status="active", fails=0, port=0):
    sm = get_sessionmaker(cfg)
    async with sm() as s:
        s.add(FatherRegistry(
            father_id=fid, api_key_hash="", status=status,
            fail_count=fails, port=port or (8001 if schema == "father" else 8020),
            schema_name=schema,
        ))
        await s.commit()


async def add_bot_real(cfg_same_file, schema, bot_id):
    """Upis u proizvoljnu father šemu kroz raw SQL (ORM model je fiksan)."""
    sm = get_sessionmaker(cfg_same_file)
    async with sm() as s:
        s.execute(text(
            f'INSERT INTO "{schema}".bot_registry '
            "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active) "
            f"VALUES ('{bot_id}', 'tok', 42, 'frizer', 'active', 1)"
        ))
        await s.commit()


@pytest.mark.asyncio
async def test_fail_count_accumulates_then_dead(db, monkeypatch):
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    monkeypatch.setattr(orch, "_gf_cfg", lambda: fake)
    # takeover se ne testira ovde — spreči pravi spawn kad father padne:
    monkeypatch.setattr(orch, "takeover", AsyncMock(return_value={"moved": 0}))

    async def unreachable(url, **kw):
        raise TimeoutError()

    monkeypatch.setattr(orch, "_ping", unreachable)
    await add_father(db, "father1", "father", fails=2)

    flipped = await orch.check_all_fathers(db)
    assert flipped == ["father1"]

    sm = get_sessionmaker(db)
    async with sm() as s:
        row = (await s.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == "father1")
        )).scalar_one()
        assert row.status == "dead"
        assert row.fail_count == 3


@pytest.mark.asyncio
async def test_success_resets_fail_count(db, monkeypatch):
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    monkeypatch.setattr(orch, "_gf_cfg", lambda: fake)

    async def healthy(url, **kw):
        return True

    monkeypatch.setattr(orch, "_ping", healthy)
    await add_father(db, "father1", "father", fails=2)

    flipped = await orch.check_all_fathers(db)
    assert flipped == []
    sm = get_sessionmaker(db)
    async with sm() as s:
        row = (await s.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == "father1")
        )).scalar_one()
        assert row.fail_count == 0
        assert row.status == "active"


@pytest.mark.asyncio
async def test_takeover_moves_rows_and_updates_toml(db, tmp_path, monkeypatch):
    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    monkeypatch.setattr(orch, "_gf_cfg", lambda: fake)

    await add_father(db, "father1", "father", status="dead")
    await add_father(db, "father2", "father2", port=8020)
    await add_bot_real(db, "father", "frizer-01")

    cfg_dir = tmp_path / "config"
    cfg_dir.mkdir()
    (cfg_dir / "frizer-01.toml").write_text(
        '[bot]\ntoken_encrypted = "x"\nowner_id = 42\n',
        encoding="utf-8",
    )

    result = await orch.takeover(db, "father1", config_dir=cfg_dir)
    assert result["target"] == "father2"

    sm = get_sessionmaker(db)
    async with sm() as s:
        copied = (await s.execute(text(
            'SELECT bot_id FROM "father2".bot_registry'
        ))).scalars().all()
        assert copied == ["frizer-01"]
        old_cnt = (await s.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == "father1")
        )).scalar_one()
        new_cnt = (await s.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == "father2")
        )).scalar_one()
        assert old_cnt.child_bot_count == 0
        assert new_cnt.child_bot_count == 1

    import toml as toml_mod

    child = toml_mod.load(cfg_dir / "frizer-01.toml")
    assert child["father"]["api_url"] == "http://127.0.0.1:8020"
```

- [ ] **Step 2: Pokreni — FAIL**

Run: `.venv/bin/pytest tests/unit/test_orchestrator_health.py -q --no-cov`
Expected: FAIL — `AttributeError: ... has no attribute 'check_all_fathers'`

- [ ] **Step 3: Implementacija**

Dopuna `src/godfather/orchestrator.py`:

```python
from pathlib import Path

import toml


async def _ping(url: str) -> bool:
    try:
        async with aiohttp.ClientSession() as http:
            async with http.get(
                f"{url}/health", timeout=aiohttp.ClientTimeout(total=HEALTH_TIMEOUT_S)
            ) as resp:
                return resp.status == 200
    except Exception:
        return False


async def check_all_fathers(
    db_cfg: DatabaseConfig, config_dir: Path = Path("config")
) -> list[str]:
    """Jedna health iteracija. Vraća ID-eve koji su OVOM proverom pali u dead."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (
            await session.execute(
                select(FatherRegistry).where(
                    FatherRegistry.status.in_(("active", "starting"))
                )
            )
        ).scalars().all()
        targets = [(r.father_id, _api_url(r)) for r in rows]

    results = {fid: await _ping(url) for fid, url in targets}

    flipped: list[str] = []
    async with sm() as session:
        for fid, ok in results.items():
            row = (
                await session.execute(
                    select(FatherRegistry).where(FatherRegistry.father_id == fid)
                )
            ).scalar_one()
            if ok:
                row.fail_count = 0
                continue
            row.fail_count = (row.fail_count or 0) + 1
            if row.fail_count >= HEALTH_MAX_FAILS and row.status != "dead":
                row.status = "dead"
                flipped.append(fid)
        await session.commit()

    for fid in flipped:
        try:
            await takeover(db_cfg, fid, config_dir=config_dir)
        except OrchestratorError:
            logger.exception("Takeover za %s nije uspeo", fid)
    return flipped


def update_child_father_url(
    bot_id: str, api_url: str, config_dir: Path = Path("config")
) -> bool:
    path = Path(config_dir) / f"{bot_id}.toml"
    if not path.exists():
        return False
    data = toml.load(path)
    data.setdefault("father", {})["api_url"] = api_url
    with open(path, "w", encoding="utf-8") as f:
        toml.dump(data, f)
    return True


async def takeover(
    db_cfg: DatabaseConfig,
    dead_father_id: str,
    config_dir: Path = Path("config"),
) -> dict:
    """Kopira botove mrtvog fathera ciljnom fatheru i ažurira child TOML-ove."""
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        dead = (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == dead_father_id)
            )
        ).scalar_one()
        old_schema = _safe_schema(dead.schema_name or FATHER_SCHEMA)

        target = await pick_father(db_cfg)
        if target is None:
            spawned = await spawn_father(db_cfg)
            target = (spawned["father_id"], spawned["api_url"], spawned["db_schema"])
        tgt_id, tgt_url, tgt_schema = target

        bots = (
            await session.execute(
                text(
                    f'SELECT bot_id, token_encrypted, owner_telegram_id, template, status '
                    f'FROM "{old_schema}".bot_registry'
                )
            )
        ).all()
        for bot_id, tok, owner, tmpl, status in bots:
            exists = (
                await session.execute(
                    text(
                        f'SELECT 1 FROM "{tgt_schema}".bot_registry '
                        "WHERE bot_id = :b"
                    ),
                    {"b": bot_id},
                )
            ).scalar_one_or_none()
            if exists:
                continue
            await session.execute(
                text(
                    f'INSERT INTO "{tgt_schema}".bot_registry '
                    "(bot_id, token_encrypted, owner_telegram_id, template, "
                    "status, is_active) VALUES (:b, :t, :o, :tp, :st, 1)"
                ),
                {"b": bot_id, "t": tok, "o": owner, "tp": tmpl, "st": status},
            )
        dead.child_bot_count = 0
        tgt_row = (
            await session.execute(
                select(FatherRegistry).where(FatherRegistry.father_id == tgt_id)
            )
        ).scalar_one()
        tgt_row.child_bot_count = (tgt_row.child_bot_count or 0) + len(bots)
        await session.commit()

    moved = 0
    for bot_id, *_ in bots:
        if update_child_father_url(bot_id, tgt_url, config_dir):
            moved += 1
    logger.warning("TAKEOVER: %s → %s (%s botova)", dead_father_id, tgt_id, moved)
    return {"moved": moved, "target": tgt_id}


async def health_loop(app) -> None:
    """Background petlja: ping svakih HEALTH_INTERVAL_S sekundi."""
    db_cfg = app["db_cfg"]
    try:
        while True:
            await asyncio.sleep(HEALTH_INTERVAL_S)
            try:
                await check_all_fathers(db_cfg)
            except Exception:
                logger.exception("health loop iteracija pala")
    except asyncio.CancelledError:
        pass
```

`src/bot/godfather.py:_start_background_tasks` — dodaj na kraj funkcije
(tamo gde se pune `app["_bg_tasks"]`):

```python
    from src.godfather.orchestrator import health_loop

    tasks.append(asyncio.create_task(health_loop(app)))
```

(uskladi sa lokalnim imenom liste u postojećoj implementaciji — vidi
`src/bot/godfather.py:77-85`).

- [ ] **Step 4: Pokreni**

Run: `.venv/bin/pytest tests/unit/test_orchestrator_health.py -q --no-cov | tail -1 && .venv/bin/pytest tests/unit -q --no-cov | tail -1`
Expected: `3 passed` i pun suite green (baseline + novi)

- [ ] **Step 5: Commit**

```bash
git add src/godfather/orchestrator.py src/bot/godfather.py tests/unit/test_orchestrator_health.py
git commit -m "feat(f6-8): health loop, takeover flow i žica u godfather app"
```

---

### Task 7: create_bot orkestracija + create_config extra_sections

**Files:**
- Modify: `scripts/create_bot.py:create_config` (:19-43)
- Modify: `src/services/bot_publisher.py:create_bot` (:48-90)
- Test: `tests/unit/test_publisher_orchestration.py` (novi)

**Interfaces:**
- Produces: `create_config(bot_id, token, owner_id, template, config_dir=..., extra_sections: dict | None = None) -> Path`;
  `create_bot` bira fathera preko `pick_father`/`spawn_father`, piše
  BotRegistry u njegovu šemu (raw SQL) i `[father]` u child TOML
- Consumes: Tasks 4-5 (pick_father, spawn_father), Task 1 (FatherConfig default)

- [ ] **Step 1: Napiši failing test**

```python
# tests/unit/test_publisher_orchestration.py
"""F6-8: create_bot bira fathera, piše u njegovu šemu + [father] u TOML."""
from __future__ import annotations

from unittest.mock import AsyncMock

import pytest
import toml as toml_mod
from sqlalchemy import event, select, text

from src.config import Config, DatabaseConfig
from src.database import _engine_key, _engines, _sessionmakers, get_engine, get_sessionmaker, register
from src.godfather import orchestrator as orch
from src.models.base import Base
from src.models.godfather import FatherRegistry


def _cfg(tmp_path, schema):
    return DatabaseConfig(
        host="", port=0, user="", password="", db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{tmp_path}/p.db",
    )


@pytest.fixture
async def db(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path, "father")
    gf = _cfg(tmp_path, "godfather")
    key = _engine_key(cfg)
    engine = get_engine(cfg)
    register(cfg)

    @event.listens_for(engine.sync_engine, "connect")
    def _attach(dbapi_conn, _rec):
        for alias in ("father", "godfather", "father2"):
            dbapi_conn.execute(
                f"ATTACH DATABASE '{tmp_path}/p.db' AS {alias}"
            )

    async with engine.begin() as conn:
        await conn.run_sync(
            lambda sync: Base.metadata.create_all(
                sync, tables=[t for t in Base.metadata.sorted_tables
                              if t.schema in ("father", "godfather")]
            )
        )

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 1
    monkeypatch.setattr(orch, "_gf_cfg", lambda: fake)
    yield cfg, tmp_path
    _engines.pop(key, None)
    _sessionmakers.pop(_engine_key(cfg), None)


async def seed(cfg, fid, schema, bots=0, port=0):
    sm = get_sessionmaker(cfg)
    async with sm() as s:
        s.add(FatherRegistry(
            father_id=fid, api_key_hash="", status="active",
            port=port or (8001 if schema == "father" else 8030),
            schema_name=schema,
        ))
        for i in range(bots):
            s.execute(text(
                f'INSERT INTO "{schema}".bot_registry '
                "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active) "
                f"VALUES ('full-{i}', 't', 1, '', 'active', 1)"
            ))
        await s.commit()


@pytest.mark.asyncio
async def test_create_bot_writes_to_chosen_father(db, monkeypatch):
    from src.services.bot_publisher import create_bot

    cfg, tmp_path = db
    await seed(cfg, "father1", "father", bots=0)

    got = await create_bot(
        "novi-bot", "123:ABC", 42, "frizer", "wsl",
        db_cfg=cfg, config_dir=tmp_path / "conf",
    )
    assert got["success"] is True

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        row = (await s.execute(text(
            "SELECT bot_id FROM \"father\".bot_registry WHERE bot_id = 'novi-bot'"
        ))).scalar_one_or_none()
        assert row == "novi-bot"

    child = toml_mod.load(tmp_path / "conf" / "novi-bot.toml")
    assert child["father"]["api_url"] == "http://127.0.0.1:8001"


@pytest.mark.asyncio
async def test_create_bot_spawns_when_full(db, monkeypatch):
    from src.services.bot_publisher import create_bot

    cfg, tmp_path = db
    await seed(cfg, "father1", "father", bots=1)  # limit=1 → pun
    await seed(cfg, "father2", "father2")          # rezervni pod limitom

    got = await create_bot(
        "bot-2", "123:ABC", 42, "frizer", "wsl",
        db_cfg=cfg, config_dir=tmp_path / "conf",
    )
    assert got["success"] is True

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        row = (await s.execute(text(
            "SELECT bot_id FROM \"father2\".bot_registry WHERE bot_id = 'bot-2'"
        ))).scalar_one_or_none()
        assert row == "bot-2"
    child = toml_mod.load(tmp_path / "conf" / "bot-2.toml")
    assert child["father"]["api_url"] == "http://127.0.0.1:8030"


@pytest.mark.asyncio
async def test_create_bot_errors_when_no_father_possible(db, monkeypatch):
    from src.services.bot_publisher import create_bot

    cfg, tmp_path = db
    await seed(cfg, "father1", "father", bots=1)  # pun, nema drugog
    monkeypatch.setattr(
        orch, "spawn_father",
        AsyncMock(side_effect=orch.OrchestratorError("ne može")),
    )

    got = await create_bot(
        "bot-x", "123:ABC", 42, "frizer", "wsl",
        db_cfg=cfg, config_dir=tmp_path / "conf",
    )
    assert got["success"] is False
    assert got["code"] == 503
```

- [ ] **Step 2: Pokreni — FAIL**

Run: `.venv/bin/pytest tests/unit/test_publisher_orchestration.py -q --no-cov`
Expected: FAIL — prvi test: `KeyError: 'father'` (TOML bez [father])

- [ ] **Step 3: Implementacija**

`scripts/create_bot.py:create_config` — novi parametar i merge:

```python
def create_config(
    bot_id: str,
    token: str,
    owner_id: int,
    template: str,
    config_dir: Path = Path("config"),
    extra_sections: dict | None = None,
) -> Path:
    config_dir.mkdir(parents=True, exist_ok=True)

    encrypted = encrypt_token(token)

    template_data = load_template(template)
    cfg = {
        "bot": {
            "token_encrypted": encrypted,
            "owner_id": owner_id,
        },
        "log_level": "INFO",
    }
    cfg = apply_template_to_config(template_data, cfg)
    cfg["bot"]["template"] = template
    for section, values in (extra_sections or {}).items():
        cfg.setdefault(section, {}).update(values)

    path = config_dir / f"{bot_id}.toml"
    with open(path, "w", encoding="utf-8") as f:
        toml.dump(cfg, f)

    return path
```

`src/services/bot_publisher.py:create_bot` — posle unique provera (pre
`path = create_config(...)`) ubaci izbor fathera, a upis BotRegistry zameni
raw SQL-om (ORM model je fiksan na `father` šemu):

```python
    from src.godfather.orchestrator import OrchestratorError, pick_father, spawn_father

    father = await pick_father(db_cfg)
    if father is None:
        try:
            await spawn_father(db_cfg)
        except OrchestratorError as exc:
            return {"success": False, "error": str(exc), "code": 503}
        father = await pick_father(db_cfg)
        if father is None:
            return {
                "success": False,
                "error": "nema dostupnog fathera pod limitom",
                "code": 503,
            }
    _, father_url, father_schema = father

    path = create_config(
        bot_id, token, owner_id, template, config_dir,
        extra_sections={"father": {"api_url": father_url}},
    )
```

Zameni postojeći ORM blok upisa (`session.add(BotRegistry(...))` u drugoj
`async with sm() as session:` sekvenci) sa:

```python
    from sqlalchemy import text

    async with sm() as session:
        await session.execute(
            text(
                f'INSERT INTO "{father_schema}".bot_registry '
                "(bot_id, token_encrypted, owner_telegram_id, template, "
                "status, is_active) VALUES (:b, :t, :o, :tp, 'active', 1)"
            ),
            {
                "b": bot_id,
                "t": encrypted,
                "o": owner_id,
                "tp": template,
            },
        )
        await session.commit()
```

(`encrypted` već postoji u funkciji — `raw["bot"]["token_encrypted"]`.)
Import `BotRegistry` iz `src.models.father` ostaje samo ako ga neka druga
funkcija fajla još koristi; inače ukloni (ruff F401).

- [ ] **Step 4: Pokreni publisher + suite**

Run: `.venv/bin/pytest tests/unit/test_publisher_orchestration.py tests/unit/test_bot_publisher.py -q --no-cov | tail -1 && .venv/bin/pytest tests/unit -q --no-cov | tail -1`
Expected: sve passed; pun suite green

- [ ] **Step 5: Commit**

```bash
git add scripts/create_bot.py src/services/bot_publisher.py tests/unit/test_publisher_orchestration.py
git commit -m "feat(f6-8): create_bot bira/spawnuje fathera, piše [father] u child TOML"
```

---

### Task 8: Integration testovi + zatvaranje F6-8

**Files:**
- Create: `tests/integration/test_orchestration_flow.py`
- Modify: `docs/superpowers/backlog.md` (F6-8 → ✅ Zatvoren 2026-08-23)
- Modify: `docs/superpowers/specs/2026-08-23-f6-8-father-orchestracija-design.md` (Status → Realizovano)

**Interfaces:**
- Consumes: sve iz Tasks 1-7; `tests/integration/conftest.py` fixtures (`app_db` — SqliteDbCfg sa ATTACH father/godfather aliasima)
- Produces: ništa (finalna validacija)

- [ ] **Step 1: Napiši integration test**

Interfejs `app_db` fixture-a iz `tests/integration/conftest.py`:
`SimpleNamespace(engine, sm, path, register)` — `register(cfg)` vezuje
`get_sessionmaker(cfg)` za shared engine sa ATTACH `father`/`godfather`
aliasima. Treći alias (`father2`) dodajemo dodatnim listener-om.

```python
# tests/integration/test_orchestration_flow.py
"""F6-8: end-to-end — dva fathera nad jednom bazom, limit prelaz, takeover."""
from __future__ import annotations

from pathlib import Path

import pytest
from aiohttp import web
from sqlalchemy import event, select, text

from src.config import Config
from src.database import get_sessionmaker
from src.godfather import orchestrator as orch
from src.models.godfather import FatherRegistry
from tests.integration.conftest import SqliteDbCfg


def _cfg(path, schema):
    return SqliteDbCfg(
        host="", port=0, user="", password="", db_schema=schema,
        url_override=f"sqlite+aiosqlite:///{path}",
    )


@pytest.fixture
def orch_env(app_db, monkeypatch):
    """Registruje father-cfg na shared engine + treći ATTACH alias + _gf_cfg."""
    cfg = _cfg(app_db.path, "father")
    app_db.register(cfg)

    @event.listens_for(app_db.engine.sync_engine, "connect")
    def _attach_f2(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute(f"ATTACH DATABASE '{app_db.path}' AS father2")
        cur.close()

    fake = Config(**{"bot": {"token_encrypted": "x", "owner_id": 1}})
    fake.godfather.max_bots_per_father = 1
    monkeypatch.setattr(orch, "_gf_cfg", lambda: fake)
    return cfg


async def seed_father(cfg, fid, schema, status="active", port=0):
    sm = get_sessionmaker(cfg)
    async with sm() as s:
        s.add(FatherRegistry(
            father_id=fid, api_key_hash="", status=status,
            port=port or (8001 if schema == "father" else 8040),
            schema_name=schema,
        ))
        await s.commit()


@pytest.mark.asyncio
async def test_limit_overflow_routes_to_second_father(orch_env, tmp_path):
    cfg = orch_env
    from src.services.bot_publisher import create_bot

    await seed_father(cfg, "father1", "father")
    await seed_father(cfg, "father2", "father2")  # rezerva pod limitom

    conf = tmp_path / "conf"
    first = await create_bot(
        "bot-a", "123:AAA", 42, "frizer", "wsl", db_cfg=cfg, config_dir=conf,
    )
    second = await create_bot(
        "bot-b", "123:BBB", 42, "frizer", "wsl", db_cfg=cfg, config_dir=conf,
    )
    assert first["success"] and second["success"]

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        a = (await s.execute(text(
            "SELECT COUNT(*) FROM \"father\".bot_registry WHERE bot_id = 'bot-a'"
        ))).scalar_one()
        b = (await s.execute(text(
            "SELECT COUNT(*) FROM \"father2\".bot_registry WHERE bot_id = 'bot-b'"
        ))).scalar_one()
    assert (a, b) == (1, 1)


@pytest.mark.asyncio
async def test_takeover_end_to_end_via_http(orch_env, tmp_path, monkeypatch):
    """Mrtav father (niko ne sluša port) → 3 health iteracije → takeover na živog.

    Živ father je minimalni aiohttp /health server (TestServer) — pun father
    app startup je pokriven unit testovima i ne testira se ovde da ne bismo
    zavisili od PG config-a razvojne mašine.
    """
    cfg = orch_env
    from aiohttp.test_utils import TestClient, TestServer

    happ = web.Application()
    happ.router.add_get("/health", lambda req: web.json_response({"status": "ok"}))
    client = TestClient(TestServer(happ))
    await client.start_server()
    live_url = str(client.make_url("/")).rstrip("/")
    live_port = live_url.rsplit(":", 1)[1]

    await seed_father(cfg, "father1", "father", port=8099)  # niko ne sluša
    await seed_father(cfg, "father2", "father2", port=int(live_port))

    sm = get_sessionmaker(cfg)
    async with sm() as s:
        await s.execute(text(
            'INSERT INTO "father".bot_registry '
            "(bot_id, token_encrypted, owner_telegram_id, template, status, is_active) "
            "VALUES ('orphan-1', 'tok', 42, 'frizer', 'active', 1)"
        ))
        await s.commit()

    conf = tmp_path / "conf"
    conf.mkdir()
    (conf / "orphan-1.toml").write_text(
        '[bot]\ntoken_encrypted = "x"\nowner_id = 42\n', encoding="utf-8"
    )

    original_ping = orch._ping

    async def smart_ping(url):
        # father2 URL preusmeri ka živom TestServeru:
        return await original_ping(live_url if ":8040" in url else url)

    monkeypatch.setattr(orch, "_ping", smart_ping)
    try:
        for _ in range(3):
            flipped = await orch.check_all_fathers(cfg, config_dir=tmp_path / "conf")
    finally:
        await client.close()

    assert flipped == ["father1"]
    async with sm() as s:
        dead = (await s.execute(
            select(FatherRegistry).where(FatherRegistry.father_id == "father1")
        )).scalar_one()
        assert dead.status == "dead"
        copied = (await s.execute(text(
            "SELECT COUNT(*) FROM \"father2\".bot_registry WHERE bot_id = 'orphan-1'"
        ))).scalar_one()
    assert copied == 1

    import toml as toml_mod

    child = toml_mod.load(conf / "orphan-1.toml")
    assert child["father"]["api_url"].endswith(str(int(live_port)))
```

- [ ] **Step 2: Pokreni**

Run: `.venv/bin/pytest tests/integration/test_orchestration_flow.py -q --no-cov | tail -1`
Expected: `2 passed`

- [ ] **Step 3: Pun suite + ruff**

Run: `.venv/bin/pytest tests -q --no-cov | tail -1 && .venv/bin/ruff check .`
Expected: sve passed, ruff clean

- [ ] **Step 4: Zatvori backlog + spec status**

`docs/superpowers/backlog.md` — red F6-8:

```markdown
| F6-8 | Father Bot orkestracija (kreiranje pri limitu, takeover) | Nizak | ✅ Zatvoren 2026-08-23 |
```

Spec Status sekcija:

```markdown
Status: Realizovano (2026-08-23, main)
```

- [ ] **Step 5: Commit**

```bash
git add tests/integration/test_orchestration_flow.py docs/superpowers/backlog.md docs/superpowers/specs/2026-08-23-f6-8-father-orchestracija-design.md
git commit -m "test(f6-8): integration — limit prelaz na drugog fathera + takeover e2e; backlog zatvoren"
```

---

## Self-review beleške

- Spec pokriće: §1 → Task 1; §2 → Task 2+3; §3 → Task 4+7; §4 → Task 5; §5 → Task 6; §6 edge slučajevi pokriveni unit testovima (spawn fail, nema fathera 503, TOML bez [father], zauzet port); §7 → Task 8. Van opsega se ne dodiruje.
- Tipovi konzistentni: `pick_father -> tuple[str, str, str] | None` koriste Tasks 6 i 7; `spawn_father -> dict` ključevi `father_id/api_url/db_schema` isti u Tasks 5-8.
- Svesna devijacija od spec teksta: `takeover` i `update_child_father_url` primaju `config_dir` parametar (spec kaže `config/<bot_id>.toml` relativno) — potreban za testabilnost, default zadržava spec ponašanje.
