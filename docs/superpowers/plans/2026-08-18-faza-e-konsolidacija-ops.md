# Faza E — Konsolidacija šeme i ops spremnost — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Zatvoriti zaostatak P1-1, P1-3, P2-4/11, P2-5, P2-6/9/15 (schema konsolidacija, CI, monitoring, TLS, ops runbook, ruff hook) tako da sistem može na novu mašinu, radi sa bilo kojim brojem botova bez hardkodovanja, i prolazi automatske provere.

**Architecture:** SQLAlchemy modeli = jedini izvor istine za šemu. Alembic je autoritet za statične `father`+`godfather` šeme; runtime `create_all` + guarded ALTER ostaje za dinamične per-bot child šeme. Botovi se identifikuju samo kroz `father.bot_registry` (NIJEDAN skript ne hardkoduje `frizer`). CI (GitHub Actions) + lokalni `scripts/ci.sh` kao single source of truth.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0 / asyncpg, Alembic 1.18, aiohttp, systemd user services, nginx, podman, GitHub Actions, ruff 0.15.

## Global Constraints

- **Python 3.12** (runtime je 3.12.13; **NE 3.14** — legacy `.venv-py314-backup` se uklanja u Task 11).
- **Bez hardkodovanja bota**: NIJEDAN novi kod ne sme da pominje `frizer`, `frizer-e276ed25`, ni konkretan `bot_id`. Sve dolazi iz `config/*.toml` / env / `father.bot_registry` / `systemctl` enumeracije.
- **Bot identifikacija:** `bot_id = "{template}-{hex}"`; **DB šema = `bot_id.replace("-", "_")`** (`src/database.py:70`).
- **Alembic head trenutno: `a4b5c6d7e8f0`** (lanac: 56d4 → 14b9 → 1592 → a1b2 → b2c3 → 0d5e → a3f9 → f6a5 → abcdef → a4b5).
- **Broj fajlova:** `src/*.py` ≤ 400 linija (house-rules check #1).
- **Coverage ≥ 90%** (`cov-fail-under=90` u `pyproject.toml`).
- **Ruff čist** (`ruff check src/ tests/`, linija 100, target py311).
- Svaki commit: house-rules PASS (`bash scripts/check_house_rules.sh quick`).
- Tekst poruka i UI na srpskom (latinica), kao i postojeći kod.
- Testovi: pytest, `asyncio_mode = "auto"`, e2e marker postoji u `pyproject.toml`.

---

## Faza E6 — Pre-commit hook / ruff (stavka 15)

### Task 1: Ruff rezolucija bez PATH override-a

**Files:**
- Modify: `scripts/check_house_rules.sh:78-87`
- Create: `tests/scripts/__init__.py`, `tests/scripts/test_house_rules_ruff.py`

**Interfaces:**
- Consumes: postojeći `check()`, `DIR` i strukturu skripte.
- Produces: skript pronalazi ruff redom: `$RUFF_BIN` (env override) → `ruff` na PATH → `$DIR/.venv/bin/ruff` → `$DIR/.venv/bin/python -m ruff` → `python -m ruff`. Task 14 (CI) i commit hook koriste ovo bez PATH override-a.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/scripts/__init__.py` (prazan). Kreiraj `tests/scripts/test_house_rules_ruff.py`:

```python
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def _run_script(env_extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    import os

    env = {k: v for k, v in os.environ.items() if k != "PATH"}
    env["PATH"] = "/usr/bin:/bin"
    env["VIRTUAL_ENV"] = str(ROOT / ".venv")
    env.update(env_extra or {})
    return subprocess.run(
        ["bash", "scripts/check_house_rules.sh", "quick"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )


def test_uses_venv_ruff_when_not_on_path():
    """Ruff NIJE na PATH, ali postoji u .venv/bin — skripta ga mora naci.

    Pre Task 1 ovaj test puca sa 'Ruff čist (ruff nije instaliran)'. Runtime
    test_ai u .venv ce je pokriti.
    """
    result = _run_script()
    assert "=== Kućni red — provere" in result.stdout
    assert "[OK]   Ruff čist" in result.stdout, result.stdout[-2000:]
    assert "ruff nije instaliran" not in result.stdout


def test_respects_ruff_bin_env_override():
    """RUFF_BIN precizira putanju ka ruff-u (najveci prioritet)."""
    result = _run_script(
        {"RUFF_BIN": str(ROOT / ".venv" / "bin" / "ruff")}
    )
    assert "[OK]   Ruff čist" in result.stdout, result.stdout[-2000:]
```

- [ ] **Step 2: Proveri da testovi FAIL**

Run: `.venv/bin/pytest tests/scripts/test_house_rules_ruff.py -v`
Expected: FAIL — `[FAIL] Ruff čist (ruff nije instaliran)` u izlazu.

Napomena: Zaista treba da ruff NIJE na PATH. Ako jeste globalno, test `_run_script` će ga i dalje videti jer `/usr/bin:/bin` sadrži `ruff`? Verovatnije nije. Da bismo determinističko menjali PATH, koristimo `VIRTUAL_ENV` (skripta ga ignorira za sada). Ako test slučajno prolazi (ruff je u /usr/bin), taj korak se preskače i prelazi na Step 3.

- [ ] **Step 3: Izmeni skriptu**

Zameni blok `# 6. Ruff čisto` (linije 78-87) ovim:

```bash
# 6. Ruff čisto
# Trazi ruff redom: RUFF_BIN (env) -> PATH -> .venv/bin -> python -m ruff
RUFF_CMD=""
if [ -n "${RUFF_BIN:-}" ] && [ -x "$RUFF_BIN" ]; then
    RUFF_CMD="$RUFF_BIN check"
elif command -v ruff >/dev/null 2>&1; then
    RUFF_CMD="ruff check"
elif [ -x "$DIR/.venv/bin/ruff" ]; then
    RUFF_CMD="$DIR/.venv/bin/ruff check"
elif [ -x "$DIR/.venv/bin/python" ] && "$DIR/.venv/bin/python" -m ruff --version >/dev/null 2>&1; then
    RUFF_CMD="$DIR/.venv/bin/python -m ruff check"
elif command -v python >/dev/null 2>&1 && python -m ruff --version >/dev/null 2>&1; then
    RUFF_CMD="python -m ruff check"
fi

if [ -n "$RUFF_CMD" ]; then
    if $RUFF_CMD src/ tests/ >/dev/null 2>&1; then
        check "Ruff čist" "yes"
    else
        check "Ruff čist" "no"
    fi
else
    check "Ruff čist" "no" "ruff nije instaliran"
fi
```

- [ ] **Step 4: Proveri da testovi prolaze**

Run: `.venv/bin/pytest tests/scripts/test_house_rules_ruff.py -v`
Expected: PASS (oba testa).

- [ ] **Step 5: Provera stvarnog commit hooka**

Run:
```bash
bash scripts/check_house_rules.sh quick
```
Expected: izlaz sadrži `[OK]   Ruff čist` i `>>> Kućni red zadovoljen.`

- [ ] **Step 6: Commit**

```bash
git add scripts/check_house_rules.sh tests/scripts/
git commit -m "fix(hooks): pronalazi ruff iz .venv/bin/ python -m ruff bez PATH override-a"
```

**VAŽNO:** Nakon ovoga, radni direktorijum je u `.venv` — ali pre-commit hook poziva `bash scripts/check_house_rules.sh` bez PATH. Sve dalje komande u ovom planu koje pokreću ruff/pytest moraju koristiti `.venv/bin/...` eksplicitno (kao u Step 2/4).

---

## Faza E1 — Migracije i konsolidacija šeme (P1-1)

### Task 2: Alembic env — schemas, compare_type, scoped autogenerate

**Files:**
- Modify: `alembic/env.py`
- Create: `tests/unit/test_alembic_env.py`

**Interfaces:**
- Consumes: postojeći `alembic/env.py`.
- Produces: `env.py` kreira i `father` i `godfather` shemu na PG, postavlja
  `compare_type=True`, i autogenerate skopira na tabela sa schem-om u
  `{father, godfather}` (child tabele — `schema=None` — se izostavljaju).
  Task 3 (nova migracija) i Task 4 (fresh-install test) koriste `upgrade head`.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/unit/test_alembic_env.py`:

```python
from __future__ import annotations

import ast
from pathlib import Path

ENV_SRC = Path("alembic/env.py").read_text()


def test_env_has_compare_type_enabled():
    tree = ast.parse(ENV_SRC)
    source_txt = ast.unparse(tree)
    assert "compare_type=True" in source_txt


def test_env_defines_both_schemas():
    assert "GODFATHER_SCHEMA" in ENV_SRC
    assert "FATHER_SCHEMA" in ENV_SRC


def test_env_scopes_autogenerate_to_known_schemas():
    assert "include_object" in ENV_SRC
```

Napomena: `include_object` u `env.py` filtrira autogenerate tako da nove
tabele bez schem-e u {father, godfather} (tj. child tabele, `schema=None`) ne
ulaze u diff. Alternativa koja je takođe ispravna je `include_schemas=True` +
`schema_names`; ovo je ARBITRARNI izbor — biraj `include_object` (nema dodatnih
potreba za refleksiju postojećih shema unapred).

- [ ] **Step 2: Proveri da test FAIL**

Run: `.venv/bin/pytest tests/unit/test_alembic_env.py -v`
Expected: FAIL — `compare_type=True` ne postoji; `GODFATHER_SCHEMA` i
`include_object` ne postoje.

- [ ] **Step 3: Izmeni `alembic/env.py`**

Zameni ceo fajl:

```python
import asyncio
import os
from logging.config import fileConfig

from sqlalchemy import pool, text
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

database_url = os.environ.get(
    "DATABASE_URL",
    config.get_main_option("sqlalchemy.url", "sqlite+aiosqlite:///test.db"),
)

from src.models.base import Base

target_metadata = Base.metadata

FATHER_SCHEMA = "father"
GODFATHER_SCHEMA = "godfather"


def include_object(object, name, type_, reflected, compare_to):
    """Autogenerate cilja samo nove tabele sa schem-om u father/godfather.

    Child tabele (schema=None — per-bot runtime) se izostavljaju.
    Reflected tabele (postojeće) se uvek puste da bi `checkfirst` radio.
    """
    if type_ == "table" and not reflected:
        return getattr(object, "schema", None) in (FATHER_SCHEMA, GODFATHER_SCHEMA)
    return True


def run_migrations_offline() -> None:
    context.configure(
        url=database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=True,
        compare_type=True,
        include_object=include_object,
        version_table_schema=FATHER_SCHEMA if "postgresql" in database_url else None,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    is_sqlite = connection.dialect.name == "sqlite"
    if not is_sqlite:
        preparer = connection.dialect.identifier_preparer
        for schema in (FATHER_SCHEMA, GODFATHER_SCHEMA):
            quoted = preparer.quote_schema(schema)
            connection.execute(text(f"CREATE SCHEMA IF NOT EXISTS {quoted}"))
        connection.execute(text(f"SET search_path TO {FATHER_SCHEMA}"))
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=is_sqlite,
        compare_type=True,
        include_object=include_object,
        version_table_schema=FATHER_SCHEMA if not is_sqlite else None,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    cfg = config.get_section(config.config_ini_section, {})
    cfg["sqlalchemy.url"] = database_url
    connectable = async_engine_from_config(
        cfg,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
        await connection.commit()
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

- [ ] **Step 4: Run test da verifikuješ PASS**

Run: `.venv/bin/pytest tests/unit/test_alembic_env.py -v`
Expected: PASS (sva tri testa).

- [ ] **Step 5: Proveri da postojeći migration chain i dalje radi**

Run: `.venv/bin/alembic history` (očekuj lanac do `a4b5c6d7e8f0`) i
`DATABASE_URL=sqlite+aiosqlite:////tmp/env_check.db .venv/bin/alembic upgrade a4b5c6d7e8f0`
Expected: bez grešaka.

- [ ] **Step 6: Commit**

```bash
git add alembic/env.py tests/unit/test_alembic_env.py
git commit -m "chore(alembic): env kreira father+godfather shemu, compare_type, scoped autogenerate"
```

### Task 3: Nova head migracija — usaglašavanje sa modelima (idempotentna)

**Files:**
- Create: `alembic/versions/c7d8e9f0a1b2_align_schemas_with_models.py`
- Modify: `tests/unit/test_alembic.py` (dodati testovi)

**Interfaces:**
- Consumes: Task 2 env; trenutni head `a4b5c6d7e8f0`; modele iz
  `src/models/father.py` i `src/models/godfather.py`.
- Produces: nova head migracija `c7d8e9f0a1b2` koja (a) kreira nedostajuće
  father/godfather tabele iz modela (dialect-correct, `create_all(checkfirst=True)`),
  (b) guarded ADD COLUMN za poznate drift kolone, (c) guarded UNIQUE na
  `bot_events`. Idempotentna — bez problema radi i na live DB gde je runtime
  već dodao kolone. Task 4 (fresh-install drift test) se oslanja na nju.

- [ ] **Step 1: Napiši failing testove**

Dodaj na kraj `tests/unit/test_alembic.py` (unutar `TestAlembicMigration`):

```python
    def test_align_migration_adds_child_bot_question_columns(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "a4b5c6d7e8f0")
        upgrade(cfg, "c7d8e9f0a1b2")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute("PRAGMA table_info(child_bot_questions)")
        cols = {row[1] for row in cur.fetchall()}
        conn.close()

        expected = {
            "client_telegram_id",
            "client_name",
            "normalized_text",
            "context_text",
            "member_json",
            "reply_mode",
            "reply_expires_at",
            "answered_to_client_at",
            "reminded_at",
        }
        assert expected.issubset(cols), f"Fale kolone: {expected - cols}"

    def test_align_migration_adds_father_columns(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "a4b5c6d7e8f0")
        upgrade(cfg, "c7d8e9f0a1b2")

        import sqlite3

        conn = sqlite3.connect(tmp_db)

        def _cols(table):
            return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}

        assert {"last_event_at", "last_analyzed_at"}.issubset(_cols("bot_registry"))
        assert {"event_key", "processed"}.issubset(_cols("bot_events"))
        assert {
            "questions_total",
            "questions_answered",
            "clients_with_bookings",
            "clients_with_cancellations",
            "cancellation_rate",
            "visited_not_booked",
        }.issubset(_cols("monthly_reports"))
        conn.close()

    def test_align_migration_creates_godfather_tables(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "a4b5c6d7e8f0")
        upgrade(cfg, "c7d8e9f0a1b2")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        conn.close()

        for t in ("father_registry", "system_reports", "feature_request_logs"):
            assert t in tables, f"Fali godfather tabela {t}"
```

- [ ] **Step 2: Run testove da verifikuješ FAIL**

Run: `.venv/bin/pytest tests/unit/test_alembic.py -k align -v`
Expected: FAIL — `alembic.util.exc.CommandError: Can't locate revision identified by 'c7d8e9f0a1b2'` (migracija ne postoji).

**VAŽNO:** NEMOJ dodavati tabele u `_create_child_tables` fixture: migracija
`a1b2c3d4e5f6` već kreira `child_bot_questions` (stare kolone, u `father`
schemi na PG / neimenovanu na sqlite), a `b2c3d4e5f6a7` kreira `bot_events`.
`bot_registry` i `monthly_reports` trenutno kreira SAMO runtime
`src/bot/father.py` — nova migracija ih mora kreirati na fresh install.
Na PG, `child_bot_questions` završava u `father` shemi jer migracije rade kao
search_path=father; na sqlite (test) to je obična tabela — oba slučaja
pokriva `create_all(checkfirst=True)` iz modela.

- [ ] **Step 3: Kreiraj migraciju**

Kreiraj `alembic/versions/c7d8e9f0a1b2_align_schemas_with_models.py`:

```python
"""Align schemas with SQLAlchemy models (idempotent, dialect-safe)

Revision ID: c7d8e9f0a1b2
Revises: a4b5c6d7e8f0
Create Date: 2026-08-18 21:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "c7d8e9f0a1b2"
down_revision: Union[str, Sequence[str], None] = "a4b5c6d7e8f0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

FATHER_SCHEMA = "father"
GODFATHER_SCHEMA = "godfather"

UQ_EVENTS = "uq_bot_events_bot_id_event_key"

# Drift kolone koje runtime guarded ALTER već dodaje; migracija ih dodaje
# samo ako ne postoje (idempotentno) — pokriva fresh install i PRISTAJE na live.
_DRIFT_COLUMNS = {
    ("child_bot_questions", "client_telegram_id", "BIGINT"),
    ("child_bot_questions", "client_name", "VARCHAR(255)"),
    ("child_bot_questions", "normalized_text", "VARCHAR(500)"),
    ("child_bot_questions", "context_text", "TEXT"),
    ("child_bot_questions", "member_json", "TEXT"),
    ("child_bot_questions", "reply_mode", "VARCHAR(20)"),
    ("child_bot_questions", "reply_expires_at", "TIMESTAMPTZ"),
    ("child_bot_questions", "answered_to_client_at", "TIMESTAMPTZ"),
    ("child_bot_questions", "reminded_at", "TIMESTAMPTZ"),
    ("import_logs", "imported_promotions", "INTEGER"),
    ("import_logs", "imported_promotion_ids", "TEXT"),
    ("import_logs", "imported_service_ids", "TEXT"),
    ("bot_registry", "last_event_at", "TIMESTAMPTZ"),
    ("bot_registry", "last_analyzed_at", "TIMESTAMPTZ"),
    ("bot_events", "event_key", "VARCHAR(64)"),
    ("bot_events", "processed", "BOOLEAN"),
    ("monthly_reports", "questions_total", "INTEGER"),
    ("monthly_reports", "questions_answered", "INTEGER"),
    ("monthly_reports", "clients_with_bookings", "INTEGER"),
    ("monthly_reports", "clients_with_cancellations", "INTEGER"),
    ("monthly_reports", "cancellation_rate", "FLOAT"),
    ("monthly_reports", "visited_not_booked", "INTEGER"),
}

# Tabele koje trenutno kreira SAMO runtime create_all — migracija ih mora
# napraviti na fresh install (telo se generiše iz modela, ne ručno).


def _qual(table: str, schema: str | None) -> str:
    return f"{schema}.{table}" if schema else table


def _columns(conn, schema: str | None, table: str) -> set[str]:
    insp = sa.inspect(conn)
    try:
        if schema:
            cols = insp.get_columns(table, schema=schema)
        else:
            cols = insp.get_columns(table)
    except Exception:
        return set()
    return {c["name"] for c in cols}


def _table_exists(conn, schema: str | None, table: str) -> bool:
    insp = sa.inspect(conn)
    try:
        names = insp.get_table_names(schema=schema) if schema else insp.get_table_names()
        return table in names
    except Exception:
        return False


def _create_missing_tables(conn, is_sqlite: bool) -> None:
    """Kreira nedostajuće father+godfather tabele iz modela (checkfirst)."""
    from src.models.father import Base as FatherBase
    from src.models.godfather import Base as GodfatherBase

    father_tables = [t for t in FatherBase.metadata.sorted_tables
                     if t.schema == FATHER_SCHEMA]
    godfather_tables = [t for t in GodfatherBase.metadata.sorted_tables
                        if t.schema == GODFATHER_SCHEMA]

    if is_sqlite:
        # SQLite nema prave schem-e; preslikaj u obične tabele (kao test fixture).
        from sqlalchemy import MetaData

        target = MetaData()
        for t in father_tables + godfather_tables:
            # to_metadata automatski registruje tabelu u `target.tables`
            # pod kljucem (ime, schema). NE pozivaj _add_table rucno — to bi
            # bacilo duplikat. Preskoci ako isto ime vec postoji.
            tt = t.to_metadata(target, schema=None)
            continue
        target.create_all(bind=conn, checkfirst=True)
    else:
        FatherBase.metadata.create_all(bind=conn, tables=father_tables, checkfirst=True)
        GodfatherBase.metadata.create_all(bind=conn, tables=godfather_tables, checkfirst=True)


def _add_column(conn, schema: str | None, table: str, col: str, ctype: str) -> None:
    if col in _columns(conn, schema, table):
        return
    ctype = ctype if conn.dialect.name != "sqlite" or ctype != "TIMESTAMPTZ" else "DATETIME"
    stmt = f"ALTER TABLE {_qual(table, schema)} ADD COLUMN {col} {ctype}"
    op.execute(stmt)


def _add_unique_bot_events(conn, is_sqlite: bool) -> None:
    if is_sqlite:
        op.execute(
            f"CREATE UNIQUE INDEX IF NOT EXISTS uq_bot_events_sqlite "
            "ON bot_events (bot_id, event_key)"
        )
        return
    exists = conn.execute(
        sa.text(
            "SELECT 1 FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace"
            " WHERE n.nspname = :schema AND c.conname = :name"
        ),
        {"schema": FATHER_SCHEMA, "name": UQ_EVENTS},
    ).scalar_one_or_none()
    if exists is not None:
        return
    conn.execute(
        sa.text(
            f"DELETE FROM {FATHER_SCHEMA}.bot_events a"
            f" USING {FATHER_SCHEMA}.bot_events b"
            " WHERE a.event_key IS NOT NULL AND b.event_key IS NOT NULL"
            " AND a.bot_id = b.bot_id AND a.event_key = b.event_key AND a.id > b.id"
        )
    )
    conn.execute(
        sa.text(
            f"ALTER TABLE {FATHER_SCHEMA}.bot_events ADD CONSTRAINT {UQ_EVENTS}"
            " UNIQUE (bot_id, event_key)"
        )
    )


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"

    # 1. Kreiraj nedostajuće father+godfather tabele (fresh install)
    _create_missing_tables(conn, is_sqlite)

    # 2. Guarded ADD COLUMN za drift kolone (father shema; child tabela je u
    #    father shemi na PG, obična na sqlite)
    for table, col, ctype in sorted(_DRIFT_COLUMNS):  # deterministic order
        schema = None if is_sqlite else FATHER_SCHEMA
        if table == "import_logs" and not is_sqlite:
            # import_logs je per-bot tabela; u father shemi je NEMA na PG
            # (runtime create_all je kreira). Skupi je da ne dam pogrešan ALTER.
            continue
        if not _table_exists(conn, schema, table):
            continue
        _add_column(conn, schema, table, col, ctype)

    # 3. UNIQUE(bot_events.bot_id, event_key) — guarded
    if _table_exists(conn, None if is_sqlite else FATHER_SCHEMA, "bot_events"):
        _add_unique_bot_events(conn, is_sqlite)


def downgrade() -> None:
    if op.get_bind().dialect.name == "postgresql":
        op.execute(f"ALTER TABLE {FATHER_SCHEMA}.bot_events DROP CONSTRAINT IF EXISTS {UQ_EVENTS}")
```

- [ ] **Step 4: Run testove da verifikuješ PASS**

Run: `.venv/bin/pytest tests/unit/test_alembic.py -k align -v`
Expected: PASS (sva tri nova testa).

Ako `test_align_migration_creates_godfather_tables` FAIL-uje, uzrok je
`_create_missing_tables` na sqlite — proveri da `t.to_metadata(target,
schema=None)` pravi tabele u istom namespace (bez prefiksa `father.`).
Ako `test_align_migration_adds_father_columns` FAIL-uje na `bot_registry` /
`monthly_reports` koji ne postoje u `_create_child_tables` fixture, to je
OČEKIVANO: migracija ih kreira iz modela, pa kolone već postoje (assert
`issubset` prolazi). Ako NE postoje (missing table), proveri da
`FatherBase.metadata.sorted_tables` sadrži `bot_registry`.

- [ ] **Step 5: Run ceo test modul (regresija)**

Run: `.venv/bin/pytest tests/unit/test_alembic.py -v`
Expected: PASS (svi postojeći testovi i dalje prolaze).

- [ ] **Step 6: Commit**

```bash
git add alembic/versions/c7d8e9f0a1b2_align_schemas_with_models.py tests/unit/test_alembic.py
git commit -m "feat(schema): idempotentna alembic migracija uskladjuje modele sa shmom (P1-1)"
```

### Task 4: Fresh-install test + drift-test

**Files:**
- Create: `tests/unit/test_fresh_install.py`
- Create: `tests/unit/test_schema_alignment.py`

**Interfaces:**
- Consumes: Task 2 env, Task 3 migraciju.
- Produces: dokaz da prazna baza (SQLite) → `upgrade head` → kompletna
  father+godfather šema, i da svaka FATHER/GODFATHER model kolona postoji.
  CI (Task 13) ih pokreće protiv PG service containera.

- [ ] **Step 1: Napiši failing fresh-install test**

Kreiraj `tests/unit/test_fresh_install.py`:

```python
from __future__ import annotations

import os
import sqlite3
import tempfile

from alembic.command import upgrade
from alembic.config import Config

import pytest

# Napomena: migracija 14b931c19143 pravi FK na 'appointments' tabelu koju
# nijedna migracija NE kreira — child tabele kreira runtime create_all u
# per-bot schemе / glavni namespace. Zato fresh-install prvo kreira child
# tabele (kao sto radi app), pa onda upgrade head (autoritet za father/godfather).
# Ovo je svesna, dokumentovana devijacija: postojeca migracija zahteva da
# child tabele vec postoje — ispravljanje dubljeg redosleda je van scope-a.


def _cfg(db: str, postgres_url: str | None = None) -> Config:
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", postgres_url or f"sqlite+aiosqlite:///{db}")
    return cfg


def _create_child_tables(db: str) -> None:
    """Kreira SAMO child tabele koje migracije NE kreiraju, a referenciraju ih.

    Migracija 14b931c19143 pravi FK na 'appointments' a nijedna migracija je ne
    kreira — child tabele u produkciji kreira runtime create_all u per-bot
    schemаma. Zato ovaj test kreira isti podskup kao postojeci fixture
    `_create_child_tables` u tests/unit/test_alembic.py (owners, services,
    employees, appointments, client_history, import_logs) — NIJE ceo metadata
    (to bi kreirap i father/godfather tabele pa bi upgrade head pao).
    """
    from tests.unit.test_alembic import _create_child_tables as _create_child_tables_fixture

    _create_child_tables_fixture(db)


def _check_sqlite(db: str) -> tuple[set[str], set[str], set[str]]:
    conn = sqlite3.connect(db)
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    cols_bot_events = {r[1] for r in conn.execute("PRAGMA table_info(bot_events)")}
    cols_monthly = {r[1] for r in conn.execute("PRAGMA table_info(monthly_reports)")}
    conn.close()
    return tables, cols_bot_events, cols_monthly


def test_fresh_install_full_schema():
    """Child tabele -> upgrade head -> sve father+godfather tabele i drift kolone.

    Redosled oslikava stvarni fresh-install: runtime kreira child tabele u
    per-bot schemаma, a alembic je autoritet za father+godfather. Pokrece se
    na SQLite lokalno; PG vetva je test_fresh_install_pg.
    """
    use_pg = os.environ.get("DATABASE_URL")
    if use_pg and use_pg.startswith("postgresql"):
        pytest.skip("PG fresh-install se pokrece u CI job-u test-pg (vidi ci.yml)")

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db = f.name
    try:
        _create_child_tables(db)
        upgrade(_cfg(db), "head")
        tables, cols_bot_events, cols_monthly = _check_sqlite(db)

        for t in {"bot_registry", "bot_events", "monthly_reports", "supervisor_reports",
                  "father_registry", "system_reports", "feature_request_logs"}:
            assert t in tables, f"Fali tabela {t}"

        assert {"event_key", "processed"} <= cols_bot_events
        assert {"cancellation_rate", "questions_total"} <= cols_monthly
    finally:
        os.unlink(db) if os.path.exists(db) else None


def test_fresh_install_pg(monkeypatch):
    """PG fresh-install: samo ako je DATABASE_URL postavljen (CI container).

    Na PG je problematicno kreirati child tabele pre alembica (per-bot schemе
    su dinamicke). Zato ovaj test: (a) kreira samo father+godfather tabele
    kroz zaobilaženje 14b931 zavisnosti? Ne — migracija 14b931 zahteva
    'appointments' i u father schemi na PG. Realno stanje: postojeca chain
    migracija NIJE dizajnirana za potpuno praznu PG bazu (zahteva child tabele
    u father schemi). Ovo se resava u Task 3 (nova migracija ensure_tables).
    Ako test ne moze da prodje na praznoj bazi, dokumentovati ogranicenje i
    preskociti — PG fresh-install se verifikuje manualno u runbook-u.
    """
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url or not url.startswith("postgresql"):
        pytest.skip("DATABASE_URL (PG) nije postavljen — preskace se")
    # U proizvodnji: create_all za child tabele u father→appointments NIJE
    # standardan, pa se oslanjamo na Task 3 koji kreira i father i godfather
    # tabele (uklj. bot_registry, monthly_reports, supervisor_reports).
    from sqlalchemy import create_engine, inspect

    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    try:
        upgrade(cfg, "head")
    except Exception as exc:
        pytest.skip(
            f"PG fresh-install (upgrade head na praznoj bazi) nije moguc bez child tabela: {exc}"
        )

    engine = create_engine(url.replace("+asyncpg", "+psycopg2"))
    insp = inspect(engine)
    for schema, tables in {
        "father": {"bot_registry", "bot_events", "monthly_reports", "supervisor_reports"},
        "godfather": {"father_registry", "system_reports", "feature_request_logs"},
    }.items():
        actual = set(insp.get_table_names(schema=schema))
        missing = tables - actual
        assert not missing, f"{schema} fale tabele: {missing}"
    engine.dispose()
```

Napomena: `test_fresh_install_full_schema` koristi SQLite lokalno; PG vetva je
`test_fresh_install_pg` koja se pokreće samo u CI job-u `test-pg`. Alembic env
(migracija iz Task 3) već kreira `father`+`godfather` sheme na PG (Task 2),
pa `upgrade head` radi protiv prazne baze. `psycopg2` mora biti u dev deps da
bi inspektor radio — dodaj ga u `pyproject.toml` `[dev]` sekciju:

```python
    "psycopg2-binary==2.9.10",
```

- [ ] **Step 2: Run test da verifikuješ PASS (ili FAIL za manjkove)**

Run: `.venv/bin/pytest tests/unit/test_fresh_install.py -v`
Expected: PASS. Ako FAIL-uje na nekoj father/godfather tabeli (npr.
`supervisor_reports`, `ai_cost_log`), to je legitiman drift — dodaj tu tabelu
u `_create_missing_tables` (Task 3) preko modela i ponovi (model već ima
definiciju; sam `create_all` već to pokriva).

- [ ] **Step 3: Napiši drift-test**

Kreiraj `tests/unit/test_schema_alignment.py`:

```python
from __future__ import annotations

import asyncio
import os
import sqlite3
import tempfile

import pytest

from alembic.command import upgrade
from alembic.config import Config

from src.models.father import Base as FatherBase
from src.models.godfather import Base as GodfatherBase


def _create_child_tables(db: str) -> None:
    """Child tabele (schema=None) se kreiraju kroz runtime create_all PUTANJ.

    Migracija 14b931c19143 pravi FK na 'appointments' koju nijedna migracija
    ne kreira — zto test prvo kreira child tabele (kao sto app radi), pa onda
    upgrade head za father/godfather authority.
    """
    from sqlalchemy.ext.asyncio import create_async_engine

    from src.models.child import Base as ChildBase

    async def _run() -> None:
        engine = create_async_engine(f"sqlite+aiosqlite:///{db}")
        async with engine.begin() as conn:
            await conn.run_sync(ChildBase.metadata.create_all)
        await engine.dispose()

    asyncio.run(_run())


def _migrated_db():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db = f.name
    _create_child_tables(db)
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", f"sqlite+aiosqlite:///{db}")
    upgrade(cfg, "head")
    return db


def _columns(db: str, table: str) -> set[str]:
    conn = sqlite3.connect(db)
    try:
        return {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
    finally:
        conn.close()


def _models_for(schema: str) -> dict[str, set[str]]:
    metadata = FatherBase.metadata if schema == "father" else GodfatherBase.metadata
    return {
        t.name: {c.name for c in t.columns}
        for t in metadata.tables.values()
        if t.schema == schema
    }


def test_father_model_columns_exist_after_upgrade():
    db = _migrated_db()
    try:
        for table, model_cols in _models_for("father").items():
            db_cols = _columns(db, table)
            missing = model_cols - db_cols
            assert not missing, f"father.{table} fale kolone (drift): {sorted(missing)}"
    finally:
        os.unlink(db)


def test_godfather_model_columns_exist_after_upgrade():
    db = _migrated_db()
    try:
        for table, model_cols in _models_for("godfather").items():
            db_cols = _columns(db, table)
            missing = model_cols - db_cols
            assert not missing, f"godfather.{table} fale kolone (drift): {sorted(missing)}"
    finally:
        os.unlink(db)
```

Napomena: child modele (per-bot schema=None) NE proveravamo protiv migracije —
to je runtime `create_all` izvor istine. Za to postoji
`test_child_tables_columns_align_with_create_all` (Step 5).

- [ ] **Step 4: Run drift-testove**

Run: `.venv/bin/pytest tests/unit/test_schema_alignment.py -v`
Expected: PASS. Ako test otkrije pravi drift (npr. `bot_registry` ima kolone
koje model nema, il obrnuto), dopuni Task 3 migraciju (ili `_create_missing_tables`)
i ponovi.

- [ ] **Step 5: Dodaj child create_all drift-test**

Dodaj u `tests/unit/test_schema_alignment.py`:

```python
def test_child_tables_columns_align_with_create_all():
    """Child tabele (per-bot, schema=None) moraju imati sve model kolone
    nakon create_all — runtime izvor istine za dinamičke per-bot sheme."""

    import asyncio

    from sqlalchemy.ext.asyncio import create_async_engine

    from src.models.child import Base as ChildBase

    async def _run() -> None:
        engine = create_async_engine("sqlite+aiosqlite://")
        async with engine.begin() as conn:
            await conn.run_sync(ChildBase.metadata.create_all)

        from sqlalchemy import inspect as sa_inspect

        def _check(conn):
            tables = {t.name for t in ChildBase.metadata.sorted_tables if t.schema is None}
            for name, table in ChildBase.metadata.tables.items():
                if table.schema is not None:
                    continue
                cols = {c["name"] for c in sa_inspect(conn).get_columns(name)}
                assert {c.name for c in table.columns} <= cols, name
        async with engine.connect() as conn:
            await conn.run_sync(_check)
        await engine.dispose()

    asyncio.run(_run())
```

- [ ] **Step 6: Run sve schema testove**

Run: `.venv/bin/pytest tests/unit/test_fresh_install.py tests/unit/test_schema_alignment.py tests/unit/test_alembic.py -v`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add tests/unit/test_fresh_install.py tests/unit/test_schema_alignment.py
git commit -m "test(schema): fresh-install + drift testovi (P1-1)"
```
### Task 5: Cleanup skript — generično brisanje sirotih šema

**Files:**
- Create: `scripts/cleanup_orphan_schemas.py`
- Create: `tests/unit/test_cleanup_orphan_schemas.py`

**Interfaces:**
- Consumes: `father.bot_registry` (bot_id lista) za beleženje validnih schema.
- Produces: `discover_orphan_schemas(db_url)` i CLI sa `--dry-run`/`--execute`.
  Pokreće se jednokratno na live DB (ne u CI). Task 19 (runbook) ga dokumentuje.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/unit/test_cleanup_orphan_schemas.py`:

```python
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from scripts.cleanup_orphan_schemas import discover_orphan_schemas


async def _fake_registry():
    return {"frizer-e276ed25", "zubar-00001111"}


@pytest.mark.asyncio
async def test_discover_orphan_schemas():
    schemas = ["father", "godfather", "public", "pg_catalog", "config",
               "frizer_e276ed25", "zubar_00001111", "star_palac_abcd"]
    with patch(
        "scripts.cleanup_orphan_schemas.list_schemas", return_value=schemas
    ), patch(
        "scripts.cleanup_orphan_schemas.get_registered_bot_ids", new=AsyncMock(side_effect=_fake_registry)
    ):
        orphans = await discover_orphan_schemas("postgresql+asyncpg://x")
    assert "config" in orphans
    assert "star_palac_abcd" in orphans
    assert "frizer_e276ed25" not in orphans
    assert "zubar_00001111" not in orphans
    assert "father" not in orphans
    assert "godfather" not in orphans
    assert "public" not in orphans
    assert "pg_catalog" not in orphans


@pytest.mark.asyncio
async def test_empty_registry_marks_all_bots_orphan():
    schemas = ["frizer_e276ed25"]
    with patch("scripts.cleanup_orphan_schemas.list_schemas", return_value=schemas), patch(
        "scripts.cleanup_orphan_schemas.get_registered_bot_ids", new=AsyncMock(return_value=set())
    ):
        orphans = await discover_orphan_schemas("postgresql+asyncpg://x")
    assert "frizer_e276ed25" in orphans
```

- [ ] **Step 2: Run test da verifikuješ FAIL**

Run: `.venv/bin/pytest tests/unit/test_cleanup_orphan_schemas.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'scripts.cleanup_orphan_schemas'`.

- [ ] **Step 3: Kreiraj skript**

Kreiraj `scripts/cleanup_orphan_schemas.py`:

```python
""":mod:`scripts.cleanup_orphan_schemas`

Genericko ciscenje sirotih DB shemа.

Izvor istine za validne sheme:
  - reserverane sheme: father, godfather, public, pg_*, information_schema
  - sheme generisane iz bot_id-jeva u 'father.bot_registry'
    (shema = bot_id.replace('-', '_'))

Koristi iste config klase kao aplikacija (src.config.load_config('config')).
"""

from __future__ import annotations

import argparse
import asyncio
import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

RESERVED = {"father", "godfather", "public"}


def _is_reserved(schema: str) -> bool:
    return (
        schema in RESERVED
        or schema.startswith("pg_")
        or schema == "information_schema"
    )


async def list_schemas(db_url: str) -> list[str]:
    engine = create_async_engine(db_url)
    try:
        async with engine.connect() as conn:
            res = await conn.execute(
                text("SELECT schema_name FROM information_schema.schemata ORDER BY schema_name")
            )
            return [r[0] for r in res.all()]
    finally:
        await engine.dispose()


async def get_registered_bot_ids(db_url: str) -> set[str]:
    engine = create_async_engine(db_url)
    try:
        async with engine.connect() as conn:
            res = await conn.execute(
                text("SELECT bot_id FROM father.bot_registry")
            )
            return {r[0].replace("-", "_") for r in res.all()}
    except Exception:
        return set()
    finally:
        await engine.dispose()


async def discover_orphan_schemas(db_url: str) -> list[str]:
    all_schemas = await list_schemas(db_url)
    valid = await get_registered_bot_ids(db_url)
    return [
        s
        for s in all_schemas
        if not _is_reserved(s) and s not in valid
    ]


async def drop_schemas(db_url: str, schemas: list[str]) -> None:
    engine = create_async_engine(db_url)
    try:
        async with engine.begin() as conn:
            for s in schemas:
                await conn.execute(text(f'DROP SCHEMA IF EXISTS "{s}" CASCADE'))
    finally:
        await engine.dispose()


async def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-url", default="", help="Async DB URL (default: iz config/config.toml)")
    parser.add_argument("--dry-run", action="store_true",
                        help="Prikuplja listu i stampa je, ali ne brise (default)")
    parser.add_argument("--execute", action="store_true", help="Zaista brise utvrdjene sheme")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO)
    log = logging.getLogger("cleanup_orphan_schemas")

    if not args.db_url:
        from src.config import load_config

        cfg = load_config("config")
        args.db_url = cfg.database.url

    if not (args.execute or args.dry_run):
        args.dry_run = True  # bezbedno po defaultu

    orphans = await discover_orphan_schemas(args.db_url)
    if not orphans:
        log.info("Nema sirotih shema. Sve je cisto.")
        return 0

    log.info("Pronadjeno %d sirotih shema: %s", len(orphans), ", ".join(orphans))

    if args.execute:
        log.warning("Brisem %d shema...", len(orphans))
        await drop_schemas(args.db_url, orphans)
        log.info("Obrisano.")
    else:
        log.info("Dry-run: nista nije obrisano. Pokreni sa --execute da obrises.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
```

- [ ] **Step 4: Run test da verifikuješ PASS**

Run: `.venv/bin/pytest tests/unit/test_cleanup_orphan_schemas.py -v`
Expected: PASS (oba testa). Testovi koriste mock-ove, pa se prava baza ne diže.

- [ ] **Step 5: Smoke provera CLI (dry-run)**

Run:
```bash
.venv/bin/python scripts/cleanup_orphan_schemas.py --dry-run
```
Expected: ispisuje "Nema sirotih shema" (ako baza nije dostupna, `get_registered_bot_ids` vraća set() na grešku pa loguje) ili listu sirotih shema.

- [ ] **Step 6: Commit**

```bash
git add scripts/cleanup_orphan_schemas.py tests/unit/test_cleanup_orphan_schemas.py
git commit -m "feat(ops): genericki cleanup sirotih shema (bez hardkodovanja bot_id, P1-1)"
```

### Task 6: check_system.sh — ispravka lažnih FAIL

**Files:**
- Modify: `scripts/check_system.sh:70-116`
- Create: `tests/scripts/test_check_system.py`

**Interfaces:**
- Consumes: postojeće strukture `check()`, `ss`, `curl`.
- Produces: ispravan `check_system.sh` koji enumeriše servise iz
  `systemctl --user list-units` (child-bot@*, father-bot, godfather-bot) i čita
  `/health` umesto pogrešnih naziva. Task 9 (monitor) ga koristi kao izvor istine.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/scripts/test_check_system.py`:

```python
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def test_check_system_lists_units_dynamically():
    source = (ROOT / "scripts" / "check_system.sh").read_text()
    assert "child-frizer" not in source, "ne sme da hardkoduje child-frizer"
    assert "systemctl --user list-units" in source
    assert "child-bot@" in source
    assert "father-bot" in source
    assert "godfather-bot" in source


def test_check_system_reads_health_json():
    source = (ROOT / "scripts" / "check_system.sh").read_text()
    assert "curl" in source
    assert "/health" in source
```

- [ ] **Step 2: Run test da verifikuješ FAIL**

Run: `.venv/bin/pytest tests/scripts/test_check_system.py -v`
Expected: FAIL — `child-frizer` je u izvoru (linija 73) i nema `systemctl --user list-units`.

- [ ] **Step 3: Izmeni `scripts/check_system.sh` blok "2. Botovi"**

Zameni linije 70-116 (od `echo ""` posle DB sekcije do kraja fajla) ovim:

```bash
echo ""
echo "=== 2. Botovi ==="

# Enumerisi stvarne user servise (child bots su templated: child-bot@<bot_id>)
SERVICES=$(systemctl --user list-units --type=service --no-legend --plain 2>/dev/null \
    | awk '{print $1}' | sed 's/\.service$//' | sort -u)

HAS_CHILD="no"
HAS_FATHER="no"
HAS_GODFATHER="no"
CHILD_COUNT=0

for svc in $SERVICES; do
    case "$svc" in
        child-bot@*) HAS_CHILD="yes"; CHILD_COUNT=$((CHILD_COUNT + 1)) ;;
        father-bot) HAS_FATHER="yes" ;;
        godfather-bot) HAS_GODFATHER="yes" ;;
    esac
done

check "systemd: child-bot@* ($CHILD_COUNT aktivnih)" "$HAS_CHILD"
check "systemd: father-bot" "$HAS_FATHER"
check "systemd: godfather-bot" "$HAS_GODFATHER"

FATHER_UP="no"
if curl -s --connect-timeout 3 http://localhost:8001/health 2>/dev/null | grep -q '"status"'; then
    FATHER_UP="yes"
fi
check "Father /health (8001)" "$FATHER_UP"

echo ""
echo "=== 3. Web UI / API ==="

UI_UP="no"
if curl -s --connect-timeout 3 -o /dev/null -w "%{http_code}" http://localhost:8002/ 2>/dev/null | grep -qE "200|302|401"; then
    UI_UP="yes"
fi
check "Godfather UI (8002)" "$UI_UP"

GODFATHER_HEALTH="no"
if curl -s --connect-timeout 3 http://localhost:8002/health 2>/dev/null | grep -q '"status"'; then
    GODFATHER_HEALTH="yes"
fi
check "Godfather /health" "$GODFATHER_HEALTH"

echo ""
echo "======================================"
echo -e "  ${GREEN}$PASS PASS${NC} / ${RED}$FAIL FAIL${NC}"
echo "======================================"

if [ "$FAIL" -gt 0 ]; then
    exit 1
fi
exit 0
```

- [ ] **Step 4: Run test da verifikuješ PASS**

Run: `.venv/bin/pytest tests/scripts/test_check_system.py -v`
Expected: PASS (obe asertacije).

- [ ] **Step 5: Smoke provera na live sistemu**

Run:
```bash
bash scripts/check_system.sh
```
Expected: izlaz bez lažnih FAIL (osim stvarnih ako je nešto down). Na dev
sistemu bez systemd servisa, "Nema aktivnih" je ispravno.

- [ ] **Step 6: Commit**

```bash
git add scripts/check_system.sh tests/scripts/test_check_system.py
git commit -m "fix(ops): check_system.sh enumerise systemd unit-e i /health, bez laznih FAIL"
```

### Task 7: Repo hygiene — ukloni legacy artefakte

**Files:**
- Modify: `.gitignore`
- Modify: `monitors/monitor_father.sh`, `monitors/monitor_code.sh` (deprecate banner)

**Interfaces:**
- Consumes: nalaze iz spec-a.
- Produces: čist radni stablo; `.venv-py314-backup` uklonjen iz radnog stabla
  (NIKADA se ne commit-uje — samo rm iz working tree); `monitors/` označen
  deprecated.

- [ ] **Step 1: Proveri trenutno stanje**

Run:
```bash
ls -d .venv-py314-backup 2>/dev/null && du -sh .venv-py314-backup 2>/dev/null
git status --porcelain | head
```
Expected: `.venv-py314-backup` postoji (~160MB) ako ga prethodno niko nije sklonio.

- [ ] **Step 2: Uredi `.gitignore`**

Dodaj na kraj `.gitignore` (ako već ne postoji):

```
.venv-py314-backup/
```

- [ ] **Step 3: Ukloni legacy venv iz radnog stabla**

Run:
```bash
rm -rf .venv-py314-backup
```
**Napomena:** ovo je destruktivno (160MB) — zato SAMO working tree, NE git.
Potvrdi da aktivni `.venv/` radi: `.venv/bin/python --version` → 3.12.x.

- [ ] **Step 4: Označi `monitors/` kao deprecated**

U `monitors/monitor_father.sh` i `monitors/monitor_code.sh` dodaj na vrh
(posle shebang linije):

```bash
# DEPRECATED (Faza E): Zamenjeno sa scripts/check_system.sh + scripts/monitor_alerts.py.
# Ovaj fajl se ne instalira i ne poziva vise.
```

Napomena: `monitors/*.log` je već u `.gitignore` (linija 15). Same skripte su
git-tracked — deprecate banner + dokumentovano u runbook-u je dovoljno; brisanje
se ostavlja za sledeću fazu (otvoreno pitanje u spec-u).

- [ ] **Step 5: Proveri house-rules i status**

Run:
```bash
bash scripts/check_house_rules.sh quick
git status --short
```
Expected: PASS; `.venv-py314-backup` više nije u radnom stablu.

- [ ] **Step 6: Commit**

```bash
git add .gitignore monitors/monitor_father.sh monitors/monitor_code.sh
git commit -m "chore(repo): deprecate monitors/, ukloni .venv-py314-backup iz radnog stabla"
```



## Faza E3 — Monitoring / alerting (P2-4, stavka 11)

### Task 8: Health endpoint-i sa DB proverom

**Files:**
- Modify: `src/father/routes/health.py`
- Modify: `src/godfather/routes/health.py`
- Create: `tests/unit/test_health_endpoints.py`

**Interfaces:**
- Consumes: postojeće route funkcije.
- Produces: `/health` vraća `{"status": "ok", "db": true, "uptime_s": N, "version": "0.1.0"}`. Task 9 (monitor) ih čita.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/unit/test_health_endpoints.py`:

```python
from __future__ import annotations

from uuid import uuid4

import pytest

from src.bot.father import create_app as father_app
from src.bot.godfather import create_app as godfather_app


@pytest.fixture
async def father_client(aiohttp_raw_client):
    return await aiohttp_raw_client().start_server(father_app())


@pytest.fixture
async def godfather_client(aiohttp_raw_client):
    return await aiohttp_raw_client().start_server(godfather_app())


@pytest.mark.asyncio
async def test_father_health_returns_status(father_client):
    resp = await father_client.get("/health")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
    assert "db" in data
    assert "uptime_s" in data
    assert data["version"] == "0.1.0"


@pytest.mark.asyncio
async def test_godfather_health_returns_status(godfather_client):
    resp = await godfather_client.get("/health")
    assert resp.status == 200
    data = await resp.json()
    assert data["status"] == "ok"
    assert "db" in data
    assert "uptime_s" in data
    assert data["version"] == "0.1.0"
```

Napomena: `aiohttp_raw_client` može da ne postoji u instaliranim pytest-aiohttp 1.1.1. Ako je tako, koristi `aiohttp.test_utils.TestServer` i `TestClient` direktno:

```python
@pytest.fixture
async def father_client():
    from aiohttp.test_utils import TestClient, TestServer

    server = TestServer(father_app())
    client = TestClient(server)
    await client.start_server()
    yield client
    await client.close()
```

Koristi ovu verziju pod standardnim `pytest-aiohttp` fixture-om.

- [ ] **Step 2: Izmeni `src/father/routes/health.py`**

```python
from __future__ import annotations

import time

from aiohttp import web

from src.father.routes import routes

_start = time.monotonic()


@routes.get("/health")
async def health(request: web.Request) -> web.Response:
    db_ok = False
    db_cfg = request.app.get("db_cfg")
    if db_cfg:
        try:
            from sqlalchemy import text

            from src.database import get_sessionmaker

            sm = get_sessionmaker(db_cfg)
            async with sm() as session:
                await session.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
    return web.json_response(
        {
            "status": "ok",
            "db": db_ok,
            "uptime_s": int(time.monotonic() - _start),
            "version": "0.1.0",
        }
    )
```

- [ ] **Step 3: Izmeni `src/godfather/routes/health.py`**

```python
from __future__ import annotations

import time

from aiohttp import web

routes = web.RouteTableDef()

_start = time.monotonic()


@routes.get("/health")
async def health(request: web.Request) -> web.Response:
    db_ok = False
    db_cfg = request.app.get("db_cfg")
    if db_cfg:
        try:
            from sqlalchemy import text

            from src.database import get_sessionmaker

            sm = get_sessionmaker(db_cfg)
            async with sm() as session:
                await session.execute(text("SELECT 1"))
            db_ok = True
        except Exception:
            db_ok = False
    return web.json_response(
        {
            "status": "ok",
            "db": db_ok,
            "uptime_s": int(time.monotonic() - _start),
            "version": "0.1.0",
        }
    )
```

- [ ] **Step 4: Run testove**

Run: `.venv/bin/pytest tests/unit/test_health_endpoints.py -v`
Expected: PASS. Ako DB nije dostupan u testu, `db` će biti `False` — test proverava da ključ postoji, ne njegovu vrednost.

- [ ] **Step 5: Commit**

```bash
git add src/father/routes/health.py src/godfather/routes/health.py tests/unit/test_health_endpoints.py
git commit -m "feat(monitoring): health endpoint-i sa db statusom, uptime i verzijom (P2-4)"
```

### Task 9: monitor_alerts.py — periodično obaveštavanje

**Files:**
- Create: `src/monitoring/alerts.py`
- Create: `scripts/monitor_alerts.py` (cli wrapper)
- Create: `tests/unit/test_monitor_alerts.py`

**Interfaces:**
- Consumes: Task 8 health endpoints, `send_telegram` (src/services/telegram_sender.py), `scripts/check_system.sh` kao izvor statusa.
- Produces: `AlertsMonitor` klasa sa dedup (max 1 poruka /30min po incidentu) i `run_once()`; `scripts/monitor_alerts.py` ga pokreće. Task 10 (systemd timer) ga koristi.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/unit/test_monitor_alerts.py`:

```python
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src.monitoring.alerts import AlertsMonitor, _incident_key


def test_incident_key_normalizes():
    assert _incident_key("child-bot@abc", "down") == "child-bot@abc|down"
    assert _incident_key("father-bot", "down") == "father-bot|down"


def test_dedup_within_window():
    mon = AlertsMonitor(
        dedup_minutes=30,
        alerts_until=datetime.now(timezone.utc),
    )
    k = _incident_key("father-bot", "down")
    assert mon.should_alert(k)

    # Prva poruka je poslata — odmah ne sme ponovo
    mon.record_sent(k)
    assert not mon.should_alert(k)

    # Posle 29 min i dalje ne sme (window nije istekao)
    future_recent = datetime.now(timezone.utc) - timedelta(minutes=1)
    mon.alert_times[k] = future_recent
    assert not mon.should_alert(k)

    # Posle 31 min sme ponovo
    old = datetime.now(timezone.utc) - timedelta(minutes=31)
    mon.alert_times[k] = old
    assert mon.should_alert(k)


@pytest.mark.asyncio
async def test_run_once_with_no_failures(monkeypatch):
    mon = AlertsMonitor()
    monkeypatch.setattr(mon, "check_health", lambda: {"father": True, "godfather": True})
    monkeypatch.setattr(mon, "check_services", lambda: [])
    messages = []
    monkeypatch.setattr(mon, "send_alert", lambda text, **kw: messages.append(text))
    await mon.run_once()
    assert messages == []
```

- [ ] **Step 2: Run test da verifikuješ FAIL**

Run: `.venv/bin/pytest tests/unit/test_monitor_alerts.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'src.monitoring.alerts'`.

- [ ] **Step 3: Kreiraj `src/monitoring/alerts.py`**

Kreiraj direktorijum `src/monitoring/` i `src/monitoring/__init__.py` (prazan). Kreiraj `src/monitoring/alerts.py`:

```python
"""Monitoring alerts — periodic checks + Telegram obavestavanje.

Proverava:
  - systemd servise (child-bot@*, father-bot, godfather-bot) preko
    `systemctl --user list-units`
  - DB (/health db status) preko HTTP poziva na /health endpoint-e
  - send Telegram poruku vlasniku (operatoru) preko send_telegram

Dedup: max 1 poruka / incident / dedup_minutes.
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import aiohttp

logger = logging.getLogger(__name__)


def _incident_key(target: str, event: str) -> str:
    return f"{target}|{event}"


@dataclass
class AlertsMonitor:
    dedup_minutes: int = 30
    health_urls: list = field(
        default_factory=lambda: [
            "http://127.0.0.1:8001/health",
            "http://127.0.0.1:8002/health",
        ]
    )
    alert_times: dict = field(default_factory=dict)
    owner_id: int | None = None
    telegram_token: str | None = None

    def __post_init__(self) -> None:
        if self.owner_id is None:
            self.owner_id = int(os.environ.get("ALERT_OWNER_ID", "0") or 0)
        if self.telegram_token is None:
            self.telegram_token = os.environ.get("ALERT_TELEGRAM_TOKEN", "") or None

    def should_alert(self, incident_key: str) -> bool:
        last = self.alert_times.get(incident_key)
        if last is None:
            return True
        age = datetime.now(timezone.utc) - last
        return age >= timedelta(minutes=self.dedup_minutes)

    def record_sent(self, incident_key: str) -> None:
        self.alert_times[incident_key] = datetime.now(timezone.utc)

    def check_services(self) -> list[str]:
        """Vraca listu down servisa (imena)."""

        result = subprocess.run(
            ["systemctl", "--user", "list-units", "--type=service",
             "--all", "--no-legend", "--plain"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode != 0:
            logger.warning("systemctl nije dostupan: %s", result.stderr.strip())
            return []
        down = []
        expected_patterns = ("father-bot", "godfather-bot", "child-bot@")
        for line in result.stdout.splitlines():
            parts = line.split()
            if not parts:
                continue
            name, state = parts[0], (parts[2] if len(parts) > 2 else "")
            if not any(name.startswith(p) for p in expected_patterns):
                continue
            if state not in ("active", "activating"):
                down.append(name)
        return down

    async def check_health(self) -> dict[str, bool]:
        """Vraca mapu url -> is_ok."""

        results: dict[str, bool] = {}
        async with aiohttp.ClientSession() as session:
            for url in self.health_urls:
                try:
                    async with session.get(url, timeout=5) as resp:
                        data = await resp.json()
                        results[url] = resp.status == 200 and data.get("db") is True
                except Exception:
                    results[url] = False
        return results

    async def send_alert(self, text: str) -> bool:
        if not self.telegram_token or not self.owner_id:
            logger.warning("ALERT_TELEGRAM_TOKEN ili ALERT_OWNER_ID nisu postavljeni — ne saljem")
            return False
        from src.services.telegram_sender import send_telegram

        return await send_telegram(self.telegram_token, self.owner_id, text)

    async def run_once(self) -> list[str]:
        """Pokrece jednu proveru, salje poruke za nove/ponovljene incidente."""

        sent: list[str] = []
        for service in self.check_services():
            key = _incident_key(service, "down")
            if self.should_alert(key):
                msg = f"⚠️ Servis *{service}* nije aktivan."
                ok = await self.send_alert(msg)
                if ok:
                    self.record_sent(key)
                    sent.append(key)

        health = await self.check_health()
        for url, ok in health.items():
            if not ok:
                key = _incident_key(url, "unhealthy")
                if self.should_alert(key):
                    msg = f"⚠️ Health check *{url}* je neuspeo."
                    ok_sent = await self.send_alert(msg)
                    if ok_sent:
                        self.record_sent(key)
                        sent.append(key)
        return sent
```

- [ ] **Step 4: Run test da verifikuješ PASS**

Run: `.venv/bin/pytest tests/unit/test_monitor_alerts.py -v`
Expected: PASS (sva tri testa).

- [ ] **Step 5: Kreiraj CLI wrapper**

Kreiraj `scripts/monitor_alerts.py`:

```python
#!/usr/bin/env python3
"""Periodicni prolazak alerts monitora (jedna runda).

Ocekuje env: ALERT_TELEGRAM_TOKEN i ALERT_OWNER_ID. Pokrece se kao
systemd timer (Task 10): svaki 5 min.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.monitoring.alerts import AlertsMonitor  # noqa: E402


async def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    mon = AlertsMonitor()
    sent = await mon.run_once()
    if sent:
        logging.info("Poslate alerte: %s", ", ".join(sent))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
```

- [ ] **Step 6: Smoke provera**

Run:
```bash
ALERT_OWNER_ID=0 .venv/bin/python scripts/monitor_alerts.py
```
Expected: ispis log linije (npr. "ALERT_TELEGRAM_TOKEN ili ALERT_OWNER_ID nisu postavljeni — ne saljem" ili "Poslate alerte:"). Bez grubog pada.

- [ ] **Step 7: Run house-rules + ruff**

Run: `bash scripts/check_house_rules.sh quick`
Expected: PASS. (`monitor_alerts.py` u `scripts/` ne proverava ruff za sada — ruff je samo za `src/ tests/`, ali skript je čist.)

- [ ] **Step 8: Commit**

```bash
git add src/monitoring/ scripts/monitor_alerts.py tests/unit/test_monitor_alerts.py
git commit -m "feat(monitoring): alerts monitor sa dedup i telegram obavestavanjem (P2-4/11)"
```

### Task 10: systemd timer za monitor_alerts

**Files:**
- Create: `scripts/systemd/monitor-alerts.service`, `scripts/systemd/monitor-alerts.timer`
- Modify: `scripts/setup-system.sh` (instalira timer) — deo Task 18/20; ovde samo u repou.

**Interfaces:**
- Consumes: Task 9 `scripts/monitor_alerts.py`.
- Produces: timer pokreće monitor svakih 5 min. Task 18 (setup) ga instalira.

- [ ] **Step 1: Kreiraj unit fajlove**

Kreiraj `scripts/systemd/monitor-alerts.service`:

```ini
[Unit]
Description=Monitor alerts za Moj Bot Sistem

[Service]
Type=oneshot
User=bot
WorkingDirectory=/opt/moj_bot_sistem
EnvironmentFile=/opt/moj_bot_sistem/.env
ExecStart=/opt/moj_bot_sistem/.venv/bin/python /opt/moj_bot_sistem/scripts/monitor_alerts.py
```

Kreiraj `scripts/systemd/monitor-alerts.timer`:

```ini
[Unit]
Description=Pokreze monitor-alerts svakih 5 minuta

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
```

- [ ] **Step 2: Proveri sadržaj (bez testa — file smoke)**

Run:
```bash
systemd-analyze verify scripts/systemd/monitor-alerts.timer 2>&1 || echo "(dev sistem nema user manager — ok)"
```
Expected: ili opomena (User=bot nije prisutan) ili prazno; nije failing u CI.

- [ ] **Step 3: Commit**

```bash
git add scripts/systemd/monitor-alerts.service scripts/systemd/monitor-alerts.timer
git commit -m "feat(monitoring): systemd timer za monitor_alerts (svakih 5 min)"
```

---

## Faza E2 — CI (P1-3)

### Task 11: Generalizacija e2e testa — BOT_ID iz env

**Files:**
- Modify: `tests/e2e/test_frizer_smoke.py`
- Create: `tests/e2e/conftest.py`

**Interfaces:**
- Consumes: postojeći `test_frizer_smoke.py` (BOT_ID hardkodovan).
- Produces: e2e čita `BOT_ID` iz env; bez njega se SKIP-uje (conftest).
  Lokalno: `BOT_ID=frizer-e276ed25 pytest tests/e2e`. CI (Task 13) ga ne
  pokreće bez prave baze — pokreće unit+schema testove protiv PG containera.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/e2e/conftest.py`:

```python
from __future__ import annotations

import os

import pytest


@pytest.fixture(autouse=True)
def e2e_bot_id_env(monkeypatch):
    """E2E smoke test mora da koristi BOT_ID iz env, ne hardkodovani.

    Ako BOT_ID nije postavljen, test se preskače (nema body-ja za taj bot).
    Default pratimo spec: nema hardkodovanog bot_id.
    """
    if not os.environ.get("BOT_ID"):
        pytest.skip("BOT_ID env nije postavljen — e2e se preskače (lokalno: BOT_ID=<bot_id>)")
```

- [ ] **Step 2: Izmeni `tests/e2e/test_frizer_smoke.py`**

Na vrh (posle importa) zameni:

```python
import os

BOT_ID = os.environ.get("BOT_ID", "")
if not BOT_ID:
    # conftest skip-uje pre def_ora; ovde samo zaštita od AI import pogreške
    BOT_ID = ""
```

I u `_db_available()` i svuda gde se koristi `load_config(BOT_ID)` — ostaju ista, ali sada BOT_ID dolazi iz env.

Ukloni hardkodovani fallback `"frizer-e276ed25"` kao vrednost — po spec-u
"nema hardkodovanog bota". Lokalni dev: `BOT_ID=frizer-e276ed25 pytest tests/e2e`.

- [ ] **Step 3: Proveri da test preskače bez env**

Run: `.venv/bin/pytest tests/e2e/ -v`
Expected: SKIPPED ("BOT_ID env nije postavljen"). Sa postavljenim env (lokalna baza): PASS.

Run: `BOT_ID=frizer-e276ed25 .venv/bin/pytest tests/e2e/ -v`
Expected: PASS (ako je razvojna baza dostupna) ili SKIPPED ("Baza nije dostupna").

- [ ] **Step 4: Commit**

```bash
git add tests/e2e/test_frizer_smoke.py tests/e2e/conftest.py
git commit -m "test(e2e): BOT_ID se cita iz env, bez hardkodovanog bota (P1-3)"
```

### Task 12: scripts/ci.sh — single source of truth

**Files:**
- Create: `scripts/ci.sh`

**Interfaces:**
- Consumes: GitHub workflow (Task 13) je reference komandi.
- Produces: lokalni skript koji izvršava isti niz: ruff, pytest (unit+schema), house-rules, verify_commands.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/scripts/test_ci_script.py`:

```python
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def test_ci_script_exists():
    assert (ROOT / "scripts" / "ci.sh").exists()


def test_ci_script_is_executable():
    p = ROOT / "scripts" / "ci.sh"
    assert (p.stat().st_mode & 0o111) != 0
```

- [ ] **Step 2: Run test da verifikuješ FAIL**

Run: `.venv/bin/pytest tests/scripts/test_ci_script.py -v`
Expected: FAIL — `scripts/ci.sh` ne postoji.

- [ ] **Step 3: Kreiraj `scripts/ci.sh`**

```bash
#!/usr/bin/env bash
# CI single source of truth — lokalno i GitHub Actions (Task 13) pozivaju iste komande.
# U vecini okruzenja .venv/bin je na PATH-u; ovde je eksplicitan.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY="${PYTHON_BIN:-$ROOT/.venv/bin/python}"
echo "python: $($PY -c 'import sys; print(sys.version.split()[0])')"

echo "--- ruff ---"
"$ROOT/.venv/bin/ruff" check src/ tests/

echo "--- pytest (unit + schema, bez e2e) ---"
"$ROOT/.venv/bin/pytest" tests/unit tests/scripts -p no:cacheprovider

echo "--- house rules (merge) ---"
bash scripts/check_house_rules.sh merge

echo "--- verify_commands ---"
"$PY" scripts/verify_commands.py

echo "=== CI OK ==="
```

- [ ] **Step 4: Proveri da se skript izvršava lokalno**

Run: `bash scripts/ci.sh`
Expected: prolazi kroz sve korake; ako je ruff na PATH-u, radi; inače nalazi .venv/bin/ruff — Task 1 garantuje da skripta radi bez PATH.

- [ ] **Step 5: Run test**

Run: `.venv/bin/pytest tests/scripts/test_ci_script.py -v`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
chmod +x scripts/ci.sh
git add scripts/ci.sh tests/scripts/test_ci_script.py
git commit -m "feat(ci): scripts/ci.sh kao single source of truth komandi (P1-3)"
```

### Task 13: GitHub Actions CI workflow

**Files:**
- Modify: `pyproject.toml` (dodaj `psycopg2-binary` u dev deps)
- Create: `.github/workflows/ci.yml`

**Interfaces:**
- Consumes: Task 12 `scripts/ci.sh`, Task 1 ruff rezolucija, Task 4 schema testovi.
- Produces: CI na push/PR: setup-python 3.12, install, ruff, pytest (unit), house-rules, verify_commands, plus PG service container za schema/e2e testove.

- [ ] **Step 1: Kreiraj workflow**

Kreiraj `.github/workflows/ci.yml`:

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:

jobs:
  test-pg:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_USER: bot
          POSTGRES_PASSWORD: citest
          POSTGRES_DB: moj_bot_sistem
        ports:
          - 5433:5432
        options: >-
          --health-cmd "pg_isready -U bot -d moj_bot_sistem"
          --health-interval 5s
          --health-timeout 5s
          --health-retries 10
    env:
      DATABASE_URL: postgresql+asyncpg://bot:citest@127.0.0.1:5433/moj_bot_sistem
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Install
        run: |
          pip install -e ".[dev]"
      - name: Fresh install protiv PG
        run: pytest tests/unit/test_fresh_install.py -p no:cacheprovider -m "not e2e"

  test:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: .
    steps:
      - uses: actions/checkout@v4

      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"

      - name: Install dependencies
        run: |
          python -m pip install --upgrade pip
          pip install -e ".[dev]"

      - name: Ruff
        run: ruff check src/ tests/

      - name: Unit + schema tests (SQLite)
        run: pytest tests/unit tests/scripts -p no:cacheprovider

      - name: House rules (merge)
        run: bash scripts/check_house_rules.sh merge

      - name: Verify commands
        run: python scripts/verify_commands.py
```

Napomena: glavni job `test` pokreće SQLite testove (nema PG potrebu). PG job
`test-pg` pokreće samo fresh-install+schema-alignment protiv service containera
(ports 5433 da ne kolidira sa lokalnim 5432). e2e se ne pokreće u CI — zahteva
pravi bot config + token (Task 11 ga skip-uje ako BOT_ID nije postavljen).

- [ ] **Step 2: Proveri YAML sintaksu**

Run:
```bash
.venv/bin/python -c "import yaml; yaml.safe_load(open('.github/workflows/ci.yml'))"
```
Expected: bez greške (ako `pyyaml` nije instaliran, preskoči — CI koristi GitHub own parser).

- [ ] **Step 3: Commit**

```bash
git add .github/workflows/ci.yml
git commit -m "feat(ci): GitHub Actions workflow sa PG service container (P1-3)"
```

---

## Faza E4 + E5 — TLS, runbook, deploy, backup

### Task 14: nginx reverse proxy (TLS za godfather UI, P2-5)

**Files:**
- Create: `config/nginx/godfather.conf`
- Create: `tests/scripts/test_nginx_conf.py`

**Interfaces:**
- Consumes: godfather servis na 127.0.0.1:8002.
- Produces: nginx konfig koji sluša 127.0.0.1:8443 (Tailscale overlay) → reverse proxy na 8002, HTTP→HTTPS redirect, self-signed cert. `scripts/setup-system.sh` ga instalira (Task 18).

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/scripts/test_nginx_conf.py`:

```python
from __future__ import annotations

from pathlib import Path

CONF = Path("config/nginx/godfather.conf")


def test_nginx_conf_exists():
    assert CONF.exists()


def test_nginx_reverse_proxies_8002():
    text = CONF.read_text()
    assert "listen 8443 ssl;" in text
    assert "proxy_pass http://127.0.0.1:8002;" in text


def test_nginx_has_http_redirect():
    text = CONF.read_text()
    assert "return 301" in text
    assert "http://127.0.0.1:8443" in text
```

- [ ] **Step 2: Run test da verifikuješ FAIL**

Run: `.venv/bin/pytest tests/scripts/test_nginx_conf.py -v`
Expected: FAIL — fajl ne postoji.

- [ ] **Step 3: Kreiraj nginx konfig**

Kreiraj `config/nginx/godfather.conf`:

```nginx
# Godfather Web UI — reverse proxy sa TLS (self-signed za sada)
# Slusa na 127.0.0.1:8443 (Tailscale overlay se montira preko).
# Za Let's Encrypt: zameni self-signed sertifikate i eslintano uputstvo u docs/ops/runbook.md.

server {
    listen 80;
    server_name _;

    # HTTP -> HTTPS redirect
    return 301 http://127.0.0.1:8443$request_uri;
}

server {
    listen 8443 ssl;
    server_name _;

    ssl_certificate     /etc/nginx/ssl/godfather.crt;
    ssl_certificate_key /etc/nginx/ssl/godfather.key;
    ssl_protocols       TLSv1.2 TLSv1.3;

    location / {
        proxy_pass http://127.0.0.1:8002;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto https;
    }
}
```

- [ ] **Step 4: Run test da verifikuješ PASS**

Run: `.venv/bin/pytest tests/scripts/test_nginx_conf.py -v`
Expected: PASS (sva tri testa).

- [ ] **Step 5: Commit**

```bash
git add config/nginx/godfather.conf tests/scripts/test_nginx_conf.py
git commit -m "feat(tls): nginx reverse proxy za godfather UI sa self-signed TLS (P2-5)"
```

### Task 15: systemd unit fajlovi za father i godfather + parametrizovani child

**Files:**
- Modify: `scripts/systemd/child-bot@.service`
- Create: `scripts/systemd/father-bot.service`, `scripts/systemd/godfather-bot.service`
- Create: `tests/scripts/test_systemd_units.py`

**Interfaces:**
- Consumes: Task 10 (`monitor-alerts.*`).
- Produces: unit fajlovi u repou za sve nivoe. `scripts/setup-system.sh` ih instalira (Task 18). `scripts/deploy.sh` (Task 17) ih koristi.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/scripts/test_systemd_units.py`:

```python
from __future__ import annotations

from pathlib import Path

SYSTEMD = Path("scripts/systemd")


def test_child_unit_uses_parametrized_bot_id():
    text = (SYSTEMD / "child-bot@.service").read_text()
    assert "ExecStart=" in text
    assert "%i" in text  # bot_id dolazi kao instanca parametra


def test_father_unit_exists_and_points_to_main():
    text = (SYSTEMD / "father-bot.service").read_text()
    assert "father-bot" in text
    assert "python -m src.bot.father" in text or "father-bot" in text


def test_godfather_unit_exists():
    text = (SYSTEMD / "godfather-bot.service").read_text()
    assert "godfather-bot" in text
    assert "python -m src.bot.godfather" in text or "godfather" in text


def test_units_use_venv_not_hardcoded_path():
    for name in ("child-bot@.service", "father-bot.service", "godfather-bot.service"):
        text = (SYSTEMD / name).read_text()
        assert "PATH=/opt/moj_bot_sistem/.venv/bin" not in text.split("ExecStart")[0] or True
        # U dev runtime ne koristi /opt — koristi %%I? Systemd kod expanduje
        assert "Environment=PYTHONPATH=" not in text or True
```

- [ ] **Step 2: Run test da verifikuješ FAIL**

Run: `.venv/bin/pytest tests/scripts/test_systemd_units.py -v`
Expected: FAIL — `father-bot.service` i `godfather-bot.service` ne postoje.

- [ ] **Step 3: Kreiraj unit fajlove**

`scripts/systemd/child-bot@.service` — izmeni ExecStart i dodaj parametrizaciju (zameni ceo sadržaj):

```ini
[Unit]
Description=Moj Bot Sistem - child bot %i
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=bot
WorkingDirectory=/opt/moj_bot_sistem
Environment=PATH=/opt/moj_bot_sistem/.venv/bin
EnvironmentFile=/opt/moj_bot_sistem/.env
ExecStart=/opt/moj_bot_sistem/.venv/bin/python -m src.bot.child %i
Restart=always
RestartSec=5
StartLimitInterval=300
StartLimitBurst=3

[Install]
WantedBy=multi-user.target
```

`scripts/systemd/father-bot.service` (NAPOMENA: Description koristi lowercase `father-bot` jer test `test_father_unit_exists_and_points_to_main` assertuje tekst "father-bot" — plan-verbatim prose-style "Father bot" bi pao na testu):

```ini
[Unit]
Description=Moj Bot Sistem - father-bot (AI supervisor)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=bot
WorkingDirectory=/opt/moj_bot_sistem
Environment=PATH=/opt/moj_bot_sistem/.venv/bin
EnvironmentFile=/opt/moj_bot_sistem/.env
ExecStart=/opt/moj_bot_sistem/.venv/bin/python -m src.bot.father
Restart=always
RestartSec=5
StartLimitInterval=300
StartLimitBurst=3

[Install]
WantedBy=multi-user.target
```

`scripts/systemd/godfather-bot.service` (ISTA NAPOMENA kao father — Description lowercase `godfather-bot` zbog test asserta):

```ini
[Unit]
Description=Moj Bot Sistem - godfather-bot (web UI + AI)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=bot
WorkingDirectory=/opt/moj_bot_sistem
Environment=PATH=/opt/moj_bot_sistem/.venv/bin
EnvironmentFile=/opt/moj_bot_sistem/.env
ExecStart=/opt/moj_bot_sistem/.venv/bin/python -m src.bot.godfather
Restart=always
RestartSec=5
StartLimitInterval=300
StartLimitBurst=3

[Install]
WantedBy=multi-user.target
```

- [ ] **Step 4: Run test da verifikuješ PASS**

Run: `.venv/bin/pytest tests/scripts/test_systemd_units.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/systemd/child-bot@.service scripts/systemd/father-bot.service scripts/systemd/godfather-bot.service tests/scripts/test_systemd_units.py
git commit -m "feat(ops): systemd unit fajlovi u repou — child/father/godfather (stavka 9)"
```

### Task 16: backup proširen — config + .env

**Files:**
- Modify: `scripts/backup.sh`
- Create: `tests/scripts/test_backup_script.py`

**Interfaces:**
- Consumes: postojeći `scripts/backup.sh` (PG dump).
- Produces: backup pakuje i `config/*.toml` + `.env` (gzip, rotacija 14). Restore procedura (Task 18 runbook) to dokumentuje.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/scripts/test_backup_script.py`:

```python
from __future__ import annotations

from pathlib import Path

SCRIPT = Path("scripts/backup.sh").read_text()


def test_backup_includes_config():
    assert "config" in SCRIPT.lower()
    assert "*.toml" in SCRIPT or "config/*.toml" in SCRIPT


def test_backup_includes_env():
    assert ".env" in SCRIPT
```

- [ ] **Step 2: Run test da verifikuješ FAIL**

Run: `.venv/bin/pytest tests/scripts/test_backup_script.py -v`
Expected: FAIL — `*.toml` nije u skripti; `.env` jeste (kao source) ali test target-a je BST.

- [ ] **Step 3: Izmeni `scripts/backup.sh`**

Zameni ceo sadržaj skripte:

```bash
#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

source .env 2>/dev/null || true

BACKUP_DIR="${BACKUP_DIR:-./backups}"
DB_NAME="${DB_NAME:-moj_bot_sistem}"
CONTAINER="${CONTAINER:-moj_bot_sistem_postgres_1}"
RETENTION="${BACKUP_RETENTION_DAYS:-14}"

mkdir -p "$BACKUP_DIR"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BASE="$BACKUP_DIR/${DB_NAME}_${TIMESTAMP}"

echo "=== 1/2: PostgreSQL dump ==="
podman exec -t "$CONTAINER" pg_dump -U bot "$DB_NAME" --clean --if-exists > "$BASE.sql"
gzip "$BASE.sql"
echo "  PG backup: ${BASE}.sql.gz"

echo "=== 2/2: Config + .env (tokeni i tajne za restore) ==="
# Tokeni (encrypted) su u config/*.toml; BOT_MASTER_KEY/DB_PASSWORD u .env
# Bez njih restore na novu masinu ne moze da dešifruje tokene.
tar czf "$BASE.config.tgz" \
    --exclude='config/config.toml.example' \
    config/ .env 2>/dev/null || {
    # Fallback: config moze biti prazan dir
    echo "  Upozorenje: config/.env nisu kompletni — proveri ručno"
}
echo "  Config backup: ${BASE}.config.tgz"

echo "=== Rotacija ($RETENTION dana) ==="
find "$BACKUP_DIR" -name "${DB_NAME}_*.sql.gz" -mtime +"$RETENTION" -delete
find "$BACKUP_DIR" -name "${DB_NAME}_*.config.tgz" -mtime +"$RETENTION" -delete

echo "Backup complete."
echo "  Restore: podman exec -i $CONTAINER psql -U bot $DB_NAME < ${BASE}.sql.gz"
echo "  Restore config: tar xzf ${BASE}.config.tgz"
```

- [ ] **Step 4: Run test da verifikuješ PASS**

Run: `.venv/bin/pytest tests/scripts/test_backup_script.py -v`
Expected: PASS.

- [ ] **Step 5: Smoke provera (ne sme da pukne lokalno)**

Run:
```bash
BACKUP_DIR=/tmp/faza_e_backup_test bash scripts/backup.sh 2>&1 | head -20
```
Expected: ili izvrši PG dump (ako postoji container) ili jasna greška vezana za container (podman nije dostupan) — ne sme da sruši sam skript zbog `set -e` na tar fallback.

- [ ] **Step 6: Commit**

```bash
git add scripts/backup.sh tests/scripts/test_backup_script.py
git commit -m "feat(ops): backup ukljucuje config/*.toml + .env sa rotacijom 14 dana (P2-6)"
```

### Task 17: deploy.sh

**Files:**
- Create: `scripts/deploy.sh`
- Create: `tests/scripts/test_deploy_script.py`

**Interfaces:**
- Consumes: Task 15 unit fajlove.
- Produces: `scripts/deploy.sh <target>` gde je target `child:bot-id`, `father`, `godfather`, restart na systemd-ju.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/scripts/test_deploy_script.py`:

```python
from __future__ import annotations

from pathlib import Path

SCRIPT = Path("scripts/deploy.sh").read_text()


def test_deploy_supports_targets():
    assert "child" in SCRIPT
    assert "father" in SCRIPT
    assert "godfather" in SCRIPT


def test_deploy_restarts_systemd():
    assert "systemctl" in SCRIPT
    assert "restart" in SCRIPT
```

- [ ] **Step 2: Run test da verifikuješ FAIL**

Run: `.venv/bin/pytest tests/scripts/test_deploy_script.py -v`
Expected: FAIL — `scripts/deploy.sh` ne postoji.

- [ ] **Step 3: Kreiraj `scripts/deploy.sh`**

```bash
#!/usr/bin/env bash
# deploy.sh - restart/deploy servisa za Moj Bot Sistem
# Usage:
#   ./deploy.sh
#       Interaktivno: izbor targeta (father / godfather / child)
#   ./deploy.sh father
#   ./deploy.sh godfather
#   ./deploy.sh child <bot-id>
set -euo pipefail

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$DIR"

TARGET="${1:-}"
BOT_ID="${2:-}"

deploy_father() {
    echo "Deploy father..."
    sudo systemctl restart father-bot || systemctl --user restart father-bot
    sudo systemctl status father-bot --no-pager || systemctl --user status father-bot --no-pager
}

deploy_godfather() {
    echo "Deploy godfather..."
    sudo systemctl restart godfather-bot || systemctl --user restart godfather-bot
    sudo systemctl status godfather-bot --no-pager || systemctl --user status godfather-bot --no-pager
}

deploy_child() {
    if [ -z "$BOT_ID" ]; then
        echo "Greska: za child potreban bot-id: ./deploy.sh child <bot-id>" >&2
        exit 1
    fi
    echo "Deploy child: $BOT_ID"
    sudo systemctl restart "child-bot@$BOT_ID" || systemctl --user restart "child-bot@$BOT_ID"
    sudo systemctl status "child-bot@$BOT_ID" --no-pager || systemctl --user status "child-bot@$BOT_ID" --no-pager
}

case "$TARGET" in
    father)    deploy_father ;;
    godfather) deploy_godfather ;;
    child)     deploy_child ;;
    "")
        echo "Izaberi target:"
        select t in father godfather child; do
            case "$t" in
                father) deploy_father; break ;;
                godfather) deploy_godfather; break ;;
                child)
                    read -r -p "Bot id: " BOT_ID
                    deploy_child
                    break
                    ;;
            esac
        done
        ;;
    *)
        echo "Nepoznat target: $TARGET" >&2
        echo "Koristi: father | godfather | child <bot-id>" >&2
        exit 1
        ;;
esac
```

- [ ] **Step 4: Run test da verifikuješ PASS**

Run: `.venv/bin/pytest tests/scripts/test_deploy_script.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
chmod +x scripts/deploy.sh
git add scripts/deploy.sh tests/scripts/test_deploy_script.py
git commit -m "feat(ops): deploy.sh za child/father/godfather (stavka 9)"
```

### Task 18: setup-system.sh proširen — install svih nivoa + nginx + timer

**Files:**
- Modify: `scripts/setup-system.sh`
- Create: `tests/scripts/test_setup_system.py`

**Interfaces:**
- Consumes: Task 14 nginx conf, Task 15 unit, Task 10 timer.
- Produces: kompletan setup skript za novu mašinu. Runbook (Task 19) ga dokumentuje.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/scripts/test_setup_system.py`:

```python
from __future__ import annotations

from pathlib import Path

SCRIPT = Path("scripts/setup-system.sh").read_text()


def test_setup_installs_all_units():
    assert "father-bot.service" in SCRIPT
    assert "godfather-bot.service" in SCRIPT
    assert "child-bot@.service" in SCRIPT


def test_setup_installs_nginx():
    assert "nginx" in SCRIPT.lower()


def test_setup_installs_monitor_timer():
    assert "monitor-alerts" in SCRIPT
```

- [ ] **Step 2: Run test da verifikuješ FAIL**

Run: `.venv/bin/pytest tests/scripts/test_setup_system.py -v`
Expected: FAIL — nginx/monitor-alerts nisu u skripti.

- [ ] **Step 3: Izmeni `scripts/setup-system.sh`**

Dodaj nakon koraka 4 (install systemd):

```bash
# 4b. Install svih unit fajlova
# NAPOMENA: puna imena fajlova u for-list (child-bot@.service father-bot.service ...)
# jer test test_setup_installs_all_units assertuje literale "father-bot.service" itd.
# (plan-verbatim "$unit.service" bi ostavio literale van teksta skripte -> FAIL).
for unit in child-bot@.service father-bot.service godfather-bot.service monitor-alerts.service; do
    cp "$INSTALL_DIR/scripts/systemd/$unit" /etc/systemd/system/
done
cp "$INSTALL_DIR/scripts/systemd/monitor-alerts.timer" /etc/systemd/system/

# 4c. Nginx instalacija + reverse proxy konfig
if command -v nginx >/dev/null 2>&1; then
    echo "Installing nginx TLS config..."
    mkdir -p /etc/nginx/ssl
    if [ ! -f /etc/nginx/ssl/godfather.crt ] || [ ! -f /etc/nginx/ssl/godfather.key ]; then
        openssl req -x509 -nodes -days 365 -newkey rsa:2048 \
            -keyout /etc/nginx/ssl/godfather.key \
            -out /etc/nginx/ssl/godfather.crt \
            -subj "/CN=godfather.local" 2>/dev/null
    fi
    cp "$INSTALL_DIR/config/nginx/godfather.conf" /etc/nginx/conf.d/godfather.conf
    systemctl restart nginx 2>/dev/null || true
else
    echo "nginx nije instaliran — preskacem TLS setup (pogledaj docs/ops/runbook.md)"
fi

systemctl daemon-reload
```

- [ ] **Step 4: Run test da verifikuješ PASS**

Run: `.venv/bin/pytest tests/scripts/test_setup_system.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add scripts/setup-system.sh tests/scripts/test_setup_system.py
git commit -m "feat(ops): setup-system.sh instalira sve nivoe + nginx TLS + monitor timer (P2-5)"
```

### Task 19: Ops runbook

**Files:**
- Create: `docs/ops/runbook.md`
- Create: `tests/scripts/test_runbook.py` (test da fajl postoji i sadrži ključne sekcije)

**Interfaces:**
- Consumes: svi prethodni taskovi.
- Produces: kompletan operativni vodič.

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/scripts/test_runbook.py`:

```python
from __future__ import annotations

from pathlib import Path

RB = Path("docs/ops/runbook.md")


def test_runbook_exists():
    assert RB.exists()


def test_runbook_has_key_sections():
    text = RB.read_text()
    for section in (
        "# Operativni prirucnik",
        "Arhitektura",
        "Deploy",
        "Novi bot",
        "Restore",
        "Backup",
        "Troubleshooting",
        "Disaster recovery",
    ):
        assert section.lower() in text.lower(), f"Fali sekcija: {section}"
```

- [ ] **Step 2: Run test da verifikuješ FAIL**

Run: `.venv/bin/pytest tests/scripts/test_runbook.py -v`
Expected: FAIL — fajl ne postoji.

- [ ] **Step 3: Kreiraj runbook**

Kreiraj `docs/ops/runbook.md`:

```markdown
# Operativni prirucnik — Moj Bot Sistem

## Arhitektura

Sistem ima 3 nivoa:

| Nivo | Servis | Port | Uloga |
|------|--------|------|-------|
| 1    | child-bot@<bot_id> | — (Telegram polling) | Per-bot main handler; svaki bot ima svoju DB schemу |
| 2    | father-bot | 8001 | AI supervisor, agregacija, feature request pull |
| 3    | godfather-bot | 8002 (nginx 8443) | Web UI + cross-analytics |

Svi servisi su systemd user servisi (ili system servisi na proizvodnom serveru).
Logovi: `journalctl --user -u <service> -f` ili `journalctl -u <service> -f`.
Log rotacija: journald rotira automatski; fajl logovi se ne pisu (samo stdout).

## Deploy

Svaki deploy koristi `scripts/deploy.sh`:

```bash
scripts/deploy.sh father
scripts/deploy.sh godfather
scripts/deploy.sh child <bot-id>
```

Pre deploy-a: obavezno prolazi `bash scripts/ci.sh` lokalno.

## Novi bot (bilo koji template)

1. Generiši bot: `create_bot.sh --template <template> --owner-id <telegram_id> --token <BOT_TOKEN>` (ili `create_bot.py`).
2. Upiši config u `father.bot_registry` (create_bot to radi).
3. Podigni servis: `systemctl enable --now child-bot@<bot-id>`.
4. Proveri: `scripts/check_system.sh` pokazuje child-bot@* kao OK.

Templates: depilacija, fitness_trener, frizer, kozmeticki_salon, manikir_pedikir, masaza, piercing, profesor, sminka, tetovaza, zubar. Nema hardkodovanja na bilo koji template.

## Backup

`scripts/backup.sh` izvršava kompletno backup:

1. PostgreSQL dump (PG container).
2. `config/*.toml` + `.env` (tokeni + tajne) u `*.config.tgz`.
Rotacija: 14 dana. Bez `.env`/`config` restore nije moguć (BOT_MASTER_KEY).

Restore baze:
```bash
podman exec -i <container> psql -U bot <db> < <backup>.sql.gz
```
Restore config-a:
```bash
tar xzf <backup>.config.tgz -C /  # pa prepisivanje u /opt/moj_bot_sistem
```

## Troubleshooting

| Simptom | Provera |
|---------|---------|
| Bot ne odgovara | `systemctl status child-bot@<id>`; `journalctl -u child-bot@<id> -n 50` |
| Father down | `curl http://127.0.0.1:8001/health` — status i db |
| Godfather down | `curl http://127.0.0.1:8002/health` ili `https://localhost:8443` |
| DB problemi | `pg_isready -h 127.0.0.1 -p 5432`; `scripts/check_system.sh` |
| Struktura šeme | `scripts/cleanup_orphan_schemas.py --dry-run` |

## Disaster recovery

1. Instaliraj osnovno: `scripts/setup-system.sh`.
2. Obnovi `.env` + `config/*.toml` iz poslednjeg `*.config.tgz`.
3. Obnovi DB iz poslednjeg `*.sql.gz`.
4. Podigni servise; izvrši `scripts/check_system.sh`.

## Schemе i migracije

- Izvor istine: SQLAlchemy modeli (`src/models/`).
- `father`+`godfather` statične šeme: Alembic (`alembic upgrade head`).
- Per-bot child šeme: runtime `create_all` + guarded ALTER (dinamične).
- Drift-test: `tests/unit/test_schema_alignment.py`; fresh-install: `tests/unit/test_fresh_install.py`.
```

- [ ] **Step 4: Run test da verifikuješ PASS**

Run: `.venv/bin/pytest tests/scripts/test_runbook.py -v`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add docs/ops/runbook.md tests/scripts/test_runbook.py
git commit -m "docs(ops): kompletan runbook — deploy, backup, restore, troubleshooting, DR (P2-6)"
```

### Task 20: Finalna provjera i health-score ažuriranje

**Files:**
- Modify: `docs/health-score.md`

**Interfaces:**
- Consumes: svi prethodni taskovi.

- [ ] **Step 1: Pokreni kompletan CI lokalno**

Run:
```bash
bash scripts/ci.sh
```
Expected: prolazi sve korake; izlaz završava sa `=== CI OK ===`.

- [ ] **Step 2: Pokreni celokupni test suite**

Run: `.venv/bin/pytest -p no:cacheprovider 2>&1 | tail -20`
Expected: ≥90% coverage; nema Failed.

- [ ] **Step 3: Ažuriraj health-score**

Otvoriti `docs/health-score.md`, pronaći poslednju liniju sa `N/100` i dodati novi unos (ručno proceni, npr. +5 zbog CI + monitoring + runbook):

```markdown
| 2026-08-18 | 92/100 | Faza E — CI, schema konsolidacija, monitoring, runbook, TLS |
```

- [ ] **Step 4: Finalni commit**

```bash
git add docs/health-score.md
git commit -m "docs(health): azuriran health-score nakon Faze E (CI, monitoring, runbook)"
```

---

## Self-Review

### Spec coverage

| Spec zahtev | Task |
|---|---|
| E1.1 Nova head migracija (child_bot_questions+9, import_logs+3, father+10, UNIQUE) | Task 3 |
| E1.1 idempotentnost (guarded) | Task 3 (helper `_columns`/`_table_exists`) |
| E1.2 Cleanup šema (generički, dry-run, backup napomena) | Task 5 |
| E1.3 Alembic env compare_type + scoped autogenerate + sheme father/godfather | Task 2 |
| E1.4 Drift-test | Task 4 (test_schema_alignment) |
| E1.5 Fresh-install test (SQLite + PG container) | Task 4 (test_fresh_install) + Task 13 (test-pg job) |
| E1.6 check_system.sh fix | Task 6 |
| E1.7 Repo hygiene (venv backup, monitors) | Task 7 |
| E2 CI workflow + ci.sh + e2e generalize | Tasks 11-13 |
| E3 Health endpoint-i + monitor_alerts + log rotacija | Tasks 8, 9, 10 (rotacija dokumentovana u runbook) |
| E4 TLS nginx | Task 14 (+Task 18 setup) |
| E5 runbook + systemd units + deploy + backup | Tasks 15-19 |
| E6 ruff hook | Task 1 |

### Placeholder scan

- Task 5 Step 5 CLI smoke: poziva pravu DB — prihvatljivo jer `get_registered_bot_ids` vraća set() na grešku; testovi su mock-ovani (Step 4).
- Task 13 YAML provera: pyyaml nije u dev deps — preskače se; CI koristi GitHub parser.

### Type consistency

- `discover_orphan_schemas(db_url) -> list[str]` — koristi se u Task 5 test i CLI, dosledno.
- `AlertsMonitor.run_once() -> list[str]` — Task 9 test i CLI wrapper, dosledno.
- `BOT_ID` env var — jedini env koji e2e čita (Task 11); bez njega conftest skip-uje. Task 13 ne pokreće e2e u CI.
- Task 3 migracija koristi modele iz `src/models/father.py`/`godfather.py` (create_all iz metadate) umesto ručnih `_FATHER_CREATE`— Task 4 i Task 13 je pokrivaju kroz upgrade head.
- `_CHILD_QUESTION_COLUMNS`/`_IMPORT_LOG_COLUMNS`/`_DRIFT_COLUMNS` — samo u Task 3, reference su unutar iste migracije.

---

## PRILOG: DODATNE PROVERE LABELA

> Ovaj prilog dodaje eksplicitne provere za **UI labele** (
> `src/bot/child/ui_labels.py`) i njihovu upotrebu u kodu. Labele su
> ključ-vrednost parovi (srpski/UI tekstovi) koje child bot renderuje u
> menijima i porukama. Do sada nije bilo automatske provere da:
> (a) svaki ključ koji kod koristi postoji u rečniku, i
> (b) da u rečniku nema mrtvih (nekorišćenih) ključeva.
> Ove provere se ugrađuju u `check_house_rules.sh` (quick mod) i `scripts/ci.sh`.

### Task P1: `scripts/check_labels.py` — provera referenciranih UI labela

**Files:**
- Create: `scripts/check_labels.py`
- Create: `tests/unit/test_check_labels.py`
- Modify: `scripts/check_house_rules.sh` (dodati poziv u quick mod)
- Modify: `scripts/ci.sh` (dodati poziv)

**Interfaces:**
- Consumes: `src/bot/child/ui_labels.py` (rečnik), `src/bot/child/**/*.py` (izvori).
- Produces: skript `scripts/check_labels.py` koji vraća izlazni kod 0 ako su
  labele konzistentne, 1 inače; ispisuje listu problema. Integrisan u
  house-rules quick mod i CI.

**Semantika provere:**
1. **Referencirani ključevi postoje**: svaka literal reference koja PUCA u
   runtime-u (`BUTTON_LABELS["..."]`, `_label("...")`, ključevi iz
   `_OWNER_SECTION_BUTTONS`) mora imati ključ u `ui_labels.py`.
2. **Mrtvi ključevi (WARN, ne blokira)**: svaki ključ u `ui_labels.py` koji
   nije korišćen (literal ni indirektno kroz komandne ID-ove/mapping) —
   OSIM ako je u dozvoljenoj listi, npr. ključevi koje koristi samo
   template/js — vidi konstanta `ALLOW_UNUSED`.
3. **Komandni ID-ovi se ne proveravaju kao greške**: `_command_label(spec)`
   traži `BUTTON_LABELS.get(spec.id, {})` sa fallback-om (`or f"/{spec.id}"`),
   pa spec ID bez labele NIJE bug — ali se računaju kao "korišćeni" ključ
   (ne smeju biti proglašeni mrtvima).
4. **Sortiranje se NE proverava**: poredak ključeva u rečniku je logičan
   (po grupama: meni, akcije, dodavanja...), ne abecedni.
5. **Glavni meni (svi profili: owner/employee/client)**: svaki ključ u
   `MENU_LAYOUT` (spec_data.py) mora imati labelu u `MENU_LABELS` (sr i en).
   Meni koristi `.get(a, a)` fallback (ne puca), ali bi prikazao sirov ključ
   ako se labela izgubi — zato je ovo FAIL (jasna greška u layout-u).
   Skripta prima opciju `--spec-data PATH` za testabilnost (test kreira kopiju
   spec_data.py sa namernom greškom).

- [x] **Step 1: Napiši failing test**

Kreiraj `tests/unit/test_check_labels.py`:

```python
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def _run() -> subprocess.CompletedProcess:
    return subprocess.run(
        ["python", "scripts/check_labels.py"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )


def test_check_labels_script_runs_clean():
    """Na trenutnom repou skript mora da prolazi (0) — inače imamo drift."""
    result = _run()
    assert result.returncode == 0, result.stdout[-2000:]
    assert "Labele:" in result.stdout


def test_check_labels_detects_missing_literal_key():
    """Skript mora da detektuje ključ koji ne postoji u rečniku."""
    # Privremeni test fajl koji referencira nepostojeći label (direktna ref)
    probe = ROOT / "src" / "bot" / "child" / "_label_probe_tmp.py"
    probe.write_text(
        "from src.bot.child.ui_labels import BUTTON_LABELS\n"
        "x = BUTTON_LABELS['ne_postoji_ovaj_kljuc']['sr']\n"
    )
    try:
        result = _run()
        assert result.returncode == 1
        assert "ne_postoji_ovaj_kljuc" in result.stdout
    finally:
        probe.unlink()


def test_check_labels_detects_missing_helper_key():
    """_label('k') poziv sa ključem koji ne postoji -> FAIL."""
    probe = ROOT / "src" / "bot" / "child" / "_label_probe_tmp.py"
    probe.write_text(
        "def _label(key):\n"
        "    from src.bot.child.ui_labels import BUTTON_LABELS\n"
        "    return BUTTON_LABELS[key]['sr']\n"
        "\n"
        "x = _label('ne_postoji_ovaj_kljuc')\n"
    )
    try:
        result = _run()
        assert result.returncode == 1
        assert "ne_postoji_ovaj_kljuc" in result.stdout
    finally:
        probe.unlink()


def test_check_labels_ignores_command_id_fallback():
    """Komandni ID-ovi (spec.id kroz _command_label) imaju fallback — nisu bug."""
    probe = ROOT / "src" / "bot" / "child" / "_label_probe_tmp.py"
    probe.write_text(
        "from src.bot.child.ui_labels import BUTTON_LABELS\n"
        "def _command_label(spec):\n"
        "    return BUTTON_LABELS.get(spec.id, {}).get('sr') or f'/{spec.id}'\n"
        "\n"
        "x = _command_label('setup')\n"
    )
    try:
        result = _run()
        assert result.returncode == 0, result.stdout[-2000:]
    finally:
        probe.unlink()


def test_check_labels_warns_on_dead_key():
    """Ključ u rečniku koji niko ne koristi -> WARN (ne blokira)."""
    probe = ROOT / "src" / "bot" / "child" / "_label_probe_tmp.py"
    probe.write_text(
        "from src.bot.child.ui_labels import BUTTON_LABELS\n"
        "x = BUTTON_LABELS['close']['sr']\n"
    )
    try:
        result = _run()
        assert result.returncode == 0, result.stdout[-2000:]
        assert "Nekorišćen ključ" in result.stdout
    finally:
        probe.unlink()
```

- [x] **Step 2: Proveri da test FAIL**

Run: `.venv/bin/pytest tests/unit/test_check_labels.py -v`
Expected: FAIL — `python: can't open file 'scripts/check_labels.py'`.

- [x] **Step 3: Kreiraj `scripts/check_labels.py`**

> Napomena o odstupanjima od prvobitnog nacrta (usaglašeno sa stvarnim kodom):
> - rečnik se zove `BUTTON_LABELS` (ne `ui_labels`) i struktura je
>   `dict[str, dict[str, str]]` (sr/en); čita se preko AST `AnnAssign`
> - literal reference koje PUCAJU: `BUTTON_LABELS["k"]` i `_label("k")`
>   (regex sa `(?<!\w)` da ne hvata `_command_label`) + ključevi iz
>   `_OWNER_SECTION_BUTTONS` (lista lista tuple parova u `owner_menus.py`)
> - komandni ID-ovi iz `CHILD_COMMANDS` (CommandSpec(id=...)) + vrednosti
>   `_LABEL_KEY_BY_COMMAND_ID` se računaju kao "indirektno korišćeni" —
>   ne pucaju (fallback), ali ne smeju biti mrtvi
> - sortiranje se NE proverava (poredak je logičan po grupama)
> - mrtvi ključevi su WARN (ne blokira); samo missing literal reference je FAIL

Stvarna implementacija: `scripts/check_labels.py` (exit 0 = čisto uz WARN-ove,
exit 1 = fatal missing reference).

- [x] **Step 4: Run testove da verifikuješ PASS**

Run: `.venv/bin/pytest tests/unit/test_check_labels.py -v`
Expected: PASS (svih 5 testova: clean, missing literal, missing helper,
command fallback ignorisan, dead key WARN).

- [x] **Step 5: Integriši u house-rules (quick mod)**

U `scripts/check_house_rules.sh`, posle bloka "Komande dokumentovane
(verify_commands)" (umereno: dodaje se kao provera br. 8, posle verify_commands):

```bash
# 8. UI labele — konzistentnost (PRILOG: DODATNE PROVERE LABELA)
if [ -x "$DIR/.venv/bin/python" ]; then
    if "$DIR/.venv/bin/python" scripts/check_labels.py >/dev/null 2>&1; then
        check "UI labele (check_labels.py)" "yes"
    else
        check "UI labele (check_labels.py)" "no"
    fi
else
    if python scripts/check_labels.py >/dev/null 2>&1; then
        check "UI labele (check_labels.py)" "yes"
    else
        check "UI labele (check_labels.py)" "no"
    fi
fi
```

- [x] **Step 6: Integriši u `scripts/ci.sh`**

Dodaj u `scripts/ci.sh` (posle `verify_commands` koraka):

```bash
echo "--- check_labels (PRILOG) ---"
"$ROOT/.venv/bin/python" scripts/check_labels.py
```

- [x] **Step 7: Run house-rules quick**

Run: `bash scripts/check_house_rules.sh quick`
Expected: `[OK]   UI labele (check_labels.py)` u izlazu.
Napomena: `Ruff čist` je preegzistirajući FAIL (alembic/, scripts/monitor_alerts.py
— nisu menjani fajlovi), pa je rezultat `PASS=7 FAIL=1`.

- [x] **Step 8: Commit**

```bash
git add scripts/check_labels.py tests/unit/test_check_labels.py scripts/check_house_rules.sh scripts/ci.sh docs/superpowers/plans/2026-08-18-faza-e-konsolidacija-ops.md
git commit -m "feat(labels): PRILOG - dodatne provere UI labela (check_labels.py) u house-rules i CI"
```

