# Ispravka korena registry kvara — Plan A

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Popraviti `column bot_registry.father_id does not exist` pri kreiranju bota, zaštititi skriptu za čišćenje sirotih šema od brisanja podataka, i verzionisati ručni DDL.

**Architecture:** I1 je izolovana izmena jedne linije u `create_bot` — registry upit mora koristiti `father` šemu bez obzira na `db_cfg` pozivaoca. I2 dodaje čistu, testabilnu funkciju klasifikacije sirotih šema. I3 je idempotentna Alembic revizija.

**Tech Stack:** Python 3.12, SQLAlchemy 2.x async, aiohttp, Alembic, pytest + pytest-asyncio, Ruff.

**Spec:** [2026-09-30-bot-clone-design.md](../specs/2026-09-30-bot-clone-design.md) §2.1 (I1–I3), A9

---

## Global Constraints

- Fajlovi ≤ 400 linija
- Bez inline komentara u kodu; docstring samo za javne funkcije
- Coverage ≥ 90% za izmenjen fajl
- `ruff check` čist
- Korisničke poruke na srpskom
- Bez `DEFAULT ''` na kolonu koja nosi identitet (DGR-8)
- Ne dira tuđe izmene u radnom stablu: `src/bot/child/main.py`, `src/config.py`, `src/godfather/orchestrator/health.py`
- Ne commit-uj dok korisnik ne odobri

### Verifikovano pre planiranja

| Tvrdnja | Dokaz |
|---|---|
| `FatherRegistry` je schema-qualified → `pick_father` ne zavisi od `search_path` | `src/models/godfather.py:13` `__table_args__ = {"schema": GODFATHER_SCHEMA}` |
| `BotRegistry` je schema-ambiguous → koren I1 | `src/models/father/bot_models.py:45` `__table_args__ = {}` |
| `pick_father` vraća `father` kad je `schema_name` prazan | `src/godfather/orchestrator/selection.py:32` `_safe_schema(row.schema_name or FATHER_SCHEMA)` |
| `father.bot_registry` već ima `father_id = father1` | upit: `SELECT bot_id, father_id FROM father.bot_registry` → 1 red |
| Trenutni Alembic head | `d2b3c4d5e6f7` |
| `e3f4a5b6c7d8` je slobodan revision ID | `ls alembic/versions/` → 0 hitova |
| Pydantic 2.x → `model_copy` dostupan | 2.13.4 |

---

## Task 1: I1 — registry upit mora koristiti `father` šemu

**Files:**
- Modify: `src/services/bot_publisher.py:59-69`
- Test: `tests/unit/test_bot_publisher.py`

**Interfaces:**
- Consumes: `DatabaseConfig` (`src/config.py:60`), `FATHER_SCHEMA` (`src/models/father`), `BotRegistry`
- Produces: `_father_scoped(cfg: DatabaseConfig) -> DatabaseConfig` — **privatna** helper, koristi se samo u `create_bot`

### Kontekst

`create_bot` prima `db_cfg` od pozivaoca. `confirm.py:208-210` prosleđuje **godfather** konfiguraciju. Zatim:

```python
# src/services/bot_publisher.py:64
sm = get_sessionmaker(db_cfg)          # search_path = godfather
async with sm() as session:
    result = await session.execute(select(BotRegistry)...)   # → godfather.bot_registry
```

`godfather.bot_registry` postoji ali **nema kolonu `father_id`** → `UndefinedColumnError`.
INSERT na liniji 98 je `INSERT INTO "{father_schema}".bot_registry` — potpuno kvalifikovan, zato radi.

**Fix:** session za registry upit mora biti father-scoped. Sve ostalo ostaje kako jeste —
`pick_father`/`spawn_father` nastavljaju da dobijaju originalni `db_cfg` (neovisni su od
`search_path` jer je `FatherRegistry` schema-qualified u modelu).

- [ ] **Step 1: Napiši test koji pada**

Dodaj na kraj `tests/unit/test_bot_publisher.py`. Treba i import:

```python
from src.config import DatabaseConfig
```

```python
class TestRegistrySchemaScoping:
    async def test_registry_read_uses_father_schema_regardless_of_caller(
        self, tmp_path: Path
    ):
        _set_key()
        seen: list[str] = []

        def _capture(cfg):
            seen.append(cfg.db_schema)
            ctx = MagicMock()
            session = AsyncMock()
            result = MagicMock()
            result.scalar_one_or_none.return_value = MagicMock()
            session.execute.return_value = result
            session.commit = AsyncMock()
            ctx.__aenter__ = AsyncMock(return_value=session)
            ctx.__aexit__ = AsyncMock(return_value=None)
            return MagicMock(return_value=ctx)

        with patch("src.services.bot_publisher.get_sessionmaker", side_effect=_capture):
            await create_bot(
                "dup-schema",
                "tok",
                1,
                "frizer",
                "client",
                db_cfg=DatabaseConfig(db_schema="godfather"),
                config_dir=tmp_path / "config",
            )

        assert seen, "get_sessionmaker nije pozvan"
        assert seen == ["father"], f"registry upit koristi {seen}, ocekivano ['father']"
```

- [ ] **Step 2: Pokreni test i potvrdi da PADA**

Run: `pytest tests/unit/test_bot_publisher.py::TestRegistrySchemaScoping -v`
Expected: **FAIL** — `AssertionError: registry upit koristi ['godfather'], ocekivano ['father']`

Ako test prođe na starom kodu, test je pogrešno napisan — ne nastavlja se dok se ne popravi.

- [ ] **Step 3: Zapuni baseline ostalih testova u fajlu**

Run: `pytest tests/unit/test_bot_publisher.py -v`
Expected: zabeleži tačan broj prolaza/smotina. Ovo je baseline za DGR-17.

**Ne preskači ovaj korak.** `test_returns_409_when_registry_has_bot_id` (linija 100)
patch-uje `get_sessionmaker` sa `return_value=sm` — ako se promeni broj poziva, taj test
može pasti. Treba znati pre promene.

- [ ] **Step 4: Dodaj helper**

U `src/services/bot_publisher.py`, odmah nakon `_load_father_db_cfg` (linija 32):

```python
def _father_scoped(cfg: DatabaseConfig) -> DatabaseConfig:
    return cfg.model_copy(update={"db_schema": FATHER_SCHEMA})
```

- [ ] **Step 5: Primeni fix**

`src/services/bot_publisher.py:64`, promeni jednu liniju:

```python
    sm = get_sessionmaker(_father_scoped(db_cfg))
```

Linija 73 (`pick_father(db_cfg)`) i 76 (`spawn_father(db_cfg)`) ostaju **nedirane** —
`tadb` je `db_cfg`, ne `father_cfg`.

- [ ] **Step 6: Pokreni test i potvrdi da PROLAZI**

Run: `pytest tests/unit/test_bot_publisher.py::TestRegistrySchemaScoping -v`
Expected: **PASS**

- [ ] **Step 7: Pokreni ceo fajl i uporedi sa baseline-om**

Run: `pytest tests/unit/test_bot_publisher.py -v`
Expected: **isti** broj prolaza kao u Step 3 + 1 novi test. Ako je bilo pada, prijavi pre nastavka.

- [ ] **Step 8: Proveri da je `father_id` i dalje nullable bez `DEFAULT ''`**

Run: `pytest tests/unit/test_father_registry_columns.py -v`
Expected: PASS

- [ ] **Step 9: Lint**

Run: `ruff check src/services/bot_publisher.py tests/unit/test_bot_publisher.py`
Expected: `All checks passed!`

- [ ] **Step 10: Commit**

```bash
git add src/services/bot_publisher.py tests/unit/test_bot_publisher.py
git commit -m "fix(bot-publisher): registry upit koristi father semu nezavisno od db_cfg pozivaoca"
```

---

## Task 2: I2 — skripta ne sme obrisati šemu sa podacima

**Files:**
- Modify: `scripts/cleanup_orphan_schemas.py:83-132`
- Test: `tests/unit/test_cleanup_orphan_schemas.py` (novi)

**Interfaces:**
- Consumes: `RESERVED` (linija 28), `_is_reserved` (35), `discover_orphan_schemas` (69)
- Produces:
  - `classify_orphans(orphans: list[str], row_counts: dict[str, int], allowed: set[str]) -> tuple[list[str], list[tuple[str, int]]]` — **čista funkcija**, bez I/O
  - `count_rows(db_url: str, schema: str) -> int` — async, zbroj redova svih tabela u šemi; baca `ValueError` na nebezbedan naziv
  - `_is_valid_ident(value: str) -> bool` — dozvoljava samo alfanumeričke i `_`
  - CLI: `--allow SCHEMA` (ponovljivo)
  - Exit kod: `1` ako je bilo odbijenih šema sa podacima, `0` ako je čisto

**Zašto čista funkcija:** `discover_orphan_schemas` i `count_rows` zahtevaju DB. Odluka
„da li je šema bezbedna za brisanje" mora da bude testabilna bez DB kontejnera.

- [ ] **Step 1: Napiši testove za čistu funkciju**

Novi fajl `tests/unit/test_cleanup_orphan_schemas.py`:

```python
from __future__ import annotations

from scripts.cleanup_orphan_schemas import classify_orphans


class TestClassifyOrphans:
    def test_empty_schema_is_removable(self):
        removable, refused = classify_orphans(["prazan"], {"prazan": 0}, set())
        assert removable == ["prazan"]
        assert refused == []

    def test_schema_with_rows_is_refused(self):
        removable, refused = classify_orphans(["ziv"], {"ziv": 27}, set())
        assert removable == []
        assert refused == [("ziv", 27)]

    def test_explicit_allow_overrides_rows(self):
        removable, refused = classify_orphans(["ziv"], {"ziv": 27}, {"ziv"})
        assert removable == ["ziv"]
        assert refused == []

    def test_missing_row_count_treated_as_empty(self):
        removable, refused = classify_orphans(["nepoznat"], {}, set())
        assert removable == ["nepoznat"]
        assert refused == []

    def test_mixed_set_keeps_order(self):
        orphans = ["a", "b", "c", "d"]
        counts = {"a": 0, "c": 5}
        removable, refused = classify_orphans(orphans, counts, set())
        assert removable == ["a", "d"]
        assert refused == [("c", 5)]
```

- [ ] **Step 2: Potvrdi da PADAJU**

Run: `pytest tests/unit/test_cleanup_orphan_schemas.py -v`
Expected: **FAIL** — `ImportError: cannot import name 'classify_orphans'`

- [ ] **Step 3: Dodaj čistu funkciju**

U `scripts/cleanup_orphan_schemas.py`, posle `discover_orphan_schemas` (linija 80):

```python
def classify_orphans(
    orphans: list[str],
    row_counts: dict[str, int],
    allowed: set[str],
) -> tuple[list[str], list[tuple[str, int]]]:
    removable: list[str] = []
    refused: list[tuple[str, int]] = []
    for schema in orphans:
        rows = row_counts.get(schema, 0)
        if rows == 0 or schema in allowed:
            removable.append(schema)
        else:
            refused.append((schema, rows))
    return removable, refused
```

- [ ] **Step 4: Potvrdi da PROLAZE**

Run: `pytest tests/unit/test_cleanup_orphan_schemas.py -v`
Expected: **5 passed**

- [ ] **Step 5: Dodaj `count_rows`**

Posle `discover_orphan_schemas`:

```python
def _is_valid_ident(value: str) -> bool:
    return bool(value) and all(c.isalnum() or c == "_" for c in value)


async def count_rows(db_url: str, schema: str) -> int:
    if not _is_valid_ident(schema):
        raise ValueError(f"nebezbedan naziv sheme: {schema!r}")
    engine = create_async_engine(db_url)
    try:
        async with engine.connect() as conn:
            tables = (
                await conn.execute(
                    text(
                        "SELECT table_name FROM information_schema.tables "
                        "WHERE table_schema = :s AND table_type = 'BASE TABLE'"
                    ),
                    {"s": schema},
                )
            ).scalars().all()
            total = 0
            for table in tables:
                if not _is_valid_ident(table):
                    raise ValueError(f"nebezbedan naziv tabele: {table!r}")
                count = (
                    await conn.execute(text(f'SELECT COUNT(*) FROM "{schema}"."{table}"'))
                ).scalar_one()
                total += int(count)
            return total
    finally:
        await engine.dispose()
```

> **AMANDMAN A11 (odobren 2026-09-30):** prvobitna verzija je imala `continue`
> na nevalidno ime tabele. To **pod-brojava** šemu (tabela sa razmakom u imenu se
> preskoči → 0 redova → šema se briše), što ruši cilj Task 2. Odobreno da se
> tretira kao nesigurno: `raise ValueError`. Nalaz revizije Task 2 (Important).
> Uz to, `main` hvata taj `ValueError` (i onaj iz `_is_valid_ident` nad imenom
> šeme) → `log.error` + `return 2`, bez brisanja (isto kao
> `RegistryUnavailableError` putanja).

- [ ] **Step 6: Oživi `count_rows` testom**

**Najpre dopuni postojeći import** — fajl već ima liniju
`from scripts.cleanup_orphan_schemas import classify_orphans` iz Step 1. Zameni je
jednom linijom (ne dodaj drugi import blok):

```python
import pytest

from scripts.cleanup_orphan_schemas import (
    _is_valid_ident,
    classify_orphans,
    count_rows,
)
```

**Pa dodaj** klase na kraj fajla:

```python
class TestIsValidIdent:
    @pytest.mark.parametrize("value", ["child", "frizer_e276ed25", "father1"])
    def test_accepts_legit_identifiers(self, value):
        assert _is_valid_ident(value) is True

    @pytest.mark.parametrize(
        "value", ["", 'a"b', "a;b", "a-b", "a b", 'x"; DROP TABLE y; --']
    )
    def test_rejects_unsafe_identifiers(self, value):
        assert _is_valid_ident(value) is False


class TestCountRowsRejectsUnsafeSchema:
    async def test_rejects_quoted_schema_name(self):
        with pytest.raises(ValueError, match="nebezbedan naziv"):
            await count_rows("postgresql+asyncpg://x/y", 'a"; DROP TABLE z; --')
```

Ukupno 9 testova u fajlu na kraju Plana A (5 iz Step 1 + 4 ovde); kasnije amandmani
A15/A16 dodaju happy-path i helper testove → 30 testova (vidi A15/A16).

**Zašto `count_rows` validira ime šeme:** naziv se interpolira u
`SELECT COUNT(*) FROM "{schema}"."{table}"`. Iako dolazi iz `information_schema`,
provera je nužna jer je `count_rows` javna funkcija koju će Plan B zvati sa `bot_id`-om
poreklom iz HTTP zahteva.

> **AMANDMAN A15 (2026-09-30):** finalni whole-branch review je našao da `count_rows`
> **happy path** (petlja + `SELECT COUNT(*)` + `total +=`) nije pokriven — postojeći
> testovi gađaju samo `raise` guard-ove, a `main` testovi mockuju `count_rows`. To je
> kapija koja odlučuje da li se šema briše, pa pokrivenost mora biti stvarna (plan ≥90%,
> inače regresija koja vrati `0` tiho briše neprazne šeme).
>
> **AMANDMAN A16 (2026-09-30):** fajl `tests/unit/test_cleanup_orphan_schemas.py` je
> nakon A15 prešao granicu od 400 linija (424). Rešenje BEZ novog fajla: novi testovi
> koriste postojeći `_FakeEngine`/`_FakeConn`/`_FakeResult` (bez novog `_ScalarEngine`);
> `TestListSchemas` koristi `_FakeEngine([("father",), ("child",)])`. Da bi se dostiglo
> planom traženih ≥90% pokrivenosti fajla, uz `count_rows` happy path dodati su i testovi
> za `list_schemas` i `drop_schemas` (fake engine sa `begin()`). Konačno: 391 linija,
> pokrivenost skripte 91%. Dodati na kraj fajla:
>
> ```python
> class _CountingResult:
>     def __init__(self, *, tables=None, count=None):
>         self._tables = tables
>         self._count = count
>
>     def scalars(self):
>         return self
>
>     def all(self):
>         return self._tables
>
>     def scalar_one(self):
>         return self._count
>
>
> class _CountingConn:
>     def __init__(self, tables, counts):
>         self._tables = tables
>         self._counts = iter(counts)
>
>     async def __aenter__(self):
>         return self
>
>     async def __aexit__(self, *exc):
>         return False
>
>     async def execute(self, stmt, params=None):
>         if "information_schema.tables" in str(stmt):
>             return _CountingResult(tables=self._tables)
>         return _CountingResult(count=next(self._counts))
>
>
> class TestCountRowsHappyPath:
>     async def test_sums_counts_across_tables(self):
>         engine = _FakeEngine([])
>         engine._conn = _CountingConn(["a", "b", "c"], [0, 5, 3])
>         with patch(
>             "scripts.cleanup_orphan_schemas.create_async_engine", return_value=engine
>         ):
>             total = await count_rows("postgresql+asyncpg://x/y", "shema")
>         assert total == 8
>
>     async def test_zero_tables_returns_zero(self):
>         engine = _FakeEngine([])
>         engine._conn = _CountingConn([], [])
>         with patch(
>             "scripts.cleanup_orphan_schemas.create_async_engine", return_value=engine
>         ):
>             assert await count_rows("postgresql+asyncpg://x/y", "shema") == 0
> ```

- [ ] **Step 7: Potvrdi da PROLAZE**

Run: `pytest tests/unit/test_cleanup_orphan_schemas.py -v`
Expected: **9 passed** u ovoj fazi; posle A15/A16 → **30 passed** (pokrivenost fajla ≥90%)

- [ ] **Step 8: Poveži u `main`**

`scripts/cleanup_orphan_schemas.py`, u `main`:

Dodaj argument (posle `--execute`, linija 98):

```python
    parser.add_argument("--allow", action="append", default=[],
                        help="Sema koja sme da se obrise iako ima redove (ponovljivo)")
```

Zameni deo od linije 124 (`log.info("Pronadjeno %d sirotih shema...")`) do kraja `--execute` grane:

```python
    log.info("Pronadjeno %d sirotih shema: %s", len(orphans), ", ".join(orphans))

    try:
        row_counts = {s: await count_rows(args.db_url, s) for s in orphans}
    except ValueError as exc:
        log.error("Neuspesno brojanje redova: %s", exc)
        return 2

    removable, refused = classify_orphans(orphans, row_counts, set(args.allow))

    if refused:
        log.error(
            "Odbijeno %d shema sa podacima (nisam obrisan): %s",
            len(refused),
            ", ".join(f"{s} ({n} redova)" for s, n in refused),
        )
        log.error(
            "Ako je brisanje namerno, potvrdi: --allow <shema> za svaku"
        )

    if not removable:
        log.info("Nema bezbednih shema za brisanje. Nista nije obrisano.")
        return 1 if refused else 0

    log.info("Bezbedno za brisanje: %s", ", ".join(removable))

    if args.execute:
        log.warning("Brisem %d shema...", len(removable))
        await drop_schemas(args.db_url, removable)
        log.info("Obrisano.")
    else:
        log.info("Dry-run: nista nije obrisano. Pokreni sa --execute da obrises.")
    return 1 if refused else 0
```

**Objašnjenje exit koda:** `1` ako je bilo odbijenih šema, `0` ako je sve čisto. Pozivač
(`make clean-schemas` ili CI) time vidi da su podaci zaustavljeni brisanje.

- [ ] **Step 9: Dry-run na živoj bazi — šema sa redovima mora biti odbijena**

Run: `python3 scripts/cleanup_orphan_schemas.py --dry-run --verbose`
Expected u izlazu: `Odbijeno 1 shema sa podacima` i **`config` (1 red)** u listi
odbijenih; `child`, `father3`, `father9` u listi „Bezbedno za brisanje".

Prethodno stanje (2026-09-30, pre fix-a) bilo je:
`Pronadjeno 4 sirotih shema: child, config, father3, father9`

Izmereno stanje baze (2026-09-30, read-only COUNT):

| šema | tabele | redova |
|---|---|---|
| `child` | 0 | 0 |
| `config` | 23 | 1 |
| `father3` | 0 | 0 |
| `father9` | 0 | 0 |

Dakle `config` je jedina šema sa podacima; `child` je prazna (0 tabela).

**Ovo ne briše ništa.** Ako `config` ipada u „Bezbedno za brisanje" (ili se ne
pojavi u odbijenima), STOP i prijavi — znači da `count_rows` ne radi kako je
napisano.

- [ ] **Step 10: Test exit koda na odbijenoj šemi**

Run: `python3 scripts/cleanup_orphan_schemas.py --dry-run > /dev/null 2>&1; echo $?`
Expected: `1` (jer postoje šeme sa redovima koje nisu u `--allow`)

- [ ] **Step 11: Lint**

Run: `ruff check scripts/cleanup_orphan_schemas.py tests/unit/test_cleanup_orphan_schemas.py`
Expected: `All checks passed!`

- [ ] **Step 12: Proveri limit linija**

Run: `wc -l scripts/cleanup_orphan_schemas.py`
Expected: **≤ 200** (bilo je 136; dodaje se ~45)

Ako prelazi 400, podeli `count_rows` u zaseban modul.

- [ ] **Step 13: Commit**

```bash
git add scripts/cleanup_orphan_schemas.py tests/unit/test_cleanup_orphan_schemas.py
git commit -m "fix(cleanup): odbij brisanje shema sa redovima; dodaj --allow"
```

---

## Task 3: I3 — Alembic revizija `e3f4a5b6c7d8`

**Files:**
- Create: `alembic/versions/e3f4a5b6c7d8_add_bot_registry_clone_provenance.py`
- Modify: `src/models/father/bot_models.py:45-58` (dodaj `cloned_from`)
- Create: `tests/unit/test_bot_registry_columns.py` (novi, prati obrazac `test_father_registry_columns.py`)

**Interfaces:**
- Consumes: `_column_exists` obrazac iz `b0a1c2d3e4f5:22`; head `d2b3c4d5e6f7`
- Produces: kolona `father.bot_registry.cloned_from VARCHAR(255) NULL`

**Obrazac:** postojeći `tests/unit/test_father_registry_columns.py` testira **metadata
modela**, ne živu bazu. Novi test fajl prati isti obrazac — bez DB konekcije.

**Zašto `--` guard na `father_id`:** kolona već postoji u produkciji (ručni ALTER).
Revizija mora biti idempotentna i **ne sme** je ponovo dodavati sa `DEFAULT ''` (DGR-8).
Model je `nullable=True`, pa je `NULL` ispravna odsutna vrednost, a `''` je pogrešna.

- [ ] **Step 1: Zapamti baseline**

Run: `pytest tests/unit/test_father_registry_columns.py -v`
Expected: zabeleži rezultat pre izmene. Fajl postoji (`ls` potvrđuje).

- [ ] **Step 2: Napiši test koji pada**

Kreiraj `tests/unit/test_bot_registry_columns.py`:

```python
"""Provenance kolone BotRegistry modela."""
from src.models.father import BotRegistry


def test_clone_provenance_columns_exist_on_model():
    cols = {c.name for c in BotRegistry.__table__.columns}
    assert {"father_id", "cloned_from"} <= cols


def test_father_id_is_nullable():
    col = BotRegistry.__table__.columns["father_id"]
    assert col.nullable is True


def test_cloned_from_is_nullable():
    col = BotRegistry.__table__.columns["cloned_from"]
    assert col.nullable is True
```

> **AMANDMAN A12 (2026-09-30):** prvobitni test je tvrdio
> `father_id.server_default is None`. To **ne** odgovara postojećem dizajnu: model
> (`bot_models.py:57`) ima `server_default=""`, a produkcijska kolona ima `DEFAULT ''`.
> Uklanjanje tog defaulta je **odvojen** DGR-8/A1 posao, van opsega I3. Test je zato
> ispravljen da pinuje odluku koju I3 zaista nosi: `father_id` je `nullable` (`NULL` je
> dozvoljena odsutna vrednost). Nalaz pre-flight-a Task 3.

- [ ] **Step 3: Potvrdi da PADA**

Run: `pytest tests/unit/test_bot_registry_columns.py -v`
Expected: **1 passed, 1 FAILED, 1 ERROR** — `test_father_id_is_nullable` prolazi već
sada; `test_clone_provenance_columns_exist_on_model` **pada** jer `cloned_from` ne
postoji u modelu; `test_cloned_from_is_nullable` **greši** (`KeyError` na
`BotRegistry.__table__.columns["cloned_from"]`).

- [ ] **Step 4: Proveri da nijedan postojeći test ne pada zbog ovoga**

Run: `pytest tests/unit/test_father_registry_columns.py -v`
Expected: **identično** baseline-u iz Step 1

- [ ] **Step 5: Napiši migraciju**

Kreiraj `alembic/versions/e3f4a5b6c7d8_add_bot_registry_clone_provenance.py`:

```python
"""add clone provenance columns to bot_registry

Revision ID: e3f4a5b6c7d8
Revises: d2b3c4d5e6f7
Create Date: 2026-09-30 00:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "e3f4a5b6c7d8"
down_revision: Union[str, Sequence[str], None] = "d2b3c4d5e6f7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _column_exists(conn, table: str, column: str, schema: str | None) -> bool:
    insp = sa.inspect(conn)
    try:
        cols = insp.get_columns(table, schema=schema)
        return any(c["name"] == column for c in cols)
    except Exception:
        return False


def upgrade() -> None:
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    reg_schema = None if is_sqlite else "father"

    for col_name, col_def in [
        ("father_id", sa.Column("father_id", sa.String(255), nullable=True)),
        ("cloned_from", sa.Column("cloned_from", sa.String(255), nullable=True)),
    ]:
        if _column_exists(conn, "bot_registry", col_name, reg_schema):
            continue
        if is_sqlite:
            op.execute(
                f"ALTER TABLE bot_registry ADD COLUMN {col_name} "
                f"{col_def.type.compile(conn.dialect)}"
            )
        else:
            with op.batch_alter_table("bot_registry", schema=reg_schema) as batch_op:
                batch_op.add_column(col_def)


def downgrade() -> None:
    """Skida SAMO kolonu koju je ova revizija dodala (cloned_from).

    father_id se NE dira: postoji od ranije (ručni ALTER/drift) i nosi
    identitet `father1`; drop bi ga nepovratno obrisao. Revizija poseduje
    samo cloned_from.
    """
    conn = op.get_bind()
    if conn.dialect.name == "sqlite":
        return
    if _column_exists(conn, "bot_registry", "cloned_from", "father"):
        with op.batch_alter_table("bot_registry", schema="father") as batch_op:
            batch_op.drop_column("cloned_from")
```

> **AMANDMAN A14 (2026-09-30):** prvobitni `downgrade()` je bezuslovno dropovao i
> `cloned_from` i `father_id`. Pošto `upgrade()` preskoči postojeći `father_id` (guard),
> `alembic downgrade -1` na produkciji bi obrisao `father1` — tiho, bez oporavka. Nalaz
> finalnog whole-branch review-a (Critical). Ispravka: revizija poseduje samo
> `cloned_from`, pa downgrade skida samo njega; `father_id` ostaje netaknut. Uklanjanje
> `father_id` je (ako ikada) posao zasebne revizije koja ga sama i dodaje.

**Bez `server_default`** po DGR-8. `father_id` se ne dodaje ponovo jer već postoji —
guard to preskače na produkciji, a na svežoj bazi je doda nullable.

- [ ] **Step 6: Primeni na produkciju**

Run: `alembic upgrade head`
Expected: `Running upgrade d2b3c4d5e6f7 -> e3f4a5b6c7d8, add clone provenance...`

**Ovo je prvi korak koji menja šemu.** Pre pokretanja potvrdi sa korisnikom.

- [ ] **Step 7: Proveri rezultat**

Run: `docker exec moj_bot_sistem_postgres_1 psql -U bot -d moj_bot_sistem -c "\d father.bot_registry" | grep -E "cloned_from|father_id"`
Expected: obe kolone prisutne

Run: `docker exec moj_bot_sistem_postgres_1 psql -U bot -d moj_bot_sistem -c "SELECT bot_id, father_id, cloned_from FROM father.bot_registry"`
Expected: `frizer-e276ed25 | father1 | NULL` — **`father_id` NIJE obrisan**

**Ako `father_id` postane prazan, STOP.** To znači da je `DEFAULT ''` negde primenjen. Vrati se i prijavi.

- [ ] **Step 8: Dodaj kolonu u model**

`src/models/father/bot_models.py`, u klasi `BotRegistry` (posle `father_id`, linija 57):

```python
    cloned_from: Mapped[str | None] = mapped_column(String(255), nullable=True)
```

- [ ] **Step 9: Potvrdi da model test PROLAZI**

Run: `pytest tests/unit/test_bot_registry_columns.py -v`
Expected: **PASS**

- [ ] **Step 10: Proveri da je revizija jedini head i da je lanac ispravan**

Run: `alembic heads` i `alembic history | head`
Expected: **`e3f4a5b6c7d8 (head)`** i `d2b3c4d5e6f7 -> e3f4a5b6c7d8`.

> **AMANDMAN A13 (2026-09-30):** prvobitni Step 10 je tražio
> `alembic check` → `No new upgrade operations detected.` **To nije dostižno u ovom
> okruženju.** `alembic check` prijavljuje veliki postojeći drift (mnoge `f_*` tabele u
> `father` šemi) i vraća **FAILED** već na baseline head-u `d2b3c4d5e6f7`, pre bilo kakve
> naše izmene. To je **pre-existing** stanje (metadata vs. reflektovana baza), van opsega
> I3. Umesto te nemoguće provere, Step 10 validira da je revizija ispravno ulančana kao
> jedini head. Pre-existing `alembic check` drift se beleži kao nalaz (backlog), ne
> popravlja ovde. Ne menjati `alembic check` očekivanje nazad na „nula razlika".

- [ ] **Step 11: Proveri `downgrade` NA TESTNOJ BAZI, ne na produkciji**

**NE pokreći `downgrade` na produkcijskoj bazi.** `downgrade()` briše `father_id`, a taj
red nosi `father1` — vrednost koja se gubi bez vraćanja.

Umesto toga, validacija `downgrade` grane na izolovanoj bazi:

Run: `alembic history` i provera da je `downgrade()` definisana u fajlu
Expected: revizija ima i `upgrade()` i `downgrade()`

Ako želiš živu proveru `downgrade`, uradi je na svežoj bazi u kontejneru:

```bash
docker run -d --name moj_bot_test_alembic -e POSTGRES_PASSWORD=bot \
  -e POSTGRES_USER=bot -e POSTGRES_DB=moj_bot_sistem_test postgres:16
# ... podesi DATABASE_URL na test bazu ...
alembic upgrade head && alembic downgrade -1 && alembic upgrade head
```

**Ovo je opciono i ne blokira plan.** Bez ovoga koraka plan je i dalje kompletan.

- [ ] **Step 12: Lint**

Run: `ruff check alembic/versions/e3f4a5b6c7d8_add_bot_registry_clone_provenance.py src/models/father/bot_models.py tests/unit/test_bot_registry_columns.py`
Expected: `All checks passed!`

- [ ] **Step 13: Commit**

```bash
git add alembic/versions/e3f4a5b6c7d8_add_bot_registry_clone_provenance.py src/models/father/bot_models.py tests/unit/test_bot_registry_columns.py
git commit -m "feat(db): dodaj bot_registry.cloned_from i verzioniraj father_id"
```

---

## Završna verifikacija plana

Pokreni **sve zajedno** posle Task 3:

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem

pytest tests/unit/test_bot_publisher.py tests/unit/test_cleanup_orphan_schemas.py \
       tests/unit/test_bot_registry_columns.py -v

ruff check src/services/bot_publisher.py scripts/cleanup_orphan_schemas.py \
          src/models/father/bot_models.py

python3 scripts/cleanup_orphan_schemas.py --dry-run

alembic heads
```

**Kriterijum završetka plana A:**

- [ ] Novi testovi prolaze
- [ ] Baseline testova iz Task 1 Step 3 **nije** pokvaren
- [ ] `ruff` čist
- [ ] `child` se **ne** nudi za brisanje
- [ ] `father.bot_registry.father_id` je i dalje `father1`
- [ ] `alembic heads` prijavljuje tačno jedan head: `e3f4a5b6c7d8`

**Van opsega plana A** (za Plan B): `clone_plan.py`, `data_clone.py`, `bot_cloner.py`,
UI forma, rute, `copy_operational`. Plan A **ne** dodaje nijednu novu rutu — zato ne
zahteva registraciju u `src/godfather/routes/__init__.py`.

## Integracija / merge — odluka (2026-10-01)

> **AMANDMAN A17 (odobren 2026-10-01):** integracija Plan A u `main` se **odlaže**.
> Zapisano da se ne dogodi propust pri kasnijem merge-u.

**Ključna činjenica (provereno):** grana `feat/bot-registry-fix` je bazirana na
**`feat/si67-v1-4-a21`** (`101d577`), **ne na `main`**. `main` je predak naše grane, ali
**ne sadrži SI67 v1-4**:

- `main` (lokalno `653c028`; `origin/main` `58f7fd2`) vs. baza `101d577`.
- `main..HEAD` = **30 commit-ova** = 17 commit-ova Plan A + **13 commit-ova SI67 v1-4**
  (`cb93cf6..101d577`: module split, auto-discovery, golden-set, power-analysis, itd.).
- Plan A **zavisi od SI67 baze**: kolona `father_id` postoji na `101d577`, a **ne
  postoji na `main`**; `src/models/father/bot_models.py` i `src/services/bot_publisher.py`
  se razlikuju (`git diff main 101d577 -- <fajlovi>`).

**Odluka: odložiti integraciju (opcija 3). Zabranjeno do daljeg:**

1. **FF-merge `feat/bot-registry-fix` → `main`** — uvukao bi 13 SI67 v1-4 commit-ova
   koji nisu deo Plan A.
2. **Rebase Plan A na `main`** — konflikti u `bot_models.py`/`bot_publisher.py`
   (`father_id` ne postoji na `main`); stvara drugu, divergentnu kopiju Plan A.

**Put integracije (kada se odluči):** prvo integrisati **`feat/si67-v1-4-a21`**
(`101d577`) u `main`, a zatim Plan A — lanac je linearan, pa je tada integracija Plan A
**trivijalan fast-forward**.

**Okidač za reviziju:** pre bilo kakvog merge-a Plan A, ili kada se odluči sudbina
SI67 v1-4. Praćeno kao **DGR-24** u `docs/superpowers/backlog.md`.
