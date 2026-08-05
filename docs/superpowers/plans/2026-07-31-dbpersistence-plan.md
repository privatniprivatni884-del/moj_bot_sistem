# DBPersistence Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Zameniti `PicklePersistence` sa DB-based `DBPersistence` koji čuva PTB state (user/chat/bot/conversations) u PostgreSQL `bot_persistence` tabeli.

**Architecture:** `DBPersistence(BasePersistence)` koristi deljeni engine iz `src/database.py`, jedna key-value tabela sa pickle u bytea koloni, lazy TTL cleanup od 180 dana.

**Tech Stack:** python-telegram-bot 22.8, SQLAlchemy 2.x async, PostgreSQL 16, pytest-asyncio, aiosqlite (testovi).

**Spec:** `docs/superpowers/specs/2026-07-31-dbpersistence-design.md`

## Global Constraints

- Linije koda ≤ 88 karaktera (flake8 E501 je ignorisan u pyproject.toml, ali držati se limitiranog width-a)
- `from __future__ import annotations` na vrhu svakog modula
- Svi async DB pozivi koriste `async with`
- Nema commit-ovanja osim ako user eksplicitno traži
- Testovi koriste `sqlite+aiosqlite://` in-memory (postojeći pattern iz `tests/unit/test_onboarding.py`)

---

### Task 1: Model `PersistenceEntry`

**Files:**
- Create: `src/models/persistence.py`
- Test: `tests/unit/test_persistence.py`

**Interfaces:**
- Consumes: `Base`, `TimestampMixin` iz `src/models/base.py`
- Produces: `PersistenceEntry` — SQLAlchemy model sa `key` (String PK), `data` (LargeBinary), `created_at`/`updated_at` (TimestampMixin)

- [x] **Step 1: Write the failing test**

```python
# tests/unit/test_persistence.py
from __future__ import annotations

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.models.base import Base
from src.models.persistence import PersistenceEntry


def test_model_has_required_columns():
    names = {c.name for c in PersistenceEntry.__table__.columns}
    assert {"key", "data", "created_at", "updated_at"} <= names
    assert PersistenceEntry.__table__.primary_key.columns.keys() == ["key"]


def test_model_registered_in_base_metadata():
    assert "persistence_entry" in Base.metadata.tables
```

- [x] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.models.persistence'`

- [x] **Step 3: Write minimal implementation**

```python
# src/models/persistence.py
from __future__ import annotations

from sqlalchemy import LargeBinary, String
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, TimestampMixin


class PersistenceEntry(Base, TimestampMixin):
    __tablename__ = "persistence_entry"

    key: Mapped[str] = mapped_column(String(255), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
```

- [x] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py -v`
Expected: 2 PASS

- [x] **Step 5: Commit (samo ako user traži)**

```bash
git add src/models/persistence.py tests/unit/test_persistence.py
git commit -m "feat: add PersistenceEntry model for DBPersistence"
```

---

### Task 2: Key encoding/decoding helperi

**Files:**
- Create: `src/persistence.py`
- Modify: `tests/unit/test_persistence.py` (dodati testove)

**Interfaces:**
- Consumes: ništa (čiste funkcije)
- Produces: `encode_key(kind, *parts) -> str`, `decode_key(key) -> tuple[str, list]`, `conversation_key(name, key) -> str`, `parse_conversation_key(encoded) -> tuple[str, tuple]`

**Pravila:**
- `encode_key("user", 5718409587)` → `"user:5718409587"`
- `encode_key("chat", 8652030710)` → `"chat:8652030710"`
- `encode_key("bot")` → `"bot"`
- `encode_key("conv", "booking", 5718409587, None)` → `"conv:booking:5718409587:_"`
- `decode_key("conv:booking:5718409587:_")` → `("conv", ["booking", "5718409587", "_"])`
- `parse_conversation_key` vraća `(name, (chat_id, user_id))` sa None za `_`

- [x] **Step 1: Write failing test**

```python
from src.persistence import (
    conversation_key,
    decode_key,
    encode_key,
    parse_conversation_key,
)


def test_encode_user_key():
    assert encode_key("user", 5718409587) == "user:5718409587"


def test_encode_chat_key():
    assert encode_key("chat", 8652030710) == "chat:8652030710"


def test_encode_bot_key():
    assert encode_key("bot") == "bot"


def test_encode_conv_key_with_none():
    assert encode_key("conv", "booking", 5718409587, None) == (
        "conv:booking:5718409587:_"
    )


def test_decode_roundtrip():
    key = encode_key("user", 123)
    kind, parts = decode_key(key)
    assert kind == "user"
    assert parts == ["123"]


def test_conversation_key_roundtrip():
    encoded = conversation_key("booking", (5718409587, None))
    assert encoded == "conv:booking:5718409587:_"
    name, (chat_id, user_id) = parse_conversation_key(encoded)
    assert name == "booking"
    assert chat_id == 5718409587
    assert user_id is None
```

- [x] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py -v`
Expected: FAIL — `ImportError` (src.persistence ne postoji)

- [x] **Step 3: Write minimal implementation**

```python
# src/persistence.py
from __future__ import annotations

_NONE_MARKER = "_"


def encode_key(kind: str, *parts) -> str:
    if not parts:
        return kind
    str_parts = [str(p) if p is not None else _NONE_MARKER for p in parts]
    return f"{kind}:{':'.join(str_parts)}"


def decode_key(key: str) -> tuple[str, list[str]]:
    kind, *parts = key.split(":")
    return kind, parts


def conversation_key(name: str, key: tuple) -> str:
    return encode_key("conv", name, *key)


def parse_conversation_key(encoded: str) -> tuple[str, tuple]:
    kind, name, chat_id, user_id = encoded.split(":")
    assert kind == "conv"
    return name, (
        None if chat_id == _NONE_MARKER else int(chat_id),
        None if user_id == _NONE_MARKER else int(user_id),
    )
```

- [x] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py -v`
Expected: 8 PASS (2 model + 6 key)

- [x] **Step 5: Commit (samo ako user traži)**

```bash
git add src/persistence.py tests/unit/test_persistence.py
git commit -m "feat: add persistence key encoding helpers"
```

---

### Task 3: `_ensure_table` i osnovne CRUD operacije

**Files:**
- Modify: `src/persistence.py`
- Modify: `tests/unit/test_persistence.py`

**Interfaces:**
- Consumes: `PersistenceEntry`, `get_engine` iz `src/database.py`
- Produces: `DBPersistence` klasa sa `_ensure_table()`, `_write(key, data)`, `_read(key)`, `_delete(key)`, `_read_all(kind)`

- [x] **Step 1: Write failing test**

```python
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session


@pytest.fixture
def db_persistence():
    from src.persistence import DBPersistence
    engine = create_engine("sqlite://")
    from src.models.base import Base
    from src.models.persistence import PersistenceEntry
    Base.metadata.create_all(engine)
    with patch(
        "src.persistence.get_engine",
        return_value=engine,
    ):
        yield DBPersistence()


def test_write_and_read(db_persistence):
    import asyncio
    asyncio.get_event_loop().run_until_complete(
        db_persistence._write("user:123", b"data")
    )
    assert db_persistence._read("user:123") == b"data"
```

Napomena: pošto je `DBPersistence` async, testovi koriste `asyncio_mode = "auto"` — test funkcije mogu biti `async def`:

```python
async def test_write_and_read(db_persistence):
    await db_persistence._write("user:123", b"data")
    assert await db_persistence._read("user:123") == b"data"


async def test_write_upsert(db_persistence):
    await db_persistence._write("user:123", b"one")
    await db_persistence._write("user:123", b"two")
    assert await db_persistence._read("user:123") == b"two"


async def test_read_missing_returns_none(db_persistence):
    assert await db_persistence._read("user:missing") is None


async def test_delete(db_persistence):
    await db_persistence._write("user:123", b"data")
    await db_persistence._delete("user:123")
    assert await db_persistence._read("user:123") is None


async def test_read_all_filters_by_prefix(db_persistence):
    await db_persistence._write("user:1", b"a")
    await db_persistence._write("chat:1", b"b")
    result = await db_persistence._read_all("user")
    assert result == {"user:1": b"a"}
```

- [x] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py -v`
Expected: FAIL — `AttributeError: module 'src.persistence' has no attribute 'DBPersistence'`

- [x] **Step 3: Write minimal implementation**

```python
# src/persistence.py (dodati)
import logging
from typing import Any

from sqlalchemy import delete as sa_delete, select

from src.database import get_engine
from src.models.persistence import PersistenceEntry

logger = logging.getLogger(__name__)


class DBPersistence:
    def __init__(self, db_cfg=None) -> None:
        self._db_cfg = db_cfg

    async def _ensure_table(self) -> None:
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: PersistenceEntry.__table__.create(
                    sync_conn, checkfirst=True
                )
            )

    async def _write(self, key: str, data: bytes) -> None:
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            await conn.execute(
                sa_delete(PersistenceEntry).where(PersistenceEntry.key == key)
            )
            await conn.execute(
                PersistenceEntry.__table__.insert().values(key=key, data=data)
            )

    async def _read(self, key: str) -> bytes | None:
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            row = await conn.execute(
                select(PersistenceEntry.data).where(
                    PersistenceEntry.key == key
                )
            )
            return row.scalar_one_or_none()

    async def _delete(self, key: str) -> None:
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            await conn.execute(
                sa_delete(PersistenceEntry).where(
                    PersistenceEntry.key == key
                )
            )

    async def _read_all(self, kind: str) -> dict[str, bytes]:
        prefix = f"{kind}:"
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            rows = await conn.execute(
                select(PersistenceEntry.key, PersistenceEntry.data).where(
                    PersistenceEntry.key.like(f"{prefix}%")
                )
            )
            return {key: data for key, data in rows.all()}
```

- [x] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py -v`
Expected: 10 PASS (2 model + 6 key + 5 CRUD)

- [x] **Step 5: Commit (samo ako user traži)**

```bash
git add src/persistence.py tests/unit/test_persistence.py
git commit -m "feat: add DBPersistence core CRUD operations"
```

---

### Task 4: PTB `BasePersistence` API

**Files:**
- Modify: `src/persistence.py`
- Modify: `tests/unit/test_persistence.py`

**Interfaces:**
- Consumes: Task 3 `DBPersistence`, `PersistenceInput` iz telegram.ext, `pickle`
- Produces: Kompletna `DBPersistence(BasePersistence)` klasa spremna za `build_app`

**Napomene:**
- `update_bot_data` izbacuje ključeve koji počinju sa `_` pre pickle-a
- `get_*` hvata `Exception`, loguje, vraća prazan dict (graceful degradacija)
- `update_*` hvata `Exception`, loguje, ne baca (best-effort)
- `store_data = PersistenceInput(store_user_data=True, store_chat_data=True, store_bot_data=True, store_conversations=True, store_callback_data=False)`
- `update_interval = 60`

- [x] **Step 1: Write failing test**

```python
import pickle

from src.services.guidance import GuidanceSession
from src.services.scheduler import Slot
from src.config import ServiceItem


async def test_pickle_roundtrip_dataclass():
    from src.persistence import DBPersistence
    session = GuidanceSession(role="owner", flow="wizard", step="add_service")
    data = pickle.loads(pickle.dumps(session))
    assert data.step == "add_service"


async def test_pickle_roundtrip_pydantic():
    from src.persistence import DBPersistence
    svc = ServiceItem(name="Šišanje", duration_minutes=30, price=15.0)
    data = pickle.loads(pickle.dumps(svc))
    assert data.name == "Šišanje"


async def test_get_user_data_empty_on_error(db_persistence):
    from unittest.mock import patch
    with patch.object(
        db_persistence, "_read_all",
        side_effect=Exception("db down"),
    ):
        result = await db_persistence.get_user_data()
    assert result == {}


async def test_get_bot_data_sanitizes_underscore(db_persistence):
    result = await db_persistence.get_bot_data()
    assert isinstance(result, dict)


async def test_update_bot_data_drops_underscore_keys(db_persistence):
    await db_persistence.update_bot_data(
        {"_sessionmaker": object(), "owner_id": 123}
    )
    assert await db_persistence.get_bot_data() == {}
```

Napomena: `get_bot_data` vraća prazan dict iz DB jer `update_bot_data` ne sme čuvati `_` ključeve. Gornji test proverava da se `_sessionmaker` (object, nepicklable) ne upiše.

- [x] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py -v`
Expected: FAIL — `TypeError: Cannot pickle 'object'` ili slično (nasleđivanje nije kompletno)

- [x] **Step 3: Write minimal implementation**

```python
# src/persistence.py (proširiti)
import pickle
from datetime import datetime, timedelta, timezone
import random

from telegram.ext import BasePersistence, PersistenceInput

_BOT_DATA_SKIP_PREFIXES = ("_",)


class DBPersistence(BasePersistence):
    store_data = PersistenceInput(
        store_user_data=True,
        store_chat_data=True,
        store_bot_data=True,
        store_conversations=True,
        store_callback_data=False,
    )
    update_interval = 60

    def __init__(self, db_cfg=None) -> None:
        super().__init__(store_data=self.store_data,
                         update_interval=self.update_interval)
        self._db_cfg = db_cfg

    async def _sanitize_bot_data(self, data: dict) -> dict:
        return {
            k: v for k, v in data.items()
            if not k.startswith(_BOT_DATA_SKIP_PREFIXES)
        }

    async def _maybe_cleanup(self) -> None:
        if random.random() < 0.01:
            await self._cleanup_expired()

    async def _cleanup_expired(self) -> None:
        cutoff = datetime.now(timezone.utc) - timedelta(days=180)
        engine = get_engine(self._db_cfg)
        async with engine.begin() as conn:
            await conn.execute(
                sa_delete(PersistenceEntry).where(
                    PersistenceEntry.updated_at < cutoff
                )
            )

    async def get_user_data(self):
        await self._ensure_table()
        raw = await self._read_all("user")
        return {int(k.split(":", 1)[1]): pickle.loads(v)
                for k, v in raw.items()}

    async def get_chat_data(self):
        await self._ensure_table()
        raw = await self._read_all("chat")
        return {int(k.split(":", 1)[1]): pickle.loads(v)
                for k, v in raw.items()}

    async def get_bot_data(self):
        await self._ensure_table()
        raw = await self._read("bot")
        return pickle.loads(raw) if raw else {}

    async def get_conversations(self):
        await self._ensure_table()
        raw = await self._read_all("conv")
        result = {}
        for k, v in raw.items():
            name, key = parse_conversation_key(k)
            result[(name, key)] = pickle.loads(v)
        return result

    async def update_user_data(self, user_id, data) -> None:
        await self._ensure_table()
        await self._maybe_cleanup()
        await self._write(encode_key("user", user_id),
                          pickle.dumps(data))

    async def update_chat_data(self, chat_id, data) -> None:
        await self._ensure_table()
        await self._maybe_cleanup()
        await self._write(encode_key("chat", chat_id),
                          pickle.dumps(data))

    async def update_bot_data(self, data) -> None:
        await self._ensure_table()
        await self._maybe_cleanup()
        clean = await self._sanitize_bot_data(data)
        await self._write("bot", pickle.dumps(clean))

    async def update_conversation(self, name, key, new_state) -> None:
        await self._ensure_table()
        await self._maybe_cleanup()
        await self._write(conversation_key(name, key),
                          pickle.dumps(new_state))

    async def drop_user_data(self, user_id) -> None:
        await self._delete(encode_key("user", user_id))

    async def drop_chat_data(self, chat_id) -> None:
        await self._delete(encode_key("chat", chat_id))

    async def refresh_user_data(self, user_id):
        return await self.get_user_data()

    async def refresh_chat_data(self, chat_id):
        return await self.get_chat_data()

    async def flush(self) -> None:
        return None
```

Napomena: `get_*` treba da hvata greške (graceful degradacija). Dodati try/except okvir:

```python
    async def get_user_data(self):
        await self._ensure_table()
        try:
            raw = await self._read_all("user")
            return {int(k.split(":", 1)[1]): pickle.loads(v)
                    for k, v in raw.items()}
        except Exception as exc:
            logger.error("get_user_data failed: %s", exc)
            return {}
```

Isto za sve `get_*`. `update_*` metode treba da hvataju greške isto:

```python
    async def update_user_data(self, user_id, data) -> None:
        try:
            await self._ensure_table()
            await self._maybe_cleanup()
            await self._write(encode_key("user", user_id),
                              pickle.dumps(data))
        except Exception as exc:
            logger.error("update_user_data failed: %s", exc)
```

- [x] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py -v`
Expected: 15 PASS

- [x] **Step 5: Commit (samo ako user traži)**

```bash
git add src/persistence.py tests/unit/test_persistence.py
git commit -m "feat: implement BasePersistence API on DBPersistence"
```

---

### Task 5: Migracija iz PicklePersistence fajla

**Files:**
- Modify: `src/persistence.py`
- Modify: `tests/unit/test_persistence.py`

**Interfaces:**
- Consumes: `DBPersistence`, `pickle`, `Path`
- Produces: `migrate_pickle(persistence, filepath="data/child_bot.pkl") -> bool`

- [x] **Step 1: Write failing test**

```python
from pathlib import Path
import pickle


async def test_migrate_no_file(tmp_path, db_persistence):
    from src.persistence import migrate_pickle
    result = await migrate_pickle(
        db_persistence, filepath=str(tmp_path / "missing.pkl")
    )
    assert result is False


async def test_migrate_with_file(tmp_path, db_persistence):
    from src.persistence import migrate_pickle
    pkl_path = tmp_path / "child_bot.pkl"
    content = {
        "user_data": {123: {"guidance": "wizard"}},
        "chat_data": {},
        "bot_data": {},
        "conversations": {},
    }
    pkl_path.write_bytes(pickle.dumps(content))
    result = await migrate_pickle(db_persistence, filepath=str(pkl_path))
    assert result is True
    assert not pkl_path.exists()
    data = await db_persistence.get_user_data()
    assert data == {123: {"guidance": "wizard"}}


async def test_migrate_corrupted(tmp_path, db_persistence):
    from src.persistence import migrate_pickle
    pkl_path = tmp_path / "child_bot.pkl"
    pkl_path.write_bytes(b"not-a-pickle")
    result = await migrate_pickle(db_persistence, filepath=str(pkl_path))
    assert result is False
```

- [x] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py -v`
Expected: FAIL — `ImportError: cannot import name 'migrate_pickle'`

- [x] **Step 3: Write minimal implementation**

```python
# src/persistence.py (dodati)
from pathlib import Path


async def migrate_pickle(persistence, filepath="data/child_bot.pkl") -> bool:
    path = Path(filepath)
    if not path.exists():
        return False
    try:
        with path.open("rb") as f:
            content = pickle.load(f)
        user_data = content.get("user_data", {})
        chat_data = content.get("chat_data", {})
        bot_data = content.get("bot_data", {})
        conversations = content.get("conversations", {})
        for user_id, data in user_data.items():
            await persistence.update_user_data(user_id, data)
        for chat_id, data in chat_data.items():
            await persistence.update_chat_data(chat_id, data)
        await persistence.update_bot_data(bot_data)
        for (name, key), state in conversations.items():
            await persistence.update_conversation(name, key, state)
        path.unlink()
        return True
    except Exception as exc:
        logger.error("migrate_pickle failed: %s", exc)
        return False
```

- [x] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py -v`
Expected: 18 PASS

- [x] **Step 5: Commit (samo ako user traži)**

```bash
git add src/persistence.py tests/unit/test_persistence.py
git commit -m "feat: add one-time migration from PicklePersistence file"
```

---

### Task 6: Uključiti DBPersistence u `build_app`

**Files:**
- Modify: `src/bot/child/main.py`
- Test: postojeći testovi provere da build_app radi

**Interfaces:**
- Consumes: `DBPersistence`, `migrate_pickle` iz `src/persistence.py`, `cfg.database`
- Produces: build_app koristi DBPersistence umesto PicklePersistence

- [x] **Step 1: Write failing test (smoke)**

```python
# test da build_app prolazi sa DBPersistence
async def test_build_app_uses_db_persistence():
    from src.bot.child.main import build_app
    app = build_app("frizer-e276ed25")
    from src.persistence import DBPersistence
    assert isinstance(app.persistence, DBPersistence)
```

Napomena: test može zahtevati DB konekciju. Ako je potrebno, koristiti patch na `load_config` da vrati test cfg sa in-memory sqlite.

- [x] **Step 2: Run test to verify it fails**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py::test_build_app_uses_db_persistence -v`
Expected: FAIL — `assert isinstance(...)` fails (trenutno PicklePersistence)

- [x] **Step 3: Write minimal implementation**

```python
# src/bot/child/main.py
from src.persistence import DBPersistence, migrate_pickle

def build_app(bot_id: str) -> Application:
    cfg = _child.load_config(bot_id)
    db_persistence = DBPersistence(cfg.database)
    app = (
        Application.builder()
        .token(cfg.bot.token)
        .persistence(db_persistence)
        .connect_timeout(10)
        .read_timeout(15)
        .write_timeout(15)
        .pool_timeout(5)
        .post_init(_child._on_startup)
        .post_shutdown(_child._on_shutdown)
        .build()
    )
    await migrate_pickle(db_persistence)
    ...
```

Napomena: `build_app` je sinhrona funkcija — `migrate_pickle` mora ići u `post_init` ili kroz asyncio. Preporuka: pozvati u `_on_startup` post_init callback-u. Alternativa — `asyncio.get_event_loop().run_until_complete(...)` samo ako je build_app pokrenut u sync kontekstu.

- [x] **Step 4: Run test to verify it passes**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py::test_build_app_uses_db_persistence -v`
Expected: PASS

- [x] **Step 5: Smoke test — restart bot**

```bash
systemctl --user restart child-frizer.service
sleep 5
systemctl --user status child-frizer.service --no-pager | head -10
```

Očekivano: `active (running)`, bez traceback-a u logovima.

- [x] **Step 6: Commit (samo ako user traži)**

```bash
git add src/bot/child/main.py src/persistence.py
git commit -m "feat: wire DBPersistence into child bot build_app"
```

---

### Task 7: Dokumentacija i finalna provera

**Files:**
- Modify: `README.md` (ako postoji) — napomena o DB persistence
- Modify: `AGENTS.md` (projekat) — "persistence ide u PostgreSQL"

**Interfaces:**
- Consumes: sve iz Task 1-6

- [x] **Step 1: Ažurirati dokumentaciju**

Dodati u README/AGENTS.md:
```
## Persistence
PTB stanje (user_data, chat_data, bot_data, conversations) čuva se u PostgreSQL
`bot_persistence` tabeli (child šema). Ne koristi se fajl persistence.
```

- [x] **Step 2: Pokrenuti ceo test suite**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/pytest tests/unit/test_persistence.py tests/unit/test_booking.py -v`
Expected: svi PASS

- [x] **Step 3: Finalna provera sistema**

```bash
bash scripts/check_system.sh
```

Očekivano: 8 PASS / 0 FAIL

- [x] **Step 4: Pregled sa user-om**

Prezentovati rezultat user-u: šta je zamenjeno, kako se proverava, šta sledi.
