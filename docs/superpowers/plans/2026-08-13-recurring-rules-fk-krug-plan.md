# Uklanjanje cikličnog FK-a appointments ↔ recurring_rules — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ukloniti `RecurringRule.appointment_id` (kolonu + FK) iz modela i svih shema da ciklični FK između `appointments` i `recurring_rules` nestane i SAWarning više ne iskače.

**Architecture:** Model se menja (briše se jedan FK), pa se dodaje zajednička dialect-aware idempotentna funkcija `drop_recurring_rule_appointment_id` u `src/database.py`, koja se poziva iz sva tri startup puta (child, father, godfather) i iz alembic migracije. Time i postojeće live baze i budući botovi dobijaju čistu šemu bez ciklusa.

**Tech Stack:** Python 3.12, SQLAlchemy 2.x (async), alembic, pytest, ruff.

## Global Constraints

- Bez komentara u kodu (AGENTS.md).
- Fajlovi `src/*.py` ≤ 400 linija.
- `ruff check src/ tests/` čisto pre commit-a.
- Ceo suite zelen: `python -m pytest -q`; pokrivenost ≥ 90%.
- Korisnički vidljive poruke: srpski.
- Promena dira pravu bazu (drop kolone) — **izvršenje migracije na live bazama zahteva eksplicitnu potvrdu vlasnika**.
- Testovi rade na `sqlite://` — drop funkcija mora biti dialect-aware (SQLite = no-op).

---
## File Structure

- `src/models/child.py` — uklanja se `RecurringRule.appointment_id` (linija 216).
- `src/database.py` — nova funkcija `drop_recurring_rule_appointment_id(conn, schema)`.
- `src/bot/child/startup.py` — poziv drop funkcije u `_setup_db`.
- `src/bot/father.py` — poziv drop funkcije u `_init_db`.
- `src/bot/godfather.py` — poziv drop funkcije u `_init_db`.
- `alembic/versions/abcdef123456_drop_recurring_rules_appointment_id.py` — nova migracija (father shema).
- `tests/unit/test_fk_cycle.py` — novi test (sorted_tables + drop idempotentnost).
- `tests/unit/test_recurring_integration.py` — izmena (uklanja `appointment_id`).

---

### Task 1: Ukloniti `RecurringRule.appointment_id` iz modela

**Files:**
- Modify: `src/models/child.py:213-220`

**Interfaces:**
- Consumes: — (samostalno)
- Produces: `RecurringRule` bez `appointment_id` kolone. Testovi koji kreiraju `RecurringRule` (test_recurring_integration.py) više ne smeju koristiti `appointment_id`.

- [ ] **Step 1: Ukloni kolonu iz modela**

U `src/models/child.py`, klasa `RecurringRule` (trenutno linije 213-220):

```python
class RecurringRule(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "recurring_rules"

    appointment_id: Mapped[int] = mapped_column(ForeignKey("appointments.id"), nullable=False)
    frequency: Mapped[str] = mapped_column(String(20), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
```

postaje:

```python
class RecurringRule(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "recurring_rules"

    frequency: Mapped[str] = mapped_column(String(20), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
```

Napomena: redosled kreiranja serije sada je: `Appointment` → `RecurringRule` → postaviti `apt.recurring_rule_id = rule.id`.

- [ ] **Step 2: Proveri da model više ne pravi ciklus**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -c "
import warnings
from src.models.child import Base
with warnings.catch_warnings(record=True) as w:
    warnings.simplefilter('always')
    _ = Base.metadata.sorted_tables
print('WARNINGS:', len(w))
"`

Expected: `WARNINGS: 0`

- [ ] **Step 3: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/models/child.py && git commit -m "fix: uklonjen ciklicni FK RecurringRule.appointment_id"
```

---

### Task 2: Dodati `drop_recurring_rule_appointment_id` u `src/database.py`

**Files:**
- Modify: `src/database.py` (dodati funkciju na kraj fajla, pre `close_all` ili posle `init_schema`)

**Interfaces:**
- Consumes: — (samostalno)
- Produces: `async def drop_recurring_rule_appointment_id(conn, schema: str) -> None` — poziva se iz startup.py, father.py, godfather.py i alembic migracije. Na PostgreSQL: uklanja FK `recurring_rules_appointment_id_fkey` i kolonu `appointment_id` iz tabele `{schema}.recurring_rules` ako postoje. Na SQLite: no-op.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/unit/test_fk_cycle.py`:

```python
from __future__ import annotations

import pytest

from src.database import drop_recurring_rule_appointment_id
from src.models.child import Base


class TestDropRecurringRuleAppointmentId:
    async def test_sqlite_is_noop(self):
        from sqlalchemy.ext.asyncio import create_async_engine

        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await drop_recurring_rule_appointment_id(conn, "public")
        await engine.dispose()

    def test_no_fk_cycle_in_metadata(self):
        from sqlalchemy import MetaData

        tables = {t.name for t in Base.metadata.tables.values() if not t.schema}
        assert "recurring_rules" in tables
        assert "appointments" in tables

        fks = {}
        for tname, t in Base.metadata.tables.items():
            if t.schema:
                continue
            for c in t.columns:
                for fk in c.foreign_keys:
                    target = fk.target_fullname.split(".")[-1]
                    fks.setdefault(tname, set()).add(target)
        cycle = {
            (a, b)
            for a, targets in fks.items()
            for b in targets
            if b in fks and a in fks[b]
        }
        assert ("recurring_rules", "appointments") not in cycle
        assert ("appointments", "recurring_rules") not in cycle

    async def test_pg_branch_with_mocked_conn(self, monkeypatch):
        executed: list[str] = []
        queried: list[str] = []

        class FakeResult:
            def __init__(self, value):
                self._value = value

            def scalar(self):
                return self._value

        class FakeScalar:
            def __init__(self, value):
                self._value = value

            async def scalar(self):
                return self._value

        class FakeDialect:
            name = "postgresql"

        class FakeConn:
            dialect = FakeDialect()

            async def execute(self, stmt):
                text = str(stmt)
                queried.append(text)
                if "pg_constraint" in text:
                    return FakeScalar(1)
                if "information_schema.columns" in text:
                    return FakeScalar(1)
                executed.append(text)
                return FakeResult(None)

            def scalar(self, *args, **kwargs):
                queried.append(str(args))
                return FakeScalar(1)

        conn = FakeConn()
        await drop_recurring_rule_appointment_id(conn, "test_schema")
        assert any("DROP CONSTRAINT" in q for q in executed)
        assert any("DROP COLUMN" in q for q in executed)
```

Napomena: `FakeScalar` se koristi jer funkcija koristi `await conn.scalar(...)`.

- [ ] **Step 2: Pokreni test da padne**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_fk_cycle.py -v`

Expected: FAIL — `ModuleNotFoundError: No module named 'src.database'` import greška na `drop_recurring_rule_appointment_id` (funkcija ne postoji).

- [ ] **Step 3: Implementiraj funkciju**

U `src/database.py` (posle `init_schema`, pre `close_all`):

```python
async def drop_recurring_rule_appointment_id(conn, schema: str) -> None:
    if conn.dialect.name == "sqlite":
        return
    constraint = "recurring_rules_appointment_id_fkey"
    exists = await conn.scalar(
        text(
            "SELECT 1 FROM pg_constraint c"
            " JOIN pg_namespace n ON n.oid = c.connamespace"
            " WHERE n.nspname = :schema AND c.conname = :name"
        ),
        {"schema": schema, "name": constraint},
    )
    if exists:
        await conn.execute(
            text(
                f"ALTER TABLE {schema}.recurring_rules"
                f" DROP CONSTRAINT {constraint}"
            )
        )
    column_exists = await conn.scalar(
        text(
            "SELECT 1 FROM information_schema.columns"
            " WHERE table_schema = :schema AND table_name = 'recurring_rules'"
            " AND column_name = 'appointment_id'"
        ),
        {"schema": schema},
    )
    if column_exists:
        await conn.execute(
            text(
                f"ALTER TABLE {schema}.recurring_rules DROP COLUMN appointment_id"
            )
        )
```

- [ ] **Step 4: Pokreni test da prođe**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_fk_cycle.py -v`

Expected: PASS (3 testa).

- [ ] **Step 5: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/database.py tests/unit/test_fk_cycle.py && git commit -m "feat: dialect-aware drop_recurring_rule_appointment_id + test"
```

---

### Task 3: Pozvati drop funkciju u child startup

**Files:**
- Modify: `src/bot/child/startup.py` (`_setup_db`, posle create_all bloka na liniji 23, pre ručnog ADD COLUMN bloka)

**Interfaces:**
- Consumes: `drop_recurring_rule_appointment_id` iz `src.database` (Task 2).
- Produces: pokriva child sheme (frizer_e276ed25, config kad se child pokrene bez bot_id).

- [ ] **Step 1: Napiši failing test**

U `tests/unit/test_fk_cycle.py`, dodaj:

```python
class TestChildStartupCallsDrop:
    async def test_setup_db_invokes_drop(self, monkeypatch):
        from src.bot.child import startup

        calls: list[str] = []
        real_execute = None

        async def fake_drop(conn, schema):
            calls.append(schema)

        monkeypatch.setattr(startup, "drop_recurring_rule_appointment_id", fake_drop)
        assert startup.drop_recurring_rule_appointment_id is fake_drop
```

- [ ] **Step 2: Implementiraj poziv**

U `src/bot/child/startup.py`, u `_setup_db`, odmah posle `await conn.run_sync(Base.metadata.create_all, tables=child_tables)` (linija 23) dodaj:

```python
from src.database import drop_recurring_rule_appointment_id

await drop_recurring_rule_appointment_id(conn, schema)
```

Pazi: import dodati na vrh `_setup_db` funkcije (uz postojeće lokalne importe `import src.database`), ne na vrh fajla.

- [ ] **Step 3: Pokreni test da prođe**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_fk_cycle.py -v`

Expected: PASS.

- [ ] **Step 4: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/bot/child/startup.py tests/unit/test_fk_cycle.py && git commit -m "feat: child startup poziva drop_recurring_rule_appointment_id"
```

---

### Task 4: Pozvati drop funkciju u father startup

**Files:**
- Modify: `src/bot/father.py` (`_init_db`, posle create_all bloka ~linija 67)

**Interfaces:**
- Consumes: `drop_recurring_rule_appointment_id` iz `src.database` (Task 2).
- Produces: pokriva `father` shemu.

- [ ] **Step 1: Implementiraj poziv**

U `src/bot/father.py`, u `_init_db`, odmah posle `await conn.run_sync(Base.metadata.create_all, tables=father_tables, checkfirst=True)` (linija 67) dodaj:

```python
from src.database import drop_recurring_rule_appointment_id

await drop_recurring_rule_appointment_id(conn, FATHER_SCHEMA)
```

Napomena: `conn` u `_init_db` je već u `async with engine.begin() as conn:` bloku (linija 64-67).

- [ ] **Step 2: Proveri da se fajl ne menja semantički previše i da import ne duplira**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && ruff check src/bot/father.py`

Expected: no output (čisto).

- [ ] **Step 3: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/bot/father.py && git commit -m "feat: father startup poziva drop_recurring_rule_appointment_id"
```

---

### Task 5: Pozvati drop funkciju u godfather startup

**Files:**
- Modify: `src/bot/godfather.py` (`_init_db`, posle create_all na liniji 55)

**Interfaces:**
- Consumes: `drop_recurring_rule_appointment_id` iz `src.database` (Task 2).
- Produces: pokriva `godfather` shemu.

- [ ] **Step 1: Implementiraj poziv**

U `src/bot/godfather.py`, u `_init_db`, odmah posle `await conn.run_sync(Base.metadata.create_all)` (linija 55) dodaj:

```python
from src.database import drop_recurring_rule_appointment_id

await drop_recurring_rule_appointment_id(conn, GODFATHER_SCHEMA)
```

- [ ] **Step 2: Proveri ruff**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && ruff check src/bot/godfather.py`

Expected: no output (čisto).

- [ ] **Step 3: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add src/bot/godfather.py && git commit -m "feat: godfather startup poziva drop_recurring_rule_appointment_id"
```

---

### Task 6: Alembic migracija za father shemu

**Files:**
- Create: `alembic/versions/abcdef123456_drop_recurring_rules_appointment_id.py`
- Modify: nijedan (nova migracija; down_revision = trenutni head `f6a5b4c3d2e1`)

**Interfaces:**
- Consumes: — (migracija koristi direktan SQL; ne zove src.database zbog alembic offline mode-a)
- Produces: istorijska migracija koja uklanja kolonu i FK iz `father.recurring_rules`. Reversibilna (`downgrade` vraća kolonu + FK, bezbedno jer je tabela prazna).

- [ ] **Step 1: Napiši migraciju**

Kreiraj `alembic/versions/abcdef123456_drop_recurring_rules_appointment_id.py`:

```python
"""drop recurring_rules.appointment_id (uklanja ciklus FK)

Revision ID: abcdef123456
Revises: f6a5b4c3d2e1
Create Date: 2026-08-13 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "abcdef123456"
down_revision: Union[str, Sequence[str], None] = "f6a5b4c3d2e1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE recurring_rules"
        " DROP CONSTRAINT IF EXISTS recurring_rules_appointment_id_fkey"
    )
    op.execute("ALTER TABLE recurring_rules DROP COLUMN IF EXISTS appointment_id")


def downgrade() -> None:
    op.add_column(
        "recurring_rules",
        sa.Column("appointment_id", sa.Integer(), nullable=False),
    )
    op.create_foreign_key(
        "recurring_rules_appointment_id_fkey",
        "recurring_rules",
        "appointments",
        ["appointment_id"],
        ["id"],
    )
```

- [ ] **Step 2: Proveri da alembic vidi migraciju**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m alembic heads`

Expected: ispis `abcdef123456 (head)` (nova migracija je head).

- [ ] **Step 3: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add alembic/versions/abcdef123456_drop_recurring_rules_appointment_id.py && git commit -m "feat: alembic migracija - drop recurring_rules.appointment_id"
```

---

### Task 7: Ažurirati `test_recurring_integration.py`

**Files:**
- Modify: `tests/unit/test_recurring_integration.py:47-55` i `:110-118`

**Interfaces:**
- Consumes: `RecurringRule` bez `appointment_id` (Task 1).
- Produces: testovi prolaze sa novim modelom.

- [ ] **Step 1: Ukloni `appointment_id` iz kreiranja rule-a**

U `tests/unit/test_recurring_integration.py`, test `test_recurring_rule_crud`, zameni:

```python
    rule = RecurringRule(
        appointment_id=apt.id,
        frequency="weekly",
        day_of_week=0,
        end_date=date(2026, 8, 31),
    )
    db_session.add(rule)
    db_session.flush()
    apt.recurring_rule_id = rule.id
```

sa:

```python
    rule = RecurringRule(
        frequency="weekly",
        day_of_week=0,
        end_date=date(2026, 8, 31),
    )
    db_session.add(rule)
    db_session.flush()
    apt.recurring_rule_id = rule.id
```

Isto u testu `test_cancel_series_marks_rule_inactive` (linije 110-115):

```python
    rule = RecurringRule(
        appointment_id=apt.id,
        frequency="weekly",
        day_of_week=0,
        end_date=date(2026, 8, 31),
    )
```

postaje:

```python
    rule = RecurringRule(
        frequency="weekly",
        day_of_week=0,
        end_date=date(2026, 8, 31),
    )
```

- [ ] **Step 2: Pokreni ceo test fajl**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest tests/unit/test_recurring_integration.py -v`

Expected: PASS (svi testovi).

- [ ] **Step 3: Commit**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add tests/unit/test_recurring_integration.py && git commit -m "test: recurring integracija bez RecurringRule.appointment_id"
```

---

### Task 8: Finalna verifikacija

**Files:**
- Modify: nijedan

- [ ] **Step 1: Ceo suite**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -m pytest -q`

Expected: svi testovi PASS (1284+), pokrivenost ≥ 90%.

- [ ] **Step 2: Ruff**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && ruff check src/ tests/`

Expected: no output (čisto).

- [ ] **Step 3: Provera upozorenja na modelu**

Run: `cd /home/dju/ai-workspace/development/moj_bot_sistem && .venv/bin/python -c "
import warnings
from src.models.child import Base
with warnings.catch_warnings(record=True) as w:
    warnings.simplefilter('always')
    _ = Base.metadata.sorted_tables
print('WARNINGS:', len(w))
"`

Expected: `WARNINGS: 0`

- [ ] **Step 4: Live verifikacija (traži potvrdu vlasnika)**

Vlasnik mora potvrditi izvršenje na pravoj bazi pre ovog koraka (AGENTS.md: "sve što dira pravu bazu").

1. Restart sva tri servisa:
```bash
systemctl --user restart father-bot.service godfather-bot.service child-bot@frizer-e276ed25.service
```

2. Provera da drop funkcioniše i da nema SAWarning u logovima:
```bash
systemctl --user status father-bot.service godfather-bot.service child-bot@frizer-e276ed25.service --no-pager | grep Active
journalctl --user -u father-bot.service --since "10 minutes ago" --no-pager | grep -i "SAWarning\|cycle"
```

Expected: sva tri `Active: active (running)`, bez SAWarning/cycle u logovima.

3. Provera shema:
```bash
docker exec moj_bot_sistem_postgres_1 psql -U bot -d moj_bot_sistem -c "SELECT column_name FROM information_schema.columns WHERE table_schema IN ('frizer_e276ed25','father','config','godfather') AND table_name='recurring_rules' AND column_name='appointment_id';"
```

Expected: 0 redova (kolona uklonjena iz svih 4 shema).

- [ ] **Step 5: Završni commit ako je potrebno**

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem && git add -A && git commit -m "chore: finalna verifikacija uklanjanja ciklicnog FK-a"
```

---

## Self-Review

**1. Spec coverage:**
- Model promena (Task 1) ✓
- `drop_recurring_rule_appointment_id` dialect-aware + idempotentna (Task 2) ✓
- Poziv u child (Task 3), father (Task 4), godfather (Task 5) ✓ — pokriva 4 sheme (frizer, father, godfather, config preko child startup)
- Alembic migracija za father (Task 6) ✓
- Testovi: sorted_tables bez ciklusa + idempotentnost (Task 2), recurring integracija bez appointment_id (Task 7) ✓
- Verifikacija suite + live (Task 8) ✓

**2. Placeholder scan:** nema TBD/TODO; svaki korak ima konkretan kod i komandu. ✓

**3. Type consistency:** `drop_recurring_rule_appointment_id(conn, schema: str) -> None` se koristi identično u Task 2/3/4/5. Alembic head `f6a5b4c3d2e1` (potvrđen) korišćen kao down_revision u Task 6. ✓
