# Ujedinjen /import sa promocijama i uslugama — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Generalizovati postojeći `/import` sistem da podrži 3 tipa (zaposleni, promocije, usluge) — template, import sa potvrdom, ImportLog/undo, export — plus nova `/obrisi_promociju` komanda.

**Architecture:** Postojeći `src/handlers/bulk_import/` + `src/services/importer/` sistem se generalizuje: `parse_csv` postaje generičan (vraća sirove kolone), svaki tip dobija svoj validator + import executor, `/import` meni bira tip i postavlja `_import_type`, `_dispatch_document` i `handle_import_file` granaju po tipu, export se proširuje. ImportLog dobija nove kolone (migracija). `/obrisi_promociju` je nova komanda u `promotion.py`.

**Tech Stack:** Python 3.14, python-telegram-bot 22.8, SQLAlchemy 2 async, Alembic, pytest-asyncio, unittest.mock.

## Global Constraints

- Svaka promena ima test; testovi u `tests/unit/`; `asyncio_mode = "auto"`.
- pytest-mock NIJE instaliran — koristiti `unittest.mock` (`AsyncMock`, `MagicMock`, `patch`).
- Ruff čist: `.venv/bin/ruff check src tests`.
- Suite: `.venv/bin/pytest tests/unit -q`.
- Commit-ovi unsigned (repo style), bez `git add -A`.
- Nema novih Python zavisnosti.
- Srpski tipovi umanjenja: `procenat`|`iznos`|`cena`; engleski kodovi `percent`|`amount`|`fixed_price` (oboje prihvaćeno, case-insensitive).
- Datumi: `DD.MM.YYYY` i `YYYY-MM-DD` (oba prihvaćena).
- Spec: `docs/superpowers/specs/2026-08-03-promotion-service-import-design.md`.

---

### Task 1: Generički `parse_csv` + `normalize_employee_rows`

**Files:**
- Modify: `src/services/importer/parse.py` (cela datoteka)
- Modify: `src/services/importer/__init__.py` (izvozi)
- Modify: `src/handlers/bulk_import/__init__.py` (poziv `handle_import_file`)
- Test: `tests/unit/test_importer.py` (TestParseCSV klasa), `tests/unit/test_bulk_import.py`

**Interfaces:**
- Consumes: ništa novo.
- Produces: `parse_csv(content: str) -> list[dict[str, Any]]` — generičan, vraća sirove kolone (`{header: value}`), strip ključeva i vrednosti, prazni redovi preskočeni (DictReader to već radi). `parse_json` NEPROMENJEN.
  `normalize_employee_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]` — uzima generičke redove i mapira u šemu zaposlenih: `name`, `telegram_id`, `phone`, `day` (int ili prazno), `start_time`, `end_time`, `services` (lista iz `services` stringa razbijenog po zarezu).

**Background:** Trenutni `parse_csv` u `src/services/importer/parse.py` hardkoduje šemu zaposlenih (razbija `services` po zarezu, parsira `day` u int). Da bi promocije/usluge koristile isti parser, `parse_csv` vraća SIROVE kolone, a šema-se specifično mapiranje se seli u `normalize_employee_rows`.

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_importer.py`, prepisati `TestParseCSV` i dodati `TestNormalizeEmployeeRows`:

```python
from src.services.importer import parse_csv, parse_json, normalize_employee_rows


class TestParseCSV:
    def test_parse_valid_csv_generic(self):
        rows = parse_csv(CSV_VALID)
        assert len(rows) == 3
        assert rows[0]["name"] == "Marko"
        # generican parser: services ostaje string, day ostaje string
        assert rows[0]["services"] == "šišanje"
        assert rows[0]["day"] == "0"

    def test_parse_csv_empty(self):
        rows = parse_csv("name,telegram_id,phone,day,start_time,end_time,services")
        assert rows == []


class TestNormalizeEmployeeRows:
    def test_normalizes_employee_schema(self):
        raw = [
            {
                "name": "Marko",
                "telegram_id": "",
                "phone": "",
                "day": "0",
                "start_time": "09:00",
                "end_time": "17:00",
                "services": "šišanje,farbanje",
            }
        ]
        rows = normalize_employee_rows(raw)
        assert rows[0]["name"] == "Marko"
        assert rows[0]["day"] == 0
        assert rows[0]["services"] == ["šišanje", "farbanje"]

    def test_normalizes_empty_services_to_list(self):
        raw = [{"name": "Jelena", "services": "", "day": ""}]
        rows = normalize_employee_rows(raw)
        assert rows[0]["services"] == []
        assert rows[0]["day"] == ""
```

> `CSV_VALID` već postoji u test_importer.py (konstanta na vrhu fajla, header `name,telegram_id,phone,day,start_time,end_time,services` sa `services` kolonom). Proveri i prilagodi očekivanja.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q`
Expected: FAIL — `normalize_employee_rows` ne postoji; postojeći `parse_csv` testovi padaju jer vraća listu za services.

- [ ] **Step 3: Implement generic `parse_csv` + `normalize_employee_rows`**

U `src/services/importer/parse.py`:

```python
from __future__ import annotations

import csv
import json
from io import StringIO
from typing import Any


def parse_csv(content: str) -> list[dict[str, Any]]:
    reader = csv.DictReader(StringIO(content))
    rows = []
    for row in reader:
        cleaned = {k.strip(): v.strip() if v else "" for k, v in row.items() if k is not None}
        rows.append(cleaned)
    return rows


def normalize_employee_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized = []
    for row in rows:
        day_str = (row.get("day") or "").strip()
        services_str = (row.get("services") or "").strip()
        normalized.append(
            {
                "name": (row.get("name") or "").strip(),
                "telegram_id": (row.get("telegram_id") or "").strip() or None,
                "phone": (row.get("phone") or "").strip(),
                "day": int(day_str) if day_str.isdigit() else day_str,
                "start_time": (row.get("start_time") or "").strip(),
                "end_time": (row.get("end_time") or "").strip(),
                "services": [s.strip() for s in services_str.split(",") if s.strip()]
                if services_str
                else [],
            }
        )
    return normalized


def parse_json(content: str) -> list[dict[str, Any]]:
    # ... nepromenjeno (postojeci kod ostaje)
```

U `src/services/importer/__init__.py`, dodati `normalize_employee_rows` u import i `__all__`:

```python
from src.services.importer.parse import normalize_employee_rows, parse_csv, parse_json
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q`
Expected: PASS.

- [ ] **Step 5: Wire into `handle_import_file` (employees grana)**

U `src/handlers/bulk_import/__init__.py`, `handle_import_file` (linije ~122-135). Trenutno:
```python
    try:
        if is_csv:
            rows = parse_csv(content)
        else:
            rows = parse_json(content)
    except ValueError as e:
        ...
    if not rows:
        ...
    valid, errors = await validate_rows(rows, owner_id, sm)
```
Promeniti da za employees (kad `_import_type` nije promotions/services) normalizuje CSV redove pre validate. `parse_json` već vraća šemu zaposlenih — samo CSV grana treba normalize. Dodati import na vrhu fajla:

```python
from src.services.importer import (
    import_rows_async,
    normalize_employee_rows,
    parse_csv,
    parse_json,
    undo_import_async,
    validate_rows,
)
```

I u `handle_import_file` (CSV grana):

```python
    try:
        if is_csv:
            raw = parse_csv(content)
            rows = normalize_employee_rows(raw)
        else:
            rows = parse_json(content)
    except ValueError as e:
        await update.message.reply_text(str(e))
        return
```

> Ova izmena ne menja ponašanje — `normalize_employee_rows` je tačno ono što je stari `parse_csv` radio. Postojeći `test_bulk_import.py` mora i dalje da prolazi.

- [ ] **Step 6: Run tests**

Run: `.venv/bin/pytest tests/unit/test_importer.py tests/unit/test_bulk_import.py -q`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add src/services/importer/parse.py src/services/importer/__init__.py src/handlers/bulk_import/__init__.py tests/unit/test_importer.py
git commit -m "refactor: generic csv parser with employee row normalization"
```

---

### Task 2: ImportLog migracija — kolone za promocije i usluge

**Files:**
- Modify: `src/models/child.py` (ImportLog klasa, linije ~20-38)
- Create: `alembic/versions/<hash>_add_import_log_promo_columns.py`
- Test: `tests/unit/test_alembic.py`
- Modify: `tests/unit/test_alembic.py`

**Interfaces:**
- Produces: `ImportLog.imported_promotions: int` (default 0), `ImportLog.imported_promotion_ids: str` (Text, default ""), `ImportLog.imported_service_ids: str` (Text, default ""). Alembic head postaje nova migracija.

**Background:** `import_logs` tabela već ima `imported_employees`, `imported_schedules`, `imported_services` (int) + `imported_employee_ids`, `imported_schedule_ids` (Text, za undo). Za undo promocija/usluga treba nove kolone. Alembic head je `0d5e4d8a209c`.

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_alembic.py`, dodati test u `TestAlembicMigration` (po uzoru na `test_client_history_has_total_no_shows_column`, linija 201):

```python
    def test_import_logs_has_promotion_columns(self, tmp_db):
        _create_child_tables(tmp_db)
        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "head")

        import sqlite3

        conn = sqlite3.connect(tmp_db)
        cur = conn.execute("PRAGMA table_info(import_logs)")
        cols = {row[1] for row in cur.fetchall()}
        conn.close()

        assert "imported_promotions" in cols, "import_logs should have imported_promotions column"
        assert "imported_promotion_ids" in cols, "import_logs should have imported_promotion_ids"
        assert "imported_service_ids" in cols, "import_logs should have imported_service_ids"
```

> `_create_child_tables` u test_alembic.py trenutno NE kreira `import_logs` tabelu. Moraš je dodati u `_create_child_tables` SQL (inače test ne može da pronađe PRAGMA). Dodati nakon `client_history` CREATE TABLE:

```sql
        CREATE TABLE import_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            owner_id INTEGER NOT NULL REFERENCES owners(id),
            filename VARCHAR(500) NOT NULL DEFAULT '',
            format VARCHAR(10) NOT NULL DEFAULT 'csv',
            mode VARCHAR(20) NOT NULL DEFAULT 'merge',
            strict_mode BOOLEAN NOT NULL DEFAULT 1,
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            total_rows INTEGER NOT NULL DEFAULT 0,
            imported_employees INTEGER NOT NULL DEFAULT 0,
            imported_schedules INTEGER NOT NULL DEFAULT 0,
            imported_services INTEGER NOT NULL DEFAULT 0,
            imported_employee_ids TEXT NOT NULL DEFAULT '',
            imported_schedule_ids TEXT NOT NULL DEFAULT '',
            error_count INTEGER NOT NULL DEFAULT 0,
            errors_json TEXT NOT NULL DEFAULT '',
            reverted_at DATETIME,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
            updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL
        );
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_alembic.py -q -k "import_logs"`
Expected: FAIL — kolone ne postoje.

- [ ] **Step 3: Add columns to model**

U `src/models/child.py`, `ImportLog` klasa, nakon `imported_schedule_ids`:

```python
    imported_promotions: Mapped[int] = mapped_column(Integer, default=0)
    imported_promotion_ids: Mapped[str] = mapped_column(Text, default="")
    imported_service_ids: Mapped[str] = mapped_column(Text, default="")
```

- [ ] **Step 4: Create Alembic migration**

Kreiraj migraciju. Ako je alembic env ispravan, koristi:

```bash
cd /home/dju/ai-workspace/development/moj_bot_sistem
.venv/bin/alembic revision -m "add import log promotion and service columns" --autogenerate
```

Ako autogenerate ne radi (ili daje pogrešan diff), kreiraj fajl ručno po uzoru na `alembic/versions/0d5e4d8a209c_add_total_no_shows_to_client_history.py`:

```python
"""add import log promotion and service columns

Revision ID: <novi_hash>
Revises: 0d5e4d8a209c
Create Date: 2026-08-03

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "<novi_hash>"
down_revision: Union[str, Sequence[str], None] = "0d5e4d8a209c"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("import_logs", sa.Column("imported_promotions", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("import_logs", sa.Column("imported_promotion_ids", sa.Text(), nullable=False, server_default=""))
    op.add_column("import_logs", sa.Column("imported_service_ids", sa.Text(), nullable=False, server_default=""))


def downgrade() -> None:
    op.drop_column("import_logs", "imported_service_ids")
    op.drop_column("import_logs", "imported_promotion_ids")
    op.drop_column("import_logs", "imported_promotions")
```

> Napomena: ovaj sistem koristi i `create_all` u `src/bot/child/startup.py:22` (child_tables = sve tabele bez schema). Za nove tabele to radi; za nove KOLONE na postojećoj tabeli create_all NE doda kolone — zato je Alembic migracija neophodna. Pre testa, potvrdi da model match (nullable=False, server_default) kako bi create_all i migracija bili konzistentni.

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_alembic.py -q`
Expected: PASS (svi alembic testovi).

- [ ] **Step 6: Commit**

```bash
git add src/models/child.py alembic/versions/<novi_fajl>.py tests/unit/test_alembic.py
git commit -m "feat: import log columns for promotions and services"
```

---

### Task 3: Promocije — validator + import executor

**Files:**
- Modify: `src/services/importer/validate.py` (dodati `validate_promotion_rows`)
- Modify: `src/services/importer/execute.py` (dodati `import_promotion_rows`)
- Modify: `src/services/importer/__init__.py` (izvozi)
- Test: `tests/unit/test_importer.py` (nove klase)

**Interfaces:**
- Consumes: `parse_csv` (generički, Task 1); `ImportLog` kolone (Task 2); `Promotion`, `PromotionService`, `Service` modeli.
- Produces:
  - `validate_promotion_rows(rows: list[dict], known_services: list[Service], today: date | None = None) -> tuple[list[dict], list[dict]]`
    — `rows` su generički CSV redovi. Vraća (valid_rows, errors). Validan red ima: `title`, `start_date` (date objekat), `end_date` (date), `discount_type` (normalizovan string `percent|amount|fixed_price`), `discount_value` (float), `services` (list[str]).
  - `import_promotion_rows(session: Session, rows: list[dict], owner_id: int, filename: str = "") -> ImportLog`
    — upisuje `Promotion` + `PromotionService` (po imenu usluge preko `Service`), puni ImportLog kolone (imported_promotions, imported_promotion_ids), `imported_service_ids` prazan.
  - `undo_import_promotions(session: Session, log: ImportLog) -> int` — briše promocije iz `log.imported_promotion_ids` + njihove `PromotionService` redove.

**Background:** Validacija promocija: title ne-prazan; start_date/end_date validan datum (DD.MM.YYYY ili YYYY-MM-DD), start >= danas, start <= end; discount_type srpski/engleski (case-insensitive) → `percent|amount|fixed_price`; discount_value float >= 0 (procenat 0-100); services non-prazna lista; svaka usluga mora postojati u `known_services` (lowercase match) — inače greška koja odbija ceo fajl.

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_importer.py`, dodati:

```python
from datetime import date
from src.services.importer import validate_promotion_rows


def _svc(name):
    s = MagicMock()
    s.name = name
    return s


class TestValidatePromotionRows:
    def test_valid_row(self):
        rows = [
            {
                "title": "Letnja akcija",
                "start_date": "01.08.2026",
                "end_date": "31.08.2026",
                "discount_type": "procenat",
                "discount_value": "10",
                "services": "Šišanje, Farbanje",
            }
        ]
        valid, errors = validate_promotion_rows(rows, [_svc("Šišanje"), _svc("Farbanje")], today=date(2026, 7, 1))
        assert errors == []
        assert len(valid) == 1
        assert valid[0]["discount_type"] == "percent"
        assert valid[0]["discount_value"] == 10.0
        assert valid[0]["start_date"] == date(2026, 8, 1)
        assert valid[0]["services"] == ["Šišanje", "Farbanje"]

    def test_english_discount_type_accepted(self):
        rows = [{
            "title": "A",
            "start_date": "2026-08-01",
            "end_date": "2026-08-31",
            "discount_type": "FIXED_PRICE",
            "discount_value": "12",
            "services": "Šišanje",
        }]
        valid, errors = validate_promotion_rows(rows, [_svc("Šišanje")], today=date(2026, 7, 1))
        assert errors == []
        assert valid[0]["discount_type"] == "fixed_price"

    def test_unknown_service_rejects(self):
        rows = [{
            "title": "A",
            "start_date": "01.08.2026",
            "end_date": "31.08.2026",
            "discount_type": "procenat",
            "discount_value": "10",
            "services": "Nepostojeća",
        }]
        valid, errors = validate_promotion_rows(rows, [_svc("Šišanje")], today=date(2026, 7, 1))
        assert len(errors) == 1
        assert "Nepostojeća" in errors[0]["message"]

    def test_invalid_discount_type(self):
        rows = [{
            "title": "A",
            "start_date": "01.08.2026",
            "end_date": "31.08.2026",
            "discount_type": "besplatno",
            "discount_value": "10",
            "services": "Šišanje",
        }]
        valid, errors = validate_promotion_rows(rows, [_svc("Šišanje")], today=date(2026, 7, 1))
        assert len(errors) == 1

    def test_past_start_date_rejected(self):
        rows = [{
            "title": "A",
            "start_date": "01.01.2020",
            "end_date": "31.01.2020",
            "discount_type": "procenat",
            "discount_value": "10",
            "services": "Šišanje",
        }]
        valid, errors = validate_promotion_rows(rows, [_svc("Šišanje")], today=date(2026, 7, 1))
        assert len(errors) == 1
```

> `MagicMock` je već importovan na vrhu test_importer.py? Proveri — ako ne, dodaj `from unittest.mock import MagicMock`.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q -k "Promotion"`
Expected: FAIL — `validate_promotion_rows` ne postoji.

- [ ] **Step 3: Implement validation helpers**

U `src/services/importer/validate.py`, dodati:

```python
from datetime import date as _date
from datetime import datetime


DISCOUNT_TYPES = {
    "procenat": "percent",
    "iznos": "amount",
    "cena": "fixed_price",
    "percent": "percent",
    "amount": "amount",
    "fixed_price": "fixed_price",
}


def _parse_date_any(val: str) -> _date | None:
    val = (val or "").strip()
    for fmt in ("%d.%m.%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(val, fmt).date()
        except ValueError:
            continue
    return None


def _normalize_discount_type(val: str) -> str | None:
    return DISCOUNT_TYPES.get((val or "").strip().lower())


def validate_promotion_rows(
    rows: list[dict[str, Any]],
    known_services: list[Service],
    today: _date | None = None,
) -> tuple[list[dict[str, Any]], list[ImportError]]:
    today = today or _date.today()
    known_set = {s.name.strip().lower() for s in known_services}
    all_errors: list[ImportError] = []
    valid_rows: list[dict[str, Any]] = []

    for idx, row in enumerate(rows):
        row_num = idx + 1
        errors: list[ImportError] = []

        title = (row.get("title") or "").strip()
        if not title:
            errors.append({"row": row_num, "field": "title", "value": row.get("title", ""),
                           "message": "Naslov je obavezan.", "hint": "Unesi naslov promocije."})

        start = _parse_date_any(row.get("start_date", ""))
        if start is None:
            errors.append({"row": row_num, "field": "start_date", "value": row.get("start_date", ""),
                           "message": "Neispravan datum početka.", "hint": "Format DD.MM.YYYY ili YYYY-MM-DD."})
        elif start < today:
            errors.append({"row": row_num, "field": "start_date", "value": row.get("start_date", ""),
                           "message": "Početak promocije ne može biti u prošlosti."})

        end = _parse_date_any(row.get("end_date", ""))
        if end is None:
            errors.append({"row": row_num, "field": "end_date", "value": row.get("end_date", ""),
                           "message": "Neispravan datum kraja.", "hint": "Format DD.MM.YYYY ili YYYY-MM-DD."})
        elif start is not None and end < start:
            errors.append({"row": row_num, "field": "end_date", "value": row.get("end_date", ""),
                           "message": "Kraj mora biti posle početka.", "hint": f"start={start}, end={end} — zameni vrednosti."})

        d_type = _normalize_discount_type(row.get("discount_type", ""))
        if d_type is None:
            errors.append({"row": row_num, "field": "discount_type", "value": row.get("discount_type", ""),
                           "message": "Nepoznat tip umanjenja.", "hint": "Dozvoljeno: procenat, iznos, cena (ili percent, amount, fixed_price)."})

        try:
            d_value = float((row.get("discount_value") or "").replace(",", "."))
        except ValueError:
            d_value = -1.0
        if d_value < 0 or (d_type == "percent" and d_value > 100):
            errors.append({"row": row_num, "field": "discount_value", "value": row.get("discount_value", ""),
                           "message": "Neispravna vrednost umanjenja.", "hint": "Broj >= 0; za procenat 0-100."})

        services_str = (row.get("services") or "").strip()
        services = [s.strip() for s in services_str.split(",") if s.strip()] if services_str else []
        if not services:
            errors.append({"row": row_num, "field": "services", "value": services_str,
                           "message": "Navedi bar jednu uslugu.", "hint": "Usluge razdvoji zarezom."})
        for s in services:
            if s.lower() not in known_set:
                errors.append({"row": row_num, "field": "services", "value": s,
                               "message": f"Usluga '{s}' ne postoji u ponudi.",
                               "hint": "Proveri ponudu usluga."})

        if errors:
            all_errors.extend(errors)
        else:
            valid_rows.append({
                "title": title,
                "start_date": start,
                "end_date": end,
                "discount_type": d_type,
                "discount_value": round(d_value, 2),
                "services": services,
            })

    return valid_rows, all_errors
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q -k "Promotion"`
Expected: PASS.

- [ ] **Step 5: Write failing test for import executor**

U `tests/unit/test_importer.py`, dodati:

```python
from src.services.importer import import_promotion_rows, undo_import_promotions


class TestImportPromotionRows:
    def test_imports_promotions_and_services(self):
        from src.models.child import Promotion, PromotionService

        owner = MagicMock()
        owner.id = 1
        svc = MagicMock()
        svc.id = 10
        session = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [svc]
        rows = [
            {
                "title": "Letnja",
                "start_date": date(2026, 8, 1),
                "end_date": date(2026, 8, 31),
                "discount_type": "percent",
                "discount_value": 10.0,
                "services": ["Šišanje"],
            }
        ]
        log = import_promotion_rows(session, rows, owner.id, filename="promo.csv")
        added = [a for a in session.add.call_args_list]
        assert any(isinstance(a[0][0], Promotion) for a in added)
        assert any(isinstance(a[0][0], PromotionService) for a in added)
        assert log.imported_promotions == 1

    def test_undo_deletes_promotions(self):
        from src.models.child import Promotion

        log = MagicMock()
        log.imported_promotion_ids = "[7, 8]"
        session = MagicMock()
        n = undo_import_promotions(session, log)
        assert n == 2
        session.delete.assert_awaited() if hasattr(session.delete, "assert_awaited") else None
```

> Import executor je SYNC funkcija koja prima `session: Session` (kao `import_rows` u execute.py). Test koristi MagicMock session; `session.add` bilježi pozive. `svc.name` mora biti setovan na "Šišanje" (MagicMock auto-returns — postavi eksplicitno: `svc.name = "Šišanje"`).

- [ ] **Step 6: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q -k "ImportPromotion"`
Expected: FAIL — `import_promotion_rows` ne postoji.

- [ ] **Step 7: Implement import executor**

U `src/services/importer/execute.py`, dodati:

```python
from src.models.child import Promotion, PromotionService


def import_promotion_rows(
    session: Session,
    rows: list[dict[str, Any]],
    owner_id: int,
    filename: str = "",
) -> ImportLog:
    log = ImportLog(
        owner_id=owner_id,
        filename=filename or f"promotions_import_{len(rows)}_rows",
        format="csv",
        mode="add",
        strict_mode=True,
        status="completed",
    )
    session.add(log)
    session.flush()

    known = {
        s.name.strip().lower(): s
        for s in session.execute(
            select(Service).where(Service.owner_id == owner_id, Service.is_active)
        ).scalars().all()
    }

    promo_ids: list[int] = []
    for row in rows:
        promo = Promotion(
            owner_id=owner_id,
            title=row["title"],
            description="",
            start_date=row["start_date"],
            end_date=row["end_date"],
            discount_type=row["discount_type"],
            discount_value=row["discount_value"],
            is_active=True,
        )
        session.add(promo)
        session.flush()
        promo_ids.append(promo.id)
        for svc_name in row["services"]:
            svc = known.get(svc_name.strip().lower())
            if svc:
                session.add(PromotionService(promotion_id=promo.id, service_id=svc.id))

    log.imported_promotions = len(promo_ids)
    log.imported_promotion_ids = json.dumps(promo_ids)
    log.total_rows = len(rows)
    log.error_count = 0
    log.errors_json = "[]"
    session.flush()

    return log


def undo_import_promotions(session: Session, log: ImportLog) -> int:
    ids = json.loads(log.imported_promotion_ids) if log.imported_promotion_ids else []
    for pid in ids:
        session.execute(PromotionService.__table__.delete().where(PromotionService.promotion_id == pid))
        promo = session.get(Promotion, pid)
        if promo:
            session.delete(promo)
    log.reverted_at = datetime.now(timezone.utc)
    log.status = "rolled_back"
    session.flush()
    return len(ids)
```

> Napomena: `Service` je već importovan u execute.py (linija 17). Dodati `Promotion, PromotionService` u import blok `from src.models.child import (...)`.

U `src/services/importer/__init__.py` dodati u import i `__all__`:
```python
from src.services.importer.execute import (
    export_employees,
    import_promotion_rows,
    import_rows,
    import_rows_async,
    merge_employee_rows,
    undo_import,
    undo_import_async,
    undo_import_promotions,
)
```

- [ ] **Step 8: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q -k "Promotion"`
Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add src/services/importer/validate.py src/services/importer/execute.py src/services/importer/__init__.py tests/unit/test_importer.py
git commit -m "feat: promotion import validation and executor"
```

---

### Task 4: Usluge — validator + import executor

**Files:**
- Modify: `src/services/importer/validate.py` (dodati `validate_service_rows`)
- Modify: `src/services/importer/execute.py` (dodati `import_service_rows`, `undo_import_services`)
- Modify: `src/services/importer/__init__.py` (izvozi)
- Test: `tests/unit/test_importer.py`

**Interfaces:**
- Consumes: `parse_csv` (generički, Task 1); `ImportLog.imported_service_ids` (Task 2); `Service` model.
- Produces:
  - `validate_service_rows(rows: list[dict], existing: list[Service]) -> tuple[list[dict], list[dict]]`
    — validan red: `name` (non-prazan, ne duplikat u fajlu, ne postoji kod vlasnika), `duration_minutes` (int > 0), `price` (float >= 0, zarez decimala prihvaćen).
  - `import_service_rows(session: Session, rows: list[dict], owner_id: int, filename: str = "") -> ImportLog`
    — upisuje `Service` redove, puni `imported_services` (int) i `imported_service_ids`.
  - `undo_import_services(session: Session, log: ImportLog) -> int` — briše usluge iz `imported_service_ids`.

**Background:** Usluge template kolone: `name, duration_minutes, price`. Duplikat u fajlu ili postojeća usluga → greška (odbija ceo fajl).

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_importer.py`:

```python
from src.services.importer import validate_service_rows


class TestValidateServiceRows:
    def test_valid_row(self):
        rows = [{"name": "Farbanje", "duration_minutes": "60", "price": "25,50"}]
        valid, errors = validate_service_rows(rows, [])
        assert errors == []
        assert valid[0]["name"] == "Farbanje"
        assert valid[0]["duration_minutes"] == 60
        assert valid[0]["price"] == 25.5

    def test_missing_name(self):
        rows = [{"name": "", "duration_minutes": "60", "price": "25"}]
        valid, errors = validate_service_rows(rows, [])
        assert len(errors) == 1

    def test_duplicate_in_file(self):
        rows = [
            {"name": "Farbanje", "duration_minutes": "60", "price": "25"},
            {"name": "Farbanje", "duration_minutes": "30", "price": "15"},
        ]
        valid, errors = validate_service_rows(rows, [])
        assert len(errors) == 1

    def test_exists_in_db(self):
        existing = [MagicMock()]
        existing[0].name = "Farbanje"
        rows = [{"name": "farbanje", "duration_minutes": "60", "price": "25"}]
        valid, errors = validate_service_rows(rows, existing)
        assert len(errors) == 1

    def test_invalid_duration(self):
        rows = [{"name": "A", "duration_minutes": "abc", "price": "25"}]
        valid, errors = validate_service_rows(rows, [])
        assert len(errors) == 1

    def test_invalid_price(self):
        rows = [{"name": "A", "duration_minutes": "30", "price": "abc"}]
        valid, errors = validate_service_rows(rows, [])
        assert len(errors) == 1
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q -k "Service"`
Expected: FAIL — `validate_service_rows` ne postoji.

- [ ] **Step 3: Implement validation**

U `src/services/importer/validate.py`:

```python
def validate_service_rows(
    rows: list[dict[str, Any]],
    existing: list[Service],
) -> tuple[list[dict[str, Any]], list[ImportError]]:
    existing_lower = {s.name.strip().lower() for s in existing}
    all_errors: list[ImportError] = []
    valid_rows: list[dict[str, Any]] = []
    seen: set[str] = set()

    for idx, row in enumerate(rows):
        row_num = idx + 1
        errors: list[ImportError] = []

        name = (row.get("name") or "").strip()
        if not name:
            errors.append({"row": row_num, "field": "name", "value": row.get("name", ""),
                           "message": "Naziv je obavezan.", "hint": "Unesi naziv usluge."})
        elif name.lower() in seen:
            errors.append({"row": row_num, "field": "name", "value": name,
                           "message": f"Usluga '{name}' se ponavlja u fajlu."})
        elif name.lower() in existing_lower:
            errors.append({"row": row_num, "field": "name", "value": name,
                           "message": f"Usluga '{name}' vec postoji u ponudi."})

        try:
            dur = int((row.get("duration_minutes") or "").strip())
            if dur <= 0:
                raise ValueError
        except ValueError:
            dur = 0
            errors.append({"row": row_num, "field": "duration_minutes", "value": row.get("duration_minutes", ""),
                           "message": "Trajanje mora biti ceo broj > 0.", "hint": "Primer: 30, 45, 60."})

        try:
            price = float((row.get("price") or "").replace(",", "."))
            if price < 0:
                raise ValueError
        except ValueError:
            price = -1.0
            errors.append({"row": row_num, "field": "price", "value": row.get("price", ""),
                           "message": "Cena mora biti broj >= 0.", "hint": "Primer: 15 ili 15,50."})

        if errors:
            all_errors.extend(errors)
        else:
            seen.add(name.lower())
            valid_rows.append({"name": name, "duration_minutes": dur, "price": round(price, 2)})

    return valid_rows, all_errors
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q -k "Service"`
Expected: PASS.

- [ ] **Step 5: Write failing test for import executor**

U `tests/unit/test_importer.py`:

```python
from src.services.importer import import_service_rows, undo_import_services


class TestImportServiceRows:
    def test_imports_services(self):
        from src.models.child import Service

        session = MagicMock()
        rows = [
            {"name": "Farbanje", "duration_minutes": 60, "price": 25.5},
            {"name": "Pedikir", "duration_minutes": 45, "price": 20.0},
        ]
        log = import_service_rows(session, rows, 1, filename="services.csv")
        added = [a[0][0] for a in session.add.call_args_list]
        services = [a for a in added if isinstance(a, Service)]
        assert len(services) == 2
        assert log.imported_services == 2
        assert json.loads(log.imported_service_ids) == []

    def test_undo_deletes_services(self):
        log = MagicMock()
        log.imported_service_ids = "[10, 11]"
        session = MagicMock()
        n = undo_import_services(session, log)
        assert n == 2
```

> `import json` je već importovan u test fajlu? Proveri — dodaj ako treba.

- [ ] **Step 6: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q -k "ImportService"`
Expected: FAIL.

- [ ] **Step 7: Implement import executor**

U `src/services/importer/execute.py`:

```python
def import_service_rows(
    session: Session,
    rows: list[dict[str, Any]],
    owner_id: int,
    filename: str = "",
) -> ImportLog:
    log = ImportLog(
        owner_id=owner_id,
        filename=filename or f"services_import_{len(rows)}_rows",
        format="csv",
        mode="add",
        strict_mode=True,
        status="completed",
    )
    session.add(log)
    session.flush()

    service_ids: list[int] = []
    for row in rows:
        svc = Service(
            owner_id=owner_id,
            name=row["name"],
            description="",
            duration_minutes=row["duration_minutes"],
            price=row["price"],
            is_active=True,
        )
        session.add(svc)
        session.flush()
        service_ids.append(svc.id)

    log.imported_services = len(service_ids)
    log.imported_service_ids = json.dumps(service_ids)
    log.total_rows = len(rows)
    log.error_count = 0
    log.errors_json = "[]"
    session.flush()

    return log


def undo_import_services(session: Session, log: ImportLog) -> int:
    ids = json.loads(log.imported_service_ids) if log.imported_service_ids else []
    for sid in ids:
        svc = session.get(Service, sid)
        if svc:
            session.delete(svc)
    log.reverted_at = datetime.now(timezone.utc)
    log.status = "rolled_back"
    session.flush()
    return len(ids)
```

> Napomena: `imported_services` (int) već postoji na ImportLog — koristi se i za broj veza employee-service u zaposleni importu. To je OK: semantika je "broj usluga". Za undo usluga koristimo `imported_service_ids` (novo, prazno za zaposleni tok).

U `src/services/importer/__init__.py` dodati `import_service_rows`, `undo_import_services` u import + `__all__`.

- [ ] **Step 8: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q -k "Service"`
Expected: PASS.

- [ ] **Step 9: Run full importer tests (no regressions)**

Run: `.venv/bin/pytest tests/unit/test_importer.py tests/unit/test_bulk_import.py -q`
Expected: PASS.

- [ ] **Step 10: Commit**

```bash
git add src/services/importer/validate.py src/services/importer/execute.py src/services/importer/__init__.py tests/unit/test_importer.py
git commit -m "feat: service import validation and executor"
```

---

### Task 5: Template-i i export za promocije i usluge

**Files:**
- Modify: `src/handlers/bulk_import/templates.py` (dodati template buildere)
- Modify: `src/handlers/bulk_import/__init__.py` (`cmd_template_csv`, `cmd_export`)
- Modify: `src/services/importer/execute.py` (dodati `export_promotions`, `export_services`)
- Modify: `src/services/importer/__init__.py` (izvozi)
- Test: `tests/unit/test_importer.py` (TestExport klasa), `tests/unit/test_bulk_import.py`

**Interfaces:**
- Consumes: `Promotion`, `PromotionService`, `Service` modeli.
- Produces:
  - `build_promotion_template_csv() -> str` — CSV string sa header-om `title,start_date,end_date,discount_type,discount_value,services` + PRIMER red.
  - `build_service_template_csv() -> str` — CSV string sa header-om `name,duration_minutes,price` + PRIMER red.
  - `export_promotions(session: Session, owner_id: int) -> str` — CSV string sa aktivnim promocijama vlasnika (isti format kao template).
  - `export_services(session: Session, owner_id: int) -> str` — CSV string sa uslugama vlasnika.
  - `DISCOUNT_TYPE_TO_SR` mapping (za export: `percent`→`procenat`).

**Background:** Template CSV sadrži PRVI red kao primer (korisnička odluka). Export koristi isti format da zaokruži ciklus.

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_importer.py`, proširiti `TestExport` (postojeći, linija 414) ili dodati nove:

```python
from src.services.importer import export_promotions, export_services


class TestExportPromotions:
    def test_export_promotions_csv(self):
        promo = MagicMock()
        promo.title = "Letnja"
        promo.start_date = date(2026, 8, 1)
        promo.end_date = date(2026, 8, 31)
        promo.discount_type = "percent"
        promo.discount_value = 10.0
        session = MagicMock()

        def fake_execute(q):
            if "PromotionService" in str(q):
                r = MagicMock()
                r.all.return_value = [("Letnja", "Šišanje")]
                return r
            r = MagicMock()
            r.scalars.return_value.all.return_value = [promo]
            return r

        session.execute.side_effect = fake_execute
        out = export_promotions(session, 1)
        assert "Letnja" in out
        assert "procenat" in out
        assert "Šišanje" in out


class TestExportServices:
    def test_export_services_csv(self):
        svc = MagicMock()
        svc.name = "Farbanje"
        svc.duration_minutes = 60
        svc.price = 25.5
        session = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [svc]
        out = export_services(session, 1)
        assert "Farbanje" in out
        assert "60" in out
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q -k "Export"`
Expected: FAIL — `export_promotions`/`export_services` ne postoje.

- [ ] **Step 3: Implement export functions**

U `src/services/importer/execute.py`:

```python
DISCOUNT_TYPE_TO_SR = {
    "percent": "procenat",
    "amount": "iznos",
    "fixed_price": "cena",
}


def export_promotions(session: Session, owner_id: int) -> str:
    promos = (
        session.execute(select(Promotion).where(Promotion.owner_id == owner_id))
        .scalars()
        .all()
    )
    if not promos:
        return ""
    promo_ids = [p.id for p in promos]
    svc_rows = (
        session.execute(
            select(PromotionService.promotion_id, Service.name)
            .join(Service, PromotionService.service_id == Service.id)
            .where(PromotionService.promotion_id.in_(promo_ids))
        )
        .all()
    )
    svc_by_promo: dict[int, list[str]] = {}
    for pid, sname in svc_rows:
        svc_by_promo.setdefault(pid, []).append(sname)

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["title", "start_date", "end_date", "discount_type", "discount_value", "services"])
    for p in promos:
        writer.writerow([
            p.title,
            p.start_date.strftime("%d.%m.%Y"),
            p.end_date.strftime("%d.%m.%Y"),
            DISCOUNT_TYPE_TO_SR.get(p.discount_type, p.discount_type),
            str(p.discount_value),
            ",".join(svc_by_promo.get(p.id, [])),
        ])
    return output.getvalue()


def export_services(session: Session, owner_id: int) -> str:
    svcs = (
        session.execute(select(Service).where(Service.owner_id == owner_id, Service.is_active))
        .scalars()
        .all()
    )
    if not svcs:
        return ""
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["name", "duration_minutes", "price"])
    for s in svcs:
        writer.writerow([s.name, s.duration_minutes, str(s.price)])
    return output.getvalue()
```

U `src/services/importer/__init__.py` dodati `export_promotions`, `export_services` u import + `__all__`.

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_importer.py -q -k "Export"`
Expected: PASS.

- [ ] **Step 5: Write failing test for template builders**

U `tests/unit/test_bulk_import.py`, dodati (ili u novi fajl `tests/unit/test_import_templates.py`):

```python
from src.handlers.bulk_import.templates import build_promotion_template_csv, build_service_template_csv


def test_promotion_template_has_header_and_example():
    out = build_promotion_template_csv()
    assert "title,start_date,end_date,discount_type,discount_value,services" in out
    assert "PRIMER" in out


def test_service_template_has_header_and_example():
    out = build_service_template_csv()
    assert "name,duration_minutes,price" in out
    assert "PRIMER" in out
```

- [ ] **Step 6: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_bulk_import.py -q -k "template"`
Expected: FAIL — builderi ne postoje.

- [ ] **Step 7: Implement template builders**

U `src/handlers/bulk_import/templates.py`:

```python
def build_promotion_template_csv() -> str:
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["title", "start_date", "end_date", "discount_type", "discount_value", "services"])
    writer.writerow(["PRIMER Letnja akcija", "01.08.2026", "31.08.2026", "procenat", "10", "Šišanje,Farbanje"])
    return output.getvalue()


def build_service_template_csv() -> str:
    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(["name", "duration_minutes", "price"])
    writer.writerow(["PRIMER Šišanje", "30", "15"])
    return output.getvalue()
```

> `StringIO` i `csv` već su importovani na vrhu templates.py.

- [ ] **Step 8: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_bulk_import.py -q -k "template"`
Expected: PASS.

- [ ] **Step 9: Wire into `cmd_template_csv`**

U `src/handlers/bulk_import/__init__.py`, `cmd_template_csv` (linija 172) — treba da koristi `_import_type`. Trenutno samo zove `_send_template_csv`. Promeniti da posle `/import` menija vlasnik dobija ispravan template. Konkretno, `_send_template_csv(message, context)` treba grananje:

U `templates.py`, izmeniti `_send_template_csv` da prima `import_type`:

```python
async def _send_template_csv(message, context, import_type: str = "employees") -> None:
    if import_type == "promotions":
        content = build_promotion_template_csv()
        fname = "template_promotions.csv"
        caption = "Popunite ovaj template i posaljite nazad. PRVI red je primer — zameni ga svojim podacima."
    elif import_type == "services":
        content = build_service_template_csv()
        fname = "template_services.csv"
        caption = "Popunite ovaj template i posaljite nazad. PRVI red je primer — zameni ga svojim podacima."
    else:
        content = io.StringIO()
        writer = csv.writer(content)
        writer.writerow(["name", "telegram_id", "phone", "day", "start_time", "end_time", "services"])
        writer.writerow(["Marko", "", "", "0", "09:00", "17:00", "sisanje"])
        writer.writerow(["Marko", "", "", "1", "09:00", "17:00", "sisanje,farbanje"])
        writer.writerow(["Jelena", "123456789", "", "2", "10:00", "18:00", "sisanje"])
        content = content.getvalue()
        fname = "template_import.csv"
        caption = "Popunite ovaj template i posaljite nazad."
    await message.reply_document(
        document=io.BytesIO(content.encode("utf-8")),
        filename=fname,
        caption=caption,
    )
```

I u `cmd_template_csv`, pročitati `_import_type` iz user_data:

```python
async def cmd_template_csv(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return
    import_type = context.user_data.get("_import_type", "employees")
    await _send_template_csv(update.message, context, import_type=import_type)
```

> `cmd_template_csv` se poziva i direktno kao komanda `/template_csv` (default employees) — to ostaje.

- [ ] **Step 10: Wire into `cmd_export`**

U `src/handlers/bulk_import/__init__.py`, `cmd_export` — proširiti da podrži tip. Trenutno `fmt = "csv"` iz argumenata. Promeniti da prvi argument može biti i tip:

```python
async def cmd_export(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return

    fmt = "csv"
    etype = "employees"
    if context.args:
        if context.args[0].lower() in ("json", "csv"):
            fmt = context.args[0].lower()
        else:
            etype = context.args[0].lower()
        if len(context.args) > 1 and context.args[1].lower() in ("json", "csv"):
            fmt = context.args[1].lower()

    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greska: vlasnik nije pronadjen.")
        return

    if etype == "promotions":
        async with sm() as session:
            content = export_promotions(session, owner_id)
        if not content:
            await update.message.reply_text("Nema promocija za export.")
            return
        await update.message.reply_document(
            document=io.BytesIO(content.encode("utf-8")),
            filename="export_promotions.csv",
            caption="Eksportovanih promocija",
        )
        return

    if etype == "services":
        async with sm() as session:
            content = export_services(session, owner_id)
        if not content:
            await update.message.reply_text("Nema usluga za export.")
            return
        await update.message.reply_document(
            document=io.BytesIO(content.encode("utf-8")),
            filename="export_services.csv",
            caption="Eksportovanih usluga",
        )
        return

    # ... postojeci employees tok (nepromenjen) ...
```

> Dodati `export_promotions`, `export_services` u import na vrhu `__init__.py` (`from src.services.importer import ...`).

- [ ] **Step 11: Run tests**

Run: `.venv/bin/pytest tests/unit/test_importer.py tests/unit/test_bulk_import.py -q`
Expected: PASS.

- [ ] **Step 12: Commit**

```bash
git add src/handlers/bulk_import/templates.py src/handlers/bulk_import/__init__.py src/services/importer/execute.py src/services/importer/__init__.py tests/unit/test_importer.py tests/unit/test_bulk_import.py
git commit -m "feat: promotion and service templates and export"
```

---

### Task 6: `/import` meni sa tipovima + `_import_type` setovanje

**Files:**
- Modify: `src/handlers/bulk_import/__init__.py` (`cmd_import`, `handle_import_callback`, handler registracije)
- Test: `tests/unit/test_bulk_import.py`

**Interfaces:**
- Consumes: `_send_template_csv(message, context, import_type)` (Task 5).
- Produces: `/import` meni sa 3 tipa dugmadi; callback `import_type_employees`|`import_type_promotions`|`import_type_services` postavlja `context.user_data["_import_type"]` i šalje template.

**Background:** `_import_type` se trenutno nigde ne setuje (otkriveno). `/import` meni dobija dugmad tipova. `_dispatch_document` u main.py već čita `_import_type`.

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_bulk_import.py`, dodati (nađi postojeći test za `cmd_import` i dodaj):

```python
async def test_cmd_import_shows_type_buttons(mock_update_msg, mock_context):
    from src.handlers.bulk_import import cmd_import

    await cmd_import(mock_update_msg, mock_context)
    args, kwargs = mock_update_msg.message.reply_text.call_args
    kb = kwargs["reply_markup"]
    flat = [b for row in kb.inline_keyboard for b in row]
    cbs = [b.callback_data for b in flat]
    assert "import_type_employees" in cbs
    assert "import_type_promotions" in cbs
    assert "import_type_services" in cbs


async def test_import_type_callback_sets_type_and_sends_template(mock_update_cb, mock_context):
    from src.handlers.bulk_import import handle_import_callback
    from src.handlers.bulk_import.templates import _send_template_csv

    mock_update_cb.callback_query.data = "import_type_promotions"
    with patch("src.handlers.bulk_import._send_template_csv", new=AsyncMock()) as mock_send:
        await handle_import_callback(mock_update_cb, mock_context)
    assert mock_context.user_data["_import_type"] == "promotions"
    mock_send.assert_awaited_once()
```

> Pogledaj postojeće fixture u test_bulk_import.py (mock_update_msg, mock_update_cb, mock_context, mock_load, mock_cfg) i uskladi.

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_bulk_import.py -q -k "import_type"`
Expected: FAIL — dugmad ne postoje, callback ne postavlja tip.

- [ ] **Step 3: Implement meni + callback**

U `src/handlers/bulk_import/__init__.py`, `cmd_import`:

```python
async def cmd_import(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return

    keyboard = [
        [InlineKeyboardButton("👥 Zaposleni i raspored", callback_data="import_type_employees")],
        [InlineKeyboardButton("🎯 Promocije", callback_data="import_type_promotions")],
        [InlineKeyboardButton("💼 Usluge", callback_data="import_type_services")],
        [InlineKeyboardButton("📖 Uputstvo", callback_data="import_help")],
    ]
    await update.message.reply_text(
        "📥 Import podataka\n\n"
        "Izaberi sta zelis da uvezes. Dobicis template koji popunis i posaljes nazad.",
        reply_markup=InlineKeyboardMarkup(keyboard),
    )
```

U `handle_import_callback`, na vrhu (posle `await query.answer()`):

```python
    if query.data.startswith("import_type_"):
        etype = query.data[len("import_type_"):]
        context.user_data["_import_type"] = etype
        await _send_template_csv(query.message, context, import_type=etype)
        return
```

> `_send_template_csv` je importovan u `__init__.py` sa `from src.handlers.bulk_import.templates import _send_template_csv, _send_template_json` (linija 14). Sada prima `import_type` arg (Task 5).

- [ ] **Step 4: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_bulk_import.py -q -k "import_type"`
Expected: PASS.

- [ ] **Step 5: Run full bulk_import tests**

Run: `.venv/bin/pytest tests/unit/test_bulk_import.py -q`
Expected: PASS (svi postojeći + novi).

- [ ] **Step 6: Commit**

```bash
git add src/handlers/bulk_import/__init__.py tests/unit/test_bulk_import.py
git commit -m "feat: import menu with entity type selection"
```

---

### Task 7: `handle_import_file` grananje po tipu + potvrda za promocije/usluge

**Files:**
- Modify: `src/handlers/bulk_import/__init__.py` (`handle_import_file`, `handle_import_callback`)
- Modify: `src/handlers/bulk_import/core.py` (`_do_import` generalizacija)
- Modify: `src/bot/child/main.py` (`_dispatch_document` grane)
- Test: `tests/unit/test_bulk_import.py`, `tests/unit/test_main.py` (ako postoji za dispatch)

**Interfaces:**
- Consumes: `validate_promotion_rows`, `import_promotion_rows`, `undo_import_promotions`, `validate_service_rows`, `import_service_rows`, `undo_import_services` (Tasks 3-4); `_import_type` (Task 6).
- Produces: `handle_import_file` podržava sva 3 tipa; potvrda prikazuje sažetak po tipu; `_do_import` upisuje po tipu.

**Background:** Trenutni `handle_import_file` (82-170) je fiksiran za zaposlene: parse → validate_rows → sažetak (emp_names/total_days/total_svc) → keyboard (merge/replace/lenient/cancel). Za promocije/usluge: validate_promotion_rows/validate_service_rows → sažetak (broj) → keyboard (samo Dodaj/Otkazi). `_do_import` (core.py) mora da grana po tipu.

- [ ] **Step 1: Write the failing test**

U `tests/unit/test_bulk_import.py`, dodati:

```python
async def test_handle_import_file_promotions_validates_and_confirms(mock_update_msg, mock_context, mock_cfg):
    from src.handlers.bulk_import import handle_import_file

    mock_update_msg.message.document = MagicMock()
    mock_update_msg.message.document.file_name = "promo.csv"
    doc = mock_update_msg.message.document
    file = AsyncMock()
    file.download_as_bytearray = AsyncMock(
        return_value=b"title,start_date,end_date,discount_type,discount_value,services\nLetnja,01.08.2026,31.08.2026,procenat,10,Šišanje"
    )
    doc.get_file = AsyncMock(return_value=file)

    mock_context.user_data["_import_type"] = "promotions"
    mock_cfg.bot.owner_id = 8855637769

    session = AsyncMock()
    session.__aenter__.return_value = session
    svc = MagicMock()
    svc.name = "Šišanje"
    result = MagicMock()
    result.scalars.return_value.all.return_value = [svc]
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)
    mock_context.bot_data["_sessionmaker"] = sm

    with patch("src.handlers.bulk_import._get_owner_id", return_value=8855637769):
        await handle_import_file(mock_update_msg, mock_context)

    args = mock_update_msg.message.reply_text.call_args[0][0]
    assert "Promocija" in args
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_bulk_import.py -q -k "promotions"
Expected: FAIL — handle_import_file ne grana za promotions.

- [ ] **Step 3: Generalize `_do_import` in core.py**

U `src/handlers/bulk_import/core.py`, `_do_import` — dodati grananje po tipu. Trenutno:

```python
async def _do_import(query, context, mode: str, strict: bool) -> None:
    sm = ...
    data = context.user_data.get("import_data")
    ...
    rows = data["rows"]
    owner_id = data["owner_id"]
    filename = data["filename"]
    from src.handlers.bulk_import import import_rows_async
    log = await import_rows_async(rows, owner_id, sm, mode=mode, strict=strict, filename=filename)
    ...
    msg = f"Zaposlenih dodato: {log.imported_employees}\n..."
```

Promeniti da grana po `context.user_data.get("_import_type", "employees")`:

```python
async def _do_import(query, context, mode: str, strict: bool) -> None:
    sm = context.bot_data.get("_sessionmaker")
    if not sm:
        await query.edit_message_text("Greska: baza nije dostupna.")
        return

    data = context.user_data.get("import_data")
    if not data:
        await query.edit_message_text("Nema podataka za import.")
        return

    rows = data["rows"]
    owner_id = data["owner_id"]
    filename = data["filename"]
    etype = context.user_data.get("_import_type", "employees")

    if etype == "promotions":
        from src.services.importer import import_promotion_rows

        async with sm() as session:
            session.add
            log = import_promotion_rows(session, rows, owner_id, filename=filename)
            await session.commit()
        msg = f"Promocija dodato: {log.imported_promotions}"
        await query.edit_message_text(msg)
        context.user_data.pop("import_data", None)
        return

    if etype == "services":
        from src.services.importer import import_service_rows

        async with sm() as session:
            log = import_service_rows(session, rows, owner_id, filename=filename)
            await session.commit()
        msg = f"Usluga dodato: {log.imported_services}"
        await query.edit_message_text(msg)
        context.user_data.pop("import_data", None)
        return

    from src.handlers.bulk_import import import_rows_async
    log = await import_rows_async(rows, owner_id, sm, mode=mode, strict=strict, filename=filename)
    # ... postojeci zaposleni tok (nepromenjen) ...
```

> Napomena: `import_promotion_rows`/`import_service_rows` su SYNC (session: Session). Ovde otvaramo `async with sm() as session:` (AsyncSession) i pozivamo sync funkciju na AsyncSession — to radi za SQLAlchemy async session? NAPOMENA: AsyncSession ne podržava sync `session.execute` na isti način. Postojeći `import_rows_async` postoji jer async. Da bi ispravno radio sa AsyncSession, dodati async wrap funkcije:

U `src/services/importer/execute.py` dodati:

```python
async def import_promotion_rows_async(rows, owner_id, sm, filename=""):
    async with sm() as session:
        from sqlalchemy.ext.asyncio import AsyncSession
        log = import_promotion_rows(session, rows, owner_id, filename=filename)
        await session.commit()
        return log


async def import_service_rows_async(rows, owner_id, sm, filename=""):
    async with sm() as session:
        log = import_service_rows(session, rows, owner_id, filename=filename)
        await session.commit()
        return log
```

> Ovo je analog `import_rows_async` u execute.py (linija 292) koja postoji da async session radi. Test u Task 3 testira SYNC `import_promotion_rows` sa MagicMock session — ostaje validan. `_do_import` koristi async wrap. `session.add` je sync poziv na AsyncSession — SQLAlchemy 2 AsyncSession ima sync `add`, ali flush/execute su async. Proveri `import_rows_async` u execute.py:292 za tačan pattern i prati ga.

U `src/services/importer/__init__.py` izvesti `import_promotion_rows_async`, `import_service_rows_async`.

- [ ] **Step 4: Generalize `handle_import_file`**

U `src/handlers/bulk_import/__init__.py`, `handle_import_file`. Posle `rows` parsiranja i pre `validate_rows`, dodati grananje po `_import_type`:

```python
    etype = context.user_data.get("_import_type", "employees")

    if etype == "promotions":
        from src.services.importer import validate_promotion_rows

        async with sm() as session:
            known = (
                await session.execute(
                    select(Service).where(Service.owner_id == owner_id, Service.is_active)
                )
            ).scalars().all()
        valid, errors = validate_promotion_rows(rows, known)
        if errors:
            await update.message.reply_text(
                f"Pronadjeno {len(errors)} greske/a.\n\n{_format_errors(errors)}\n\nPopravi greske i posalji fajl ponovo."
            )
            return
        context.user_data["import_data"] = {
            "rows": valid,
            "owner_id": owner_id,
            "filename": file_name,
            "format": "csv" if is_csv else "json",
        }
        keyboard = [
            [InlineKeyboardButton("Dodaj", callback_data="import_confirm")],
            [InlineKeyboardButton("Otkazi", callback_data="import_cancel")],
        ]
        await update.message.reply_text(
            f"Validacija prosla!\n\nPromocija: {len(valid)}\n\nDodaj promocije?",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return

    if etype == "services":
        from src.services.importer import validate_service_rows

        async with sm() as session:
            existing = (
                await session.execute(
                    select(Service).where(Service.owner_id == owner_id, Service.is_active)
                )
            ).scalars().all()
        valid, errors = validate_service_rows(rows, existing)
        if errors:
            await update.message.reply_text(
                f"Pronadjeno {len(errors)} greske/a.\n\n{_format_errors(errors)}\n\nPopravi greske i posalji fajl ponovo."
            )
            return
        context.user_data["import_data"] = {
            "rows": valid,
            "owner_id": owner_id,
            "filename": file_name,
            "format": "csv" if is_csv else "json",
        }
        keyboard = [
            [InlineKeyboardButton("Dodaj", callback_data="import_confirm")],
            [InlineKeyboardButton("Otkazi", callback_data="import_cancel")],
        ]
        await update.message.reply_text(
            f"Validacija prosla!\n\nUsluga: {len(valid)}\n\nDodaj usluge?",
            reply_markup=InlineKeyboardMarkup(keyboard),
        )
        return

    # ... postojeci employees tok (nepromenjen) ...
```

> `_import_type` je postavljen u Task 6 pre slanja template-a, i ostaje u user_data dok vlasnik šalje fajl. `_dispatch_document` (main.py:92-100) već čita `_import_type` i zove `handle_import_file` za sve osim "appointments" — to ostaje ispravno.

- [ ] **Step 5: Wire `_dispatch_document` in main.py**

U `src/bot/child/main.py`, `_dispatch_document` — trenutno:
```python
async def _dispatch_document(update, context):
    from src.handlers.bulk_import import handle_import_file
    from src.handlers.import_appointments import handle_import_appointment_file
    import_mode = context.user_data.get("_import_type", "employees")
    if import_mode == "appointments":
        await handle_import_appointment_file(update, context)
    else:
        await handle_import_file(update, context)
```
To već radi — `else` grana pokriva employees, promotions, services (sve zove `handle_import_file`, koje interno grana). NEMA izmena potrebnih. Ali dodati test da je dispatch ispravan ako postoji test fajl za main.

- [ ] **Step 6: Wire undo for promotions/services**

`src/services/importer/execute.py` — `undo_import` (linija 188) je fiksiran za zaposlene. Promeniti da grana po tome koje ID kolone su popunjene:

```python
def undo_import(session: Session, log: ImportLog) -> int:
    if log.reverted_at is not None:
        return 0

    if log.imported_promotion_ids:
        return undo_import_promotions(session, log)

    if log.imported_service_ids:
        return undo_import_services(session, log)

    emp_ids = json.loads(log.imported_employee_ids) if log.imported_employee_ids else []
    # ... postojeci zaposleni tok (nepromenjen) ...
```

> `undo_import_promotions`/`undo_import_services` su definisane u Task 3/4. `undo_import_async` (linija 306) već poziva `undo_import` — ne menja se. Tako `/ponisti_import <id>` radi za sva tri tipa.

Dodati test u `tests/unit/test_importer.py`:

```python
class TestUndoImportBranching:
    def test_undo_routes_to_promotions(self):
        from src.services.importer.execute import undo_import
        from src.services.importer import undo_import_promotions

        log = MagicMock()
        log.reverted_at = None
        log.imported_promotion_ids = "[7]"
        log.imported_service_ids = ""
        log.imported_employee_ids = ""
        session = MagicMock()
        with patch("src.services.importer.execute.undo_import_promotions", return_value=1) as m:
            n = undo_import(session, log)
        assert n == 1
        m.assert_called_once_with(session, log)

    def test_undo_routes_to_services(self):
        from src.services.importer.execute import undo_import

        log = MagicMock()
        log.reverted_at = None
        log.imported_promotion_ids = ""
        log.imported_service_ids = "[10]"
        log.imported_employee_ids = ""
        session = MagicMock()
        with patch("src.services.importer.execute.undo_import_services", return_value=1) as m:
            n = undo_import(session, log)
        assert n == 1
        m.assert_called_once_with(session, log)
```

> `patch` je već importovan na vrhu test_importer.py? Proveri — dodaj `from unittest.mock import patch` ako treba.

- [ ] **Step 7: Run tests**

Run: `.venv/bin/pytest tests/unit/test_bulk_import.py tests/unit/test_importer.py -q`
Expected: PASS.

- [ ] **Step 8: Run full suite**

Run: `.venv/bin/pytest tests/unit -q`
Expected: PASS, no regressions.

- [ ] **Step 9: Commit**

```bash
git add src/handlers/bulk_import/__init__.py src/handlers/bulk_import/core.py src/services/importer/execute.py src/services/importer/__init__.py tests/unit/test_bulk_import.py tests/unit/test_importer.py
git commit -m "feat: per-type import validation, confirmation and undo"
```

---

### Task 8: `/obrisi_promociju` komanda

**Files:**
- Modify: `src/handlers/promotion.py` (dodati `cmd_remove_promotion`, `remove_promotion_handler`)
- Modify: `src/bot/child/main.py` (registracija)
- Test: `tests/unit/test_promotion.py`

**Interfaces:**
- Consumes: `Promotion`, `PromotionService` modeli; `_get_owner_db_id` pattern (kao u schedule_override.py).
- Produces: `cmd_remove_promotion(update, context)` — `/obrisi_promociju` komanda. Bez argumenta → lista promocija sa ID-evima; sa ID → brisanje + kaskada `PromotionService`.

**Background:** Ne postoji komanda za brisanje promocije (otkriveno pri istraživanju). `PromotionService` redovi se brišu zajedno sa promocijom (radi ručno — relationship nema cascade delete; proveriti model).

- [ ] **Step 1: Check cascade behavior**

U `src/models/child.py`, `Promotion` relationship za `services` — trenutno:
```python
    services = relationship("Service", secondary="promotion_services", back_populates="promotions")
```
Ovo NEMA cascade. Brišanje `Promotion` objekta neće obrisati `promotion_services` redove automatski (secondary relationship — SQLAlchemy briše secondary redove pri delete ORM objekta? Za secondary, SQLAlchemy automatski briše asocijativne redove pri delete parent). Proveri — ako ne briše, dodaj eksplicitno brisanje. U svakom slučaju, `cmd_remove_promotion` će eksplicitno obrisati `PromotionService` redove gde `promotion_id == id`, pa `Promotion` red. To je sigurno.

- [ ] **Step 2: Write the failing test**

U `tests/unit/test_promotion.py`, dodati (prati postojeći fixture pattern):

```python
from src.handlers.promotion import cmd_remove_promotion


async def test_remove_promotion_without_id_lists_promotions(mock_update, mock_context, mock_cfg):
    promo = MagicMock()
    promo.id = 1
    promo.title = "Letnja"
    session = AsyncMock()
    session.__aenter__.return_value = session
    result = MagicMock()
    result.scalars.return_value.all.return_value = [promo]
    session.execute = AsyncMock(return_value=result)
    sm = MagicMock(return_value=session)
    mock_context.bot_data["_sessionmaker"] = sm
    mock_context.args = []
    mock_update.message.reply_text = AsyncMock()
    with patch("src.handlers.promotion._get_owner_db_id", return_value=1):
        await cmd_remove_promotion(mock_update, mock_context)
    text = mock_update.message.reply_text.call_args[0][0]
    assert "Letnja" in text
```

- [ ] **Step 3: Run test to verify it fails**

Run: `.venv/bin/pytest tests/unit/test_promotion.py -q -k "remove_promotion"`
Expected: FAIL — `cmd_remove_promotion` ne postoji.

- [ ] **Step 4: Implement**

U `src/handlers/promotion.py`:

```python
async def _get_owner_db_id(sm, owner_tg_id: int) -> int | None:
    async with sm() as session:
        result = await session.execute(select(Owner).where(Owner.telegram_id == owner_tg_id))
        owner = result.scalar_one_or_none()
        return owner.id if owner else None


async def cmd_remove_promotion(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    if not user or user.id != _get_owner_id(context):
        await update.message.reply_text("Samo vlasnik moze da koristi ovu komandu.")
        return

    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        await update.message.reply_text("Greska: baza nije dostupna.")
        return

    owner_id = await _get_owner_db_id(sm, _get_owner_id(context))
    if not owner_id:
        await update.message.reply_text("Greska: vlasnik nije pronadjen.")
        return

    if not context.args:
        async with sm() as session:
            result = await session.execute(
                select(Promotion).where(Promotion.owner_id == owner_id).order_by(Promotion.start_date)
            )
            promos = result.scalars().all()
        if not promos:
            await update.message.reply_text("Nema promocija.")
            return
        lines = ["Promocije:", ""]
        for p in promos:
            lines.append(
                f"#{p.id} — {p.title}\n"
                f"   {p.start_date.strftime('%d.%m.%Y')} — {p.end_date.strftime('%d.%m.%Y')}\n"
                f"   /obrisi_promociju {p.id}"
            )
        await update.message.reply_text("\n".join(lines))
        return

    try:
        promo_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("ID mora biti broj.")
        return

    async with sm() as session:
        result = await session.execute(
            select(Promotion).where(Promotion.id == promo_id, Promotion.owner_id == owner_id)
        )
        promo = result.scalar_one_or_none()
        if not promo:
            await update.message.reply_text(f"Promocija #{promo_id} nije pronadjena.")
            return
        await session.execute(
            PromotionService.__table__.delete().where(PromotionService.promotion_id == promo.id)
        )
        await session.delete(promo)
        await session.commit()

    await update.message.reply_text(f"Promocija #{promo_id} obrisana.")
```

> `PromotionService` i `select`, `Owner`, `async_sessionmaker`, `AsyncSession` — proveri da su importovani na vrhu promotion.py (select je, Owner je; dodati PromotionService ako nije). `_get_owner_db_id` — proveri da li već postoji u promotion.py (ne postoji; schedule_override.py ga ima). Dodati ako nedostaje.

U `src/bot/child/main.py`, import i registracija:

```python
from src.handlers.promotion import (
    cmd_remove_promotion,
    promotion_callback_handler,
    promotion_handler,
    remove_promotion_handler,
)
...
    app.add_handler(remove_promotion_handler)
```

U `src/handlers/promotion.py`, na dnu:

```python
remove_promotion_handler = CommandHandler("obrisi_promociju", cmd_remove_promotion)
```

- [ ] **Step 5: Run test to verify it passes**

Run: `.venv/bin/pytest tests/unit/test_promotion.py -q -k "remove_promotion"`
Expected: PASS.

- [ ] **Step 6: Run full promotion tests + main import check**

Run: `.venv/bin/pytest tests/unit/test_promotion.py -q` i `.venv/bin/python -c "import src.bot.child.main"`
Expected: PASS; import bez grešaka.

- [ ] **Step 7: Commit**

```bash
git add src/handlers/promotion.py src/bot/child/main.py tests/unit/test_promotion.py
git commit -m "feat: delete promotion command"
```

---

### Task 9: Verifikacija + restart

**Files:**
- nema izmena koda

**Interfaces:**
- Consumes: Task 1-8.

- [ ] **Step 1: Run full test suite**

Run: `.venv/bin/pytest tests/unit -q`
Expected: svi prolaze (prethodno 1325 passed, 6 skipped + novi).

- [ ] **Step 2: Run lint**

Run: `.venv/bin/ruff check src tests`
Expected: No errors.

- [ ] **Step 3: Restart child bota**

Po `setsid` + `disown` pattern; env iz `/tmp/opencode/keys.json`; log `/tmp/child_frizer.log`. Potvrdi „Application started", 0 grešaka. Proveri da su nove kolone `imported_promotions`/`imported_promotion_ids`/`imported_service_ids` u `import_logs` tabeli (psql `\d frizer_e276ed25.import_logs` ili PRAGMA).

- [ ] **Step 4: Verify live (korisnik)**

1. `/import` → meni sa 3 tipa → „🎯 Promocije" → dobije template CSV → popuni → pošalje → sažetak → „Dodaj".
2. `/import` → „💼 Usluge" → template → popuni → pošalje → sažetak → „Dodaj".
3. `/export promocije` i `/export usluge` → dobije CSV.
4. `/obrisi_promociju` → lista → obriši.
5. Postojeći `/import` (zaposleni) i dalje radi.

- [ ] **Step 5: Commit (ako ima nekomitovanih promena)**

```bash
git status
git log --oneline -12
```

Očekivano: 9 taskova komitovana, stablo čisto.

---

## Self-Review

- **Spec coverage:** generički parser (spec 1b) = Task 1. ImportLog migracija (spec §6) = Task 2. Promocije validator+import (spec §2,§4) = Task 3. Usluge validator+import (spec §3,§4) = Task 4. Template+export (spec §2,§3,§5) = Task 5. Meni+_import_type (spec §1) = Task 6. Dispatch+potvrda (spec §1,§4) = Task 7. /obrisi_promociju (spec §5b) = Task 8. Verifikacija = Task 9. ✓
- **Placeholder scan:** nema TBD/TODO; svi kod blokovi kompletni. Task 7 `_do_import` sadrži napomenu o AsyncSession sync/async — implementer mora proveriti `import_rows_async` pattern; ključni kod je dat (async wrap).
- **Type consistency:** `validate_promotion_rows(rows, known, today)` i `import_promotion_rows(session, rows, owner_id, filename)` — konzistentno kroz Task 3/7. `_send_template_csv(message, context, import_type)` — Task 5 definiše, Task 6 koristi. `_import_type` vrednosti `employees|promotions|services` konzistentne u Task 6/7. ImportLog kolone Task 2 ↔ Task 3/4. ✓
- **Undo:** `undo_import` grana po popunjenim ID kolonama (promotions/services/employees) — Task 7 Step 6. `/ponisti_import` radi za sva tri tipa. ✓
