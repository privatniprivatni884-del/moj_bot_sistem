# F6-7 Cross-Father Analitika Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Cross-father analitika feature zahteva po kategoriji (template-u) + heuristički predlozi (≥50% prag) na `/features` stranici godfather dashboard-a.

**Architecture:** Nova `template` kolona u `feature_request_logs` (godfather šema) sa backfill-om iz `child_bot_id` prefiksa; father forwarder šalje template iz `BotRegistry`; agregacija SQL GROUP BY u letu; prikaz na postojećoj `/features` stranici. Bez LLM-a, bez novih tabela, bez cron-a.

**Tech Stack:** Python ≥3.11, SQLAlchemy 2 (async), aiohttp + aiohttp_jinja2, Alembic, pytest (asyncio).

**Spec:** `docs/superpowers/specs/2026-08-21-f6-7-cross-father-analytics-design.md`

## Global Constraints

- Pokrivenost: full suite mora ostati ≥90% (coverage gate u CI).
- Bez LLM poziva bilo gde (B2 odluka kasnije).
- Ne dirati: content-gap pipeline (`src/crews/godfather/*`, `src/father/selfimprove/*`), `SystemReport` model, dead-code bug u `godfather_forwarder.py` results bloku (`"method": "api" if sent else "db"` — ostaje kako jeste, van opsega).
- Šeme: godfather objekti su u `"godfather"` šemi; migracija prati obrazac iz `a4b5c6d7e8f0` (batch_alter_table bez prefiksa + ručni prefiks u raw SQL-u, dialect check za sqlite).
- `request_type` vrednosti su kod-generisane konstante (VERIFIKOVANO grep-om: `FEATURE_PATTERNS` ključevi u `unmet_demand.py`, `"cancel_deadline"` u `cancel.py`, `"online_payment_intent"` u `online_payment.py`) — bez normalizacije.
- `check_labels.py` proverava SAMO child UI labele (`src/bot/child/ui_labels.py`) — godfather HTML nije u opsegu; script se samo pokreće kao verifikacija da je exit 0.
- Commit stil: `tip: kratak opis` (feat/tests/docs), kao postojeća istorija.
- Rad u worktree-u (kreiraće se pri izvršenju), TDD, commit po tasku.

---

### Task 1: Model polje `template` + Alembic migracija sa backfill-om

**Files:**
- Modify: `src/models/godfather.py` (klasa `FeatureRequestLog`, posle `description` polja, oko linija 38-48)
- Create: `alembic/versions/d8e9f0a1b2c3_add_template_to_feature_request_logs.py`
- Test: `tests/unit/test_feature_request_log_template.py` (novi)

**Interfaces:**
- Produces: `FeatureRequestLog.template: Mapped[str]` (String(255), ORM default `""`) — koriste Task 2, 3, 4.
- Alembic head posle ovog taska: `d8e9f0a1b2c3` (down_revision `c7d8e9f0a1b2` — trenutni head, VERIFIKOVANO).

- [ ] **Step 1: Napiši test koji pada**

```python
# tests/unit/test_feature_request_log_template.py
from __future__ import annotations

from src.models.godfather import FeatureRequestLog


def test_feature_request_log_has_template_column():
    col = FeatureRequestLog.__table__.columns["template"]
    assert str(col.type) == "VARCHAR(255)"


def test_template_orm_default_is_empty_string():
    fr = FeatureRequestLog(
        father_bot_id="father1",
        child_bot_id="frizer-e123",
        request_type="cancel_deadline",
        description="test",
    )
    assert fr.template == ""
```

- [ ] **Step 2: Pokreni test da pade**

Run: `.venv/bin/python -m pytest tests/unit/test_feature_request_log_template.py -v`
Expected: FAIL — `KeyError: 'template'`

- [ ] **Step 3: Dodaj polje u model**

U `src/models/godfather.py`, unutar klase `FeatureRequestLog`, posle reda `description: Mapped[str] = mapped_column(Text, nullable=False)` dodati:

```python
    template: Mapped[str] = mapped_column(String(255), default="")
```

- [ ] **Step 4: Kreiraj migraciju**

```python
# alembic/versions/d8e9f0a1b2c3_add_template_to_feature_request_logs.py
"""feature_request_logs: template kolona + backfill iz child_bot_id prefiksa

Revision ID: d8e9f0a1b2c3
Revises: c7d8e9f0a1b2
Create Date: 2026-08-21 10:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

revision: str = "d8e9f0a1b2c3"
down_revision: Union[str, Sequence[str], None] = "c7d8e9f0a1b2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

GODFATHER_SCHEMA = "godfather"


def upgrade() -> None:
    with op.batch_alter_table("feature_request_logs") as batch_op:
        batch_op.add_column(
            sa.Column("template", sa.String(255), nullable=False, server_default="")
        )

    is_sqlite = op.get_bind().dialect.name == "sqlite"
    if is_sqlite:
        op.execute(
            "UPDATE feature_request_logs "
            "SET template = substr(child_bot_id, 1, instr(child_bot_id, '-') - 1) "
            "WHERE instr(child_bot_id, '-') > 1"
        )
    else:
        op.execute(
            f"UPDATE {GODFATHER_SCHEMA}.feature_request_logs "
            "SET template = split_part(child_bot_id, '-', 1)"
        )


def downgrade() -> None:
    with op.batch_alter_table("feature_request_logs") as batch_op:
        batch_op.drop_column("template")
```

- [ ] **Step 5: Dodaj backfill test u postojeći alembic test**

U `tests/unit/test_alembic.py`, u postojeću klasu migracionih testova (koja koristi `tmp_db` fixture i helper-e `_alembic_cfg`/`upgrade` — obrazac kao `test_invite_code_and_bot_events_after_upgrade`, linija ~203), dodati metod:

```python
    def test_feature_request_logs_template_backfill(self, tmp_db):
        import sqlite3

        cfg = _alembic_cfg(tmp_db)
        upgrade(cfg, "c7d8e9f0a1b2")

        conn = sqlite3.connect(tmp_db)
        conn.execute(
            "INSERT INTO feature_request_logs "
            "(father_bot_id, child_bot_id, request_type, description, is_implemented) "
            "VALUES ('f1', 'frizer-e123', 'masaza', 'd1', 0),"
            "('f1', 'bot123', 'x', 'd2', 0)"
        )
        conn.commit()
        conn.close()

        upgrade(cfg, "head")

        conn = sqlite3.connect(tmp_db)
        rows = dict(
            conn.execute(
                "SELECT child_bot_id, template FROM feature_request_logs"
            ).fetchall()
        )
        conn.close()
        assert rows["frizer-e123"] == "frizer"
        assert rows["bot123"] == ""
```

Run: `.venv/bin/python -m pytest tests/unit/test_alembic.py::TestAlembicMigrations::test_feature_request_logs_template_backfill -v` (ime klase proveriti u fajlu)
Expected: PASS

- [ ] **Step 6: Pokreni test + verifikuj lanac migracija**

Run: `.venv/bin/python -m pytest tests/unit/test_feature_request_log_template.py tests/unit/test_alembic.py -v`
Expected: sve PASS

- [ ] **Step 7: Commit**

```bash
git add src/models/godfather.py alembic/versions/d8e9f0a1b2c3_add_template_to_feature_request_logs.py tests/unit/test_feature_request_log_template.py tests/unit/test_alembic.py
git commit -m "feat: template kolona u feature_request_logs + backfill migracija"
```

---

### Task 2: Receive ruta čuva template (+ fallback na prefiks)

**Files:**
- Modify: `src/godfather/routes/settings.py` (handler `receive_feature_request`, linije 24-70)
- Test: `tests/unit/test_godfather_receive_template.py` (novi)

**Interfaces:**
- Consumes: `FeatureRequestLog.template` (Task 1).
- Produces: POST `/api/feature-request` prima opciono `template` polje; fallback: prefiks `child_bot_id` pre prvog `-`, ili `""` ako nema `-`. Payload polje koristi Task 3.

- [ ] **Step 1: Napiši testove koji padaju**

```python
# tests/unit/test_godfather_receive_template.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import web

from src.godfather.routes.settings import routes as settings_routes


@pytest.fixture(autouse=True)
def _set_master_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", "test-key")


def _make_app():
    app = web.Application()
    app["db_cfg"] = MagicMock()
    app.add_routes(settings_routes)
    return app


def _capturing_sm(captured: list):
    session = MagicMock()
    session.execute = AsyncMock(return_value=MagicMock())
    session.commit = AsyncMock()
    session.add = captured.append
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    return MagicMock(return_value=cm)


def _payload(**overrides):
    base = {
        "father_id": "father1",
        "child_id": "frizer-e123",
        "request_type": "cancel_deadline",
        "description": "opis",
    }
    base.update(overrides)
    return base


@pytest.mark.asyncio
async def test_stores_template_from_payload(aiohttp_client):
    captured: list = []
    with (
        patch(
            "src.godfather.routes.settings.get_sessionmaker",
            return_value=_capturing_sm(captured),
        ),
        patch(
            "src.godfather.routes.settings.notify_feature_request",
            new_callable=AsyncMock,
        ),
    ):
        client = await aiohttp_client(_make_app())
        resp = await client.post(
            "/api/feature-request",
            json=_payload(template="frizer"),
            headers={"X-API-Key": "test-key"},
        )
    assert resp.status == 200
    assert captured[0].template == "frizer"


@pytest.mark.asyncio
async def test_fallback_to_child_id_prefix(aiohttp_client):
    captured: list = []
    with (
        patch(
            "src.godfather.routes.settings.get_sessionmaker",
            return_value=_capturing_sm(captured),
        ),
        patch(
            "src.godfather.routes.settings.notify_feature_request",
            new_callable=AsyncMock,
        ),
    ):
        client = await aiohttp_client(_make_app())
        resp = await client.post(
            "/api/feature-request",
            json=_payload(),
            headers={"X-API-Key": "test-key"},
        )
    assert resp.status == 200
    assert captured[0].template == "frizer"


@pytest.mark.asyncio
async def test_empty_template_when_no_dash(aiohttp_client):
    captured: list = []
    with (
        patch(
            "src.godfather.routes.settings.get_sessionmaker",
            return_value=_capturing_sm(captured),
        ),
        patch(
            "src.godfather.routes.settings.notify_feature_request",
            new_callable=AsyncMock,
        ),
    ):
        client = await aiohttp_client(_make_app())
        resp = await client.post(
            "/api/feature-request",
            json=_payload(child_id="bot123"),
            headers={"X-API-Key": "test-key"},
        )
    assert resp.status == 200
    assert captured[0].template == ""
```

- [ ] **Step 2: Pokreni testove da padnu**

Run: `.venv/bin/python -m pytest tests/unit/test_godfather_receive_template.py -v`
Expected: FAIL — `AttributeError: 'FeatureRequestLog' object has no attribute 'template'` (prvi test), ostali padaju na asercijama

- [ ] **Step 3: Implementiraj u ruti**

U `receive_feature_request`, posle linije `description = data.get("description", "").strip()` dodati:

```python
    template = data.get("template", "").strip()
    if not template:
        template = child_bot_id.split("-", 1)[0] if "-" in child_bot_id else ""
```

I u konstruktor `FeatureRequestLog(...)` dodati argument `template=template,`.

- [ ] **Step 4: Pokreni testove da prođu + regresija rute**

Run: `.venv/bin/python -m pytest tests/unit/test_godfather_receive_template.py tests/unit/test_godfather_routes.py -v`
Expected: sve PASS

- [ ] **Step 5: Commit**

```bash
git add src/godfather/routes/settings.py tests/unit/test_godfather_receive_template.py
git commit -m "feat: receive ruta cuva template uz fallback na child_id prefiks"
```

---

### Task 3: Forwarder šalje template (API payload + DB fallback)

**Files:**
- Modify: `src/services/godfather_forwarder.py` (`forward_pending_feature_requests` oko linija 142-175, `_insert_feature_request_db` oko linija 106-121)
- Test: `tests/unit/test_forwarder_template.py` (novi)

**Interfaces:**
- Consumes: `BotRegistry.template` (postoji u `src/models/father.py`), `FeatureRequestLog.template` (Task 1).
- Produces: payload sadrži `"template": str`; `_insert_feature_request_db` upisuje isto polje.

- [ ] **Step 1: Proveri import i napiši testove koji padaju**

Proveriti da import blok već ima `FeatureRequest` iz `src.models.father` — dodati `BotRegistry` u isti import.

```python
# tests/unit/test_forwarder_template.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.services import godfather_forwarder as gf


class _Res:
    def __init__(self, rows=None, scalars=None):
        self._rows = rows or []
        self._scalars = scalars or []

    def all(self):
        return self._rows

    def scalars(self):
        s = MagicMock()
        s.all.return_value = self._scalars
        return s


def _fr():
    fr = MagicMock()
    fr.child_bot_id = "frizer-e123"
    fr.request_type = "cancel_deadline"
    fr.description = "d"
    fr.is_sent_to_godfather = False
    fr.id = 1
    return fr


def _app_with_db():
    app = MagicMock()
    app.get.return_value = MagicMock()
    return app


def _father_sm(session):
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    return MagicMock(return_value=cm)


@pytest.mark.asyncio
async def test_api_payload_contains_template():
    app = _app_with_db()
    payloads: list = []

    async def _post(url, key, data):
        payloads.append(data)
        return True

    session = MagicMock()
    session.execute = AsyncMock(
        side_effect=[
            _Res(rows=[("frizer-e123", "frizer")]),
            _Res(scalars=[_fr()]),
        ]
    )

    with (
        patch.object(gf, "_load_config", lambda a: None),
        patch.object(gf, "get_sessionmaker", return_value=_father_sm(session)),
        patch.object(gf, "post_feature_request", new=_post),
    ):
        results = await gf.forward_pending_feature_requests(app)

    assert results == [{"id": 1, "success": True, "method": "api"}]
    assert payloads[0]["template"] == "frizer"


@pytest.mark.asyncio
async def test_unknown_bot_gets_empty_template():
    app = _app_with_db()
    payloads: list = []

    async def _post(url, key, data):
        payloads.append(data)
        return True

    session = MagicMock()
    session.execute = AsyncMock(
        side_effect=[
            _Res(rows=[]),
            _Res(scalars=[_fr()]),
        ]
    )

    with (
        patch.object(gf, "_load_config", lambda a: None),
        patch.object(gf, "get_sessionmaker", return_value=_father_sm(session)),
        patch.object(gf, "post_feature_request", new=_post),
    ):
        await gf.forward_pending_feature_requests(app)

    assert payloads[0]["template"] == ""


@pytest.mark.asyncio
async def test_db_fallback_passes_template():
    app = _app_with_db()

    async def _post(url, key, data):
        return False

    session = MagicMock()
    session.execute = AsyncMock(
        side_effect=[
            _Res(rows=[("frizer-e123", "frizer")]),
            _Res(scalars=[_fr()]),
        ]
    )

    added: list = []
    gf_session = MagicMock()
    gf_session.add = added.append
    gf_session.commit = AsyncMock()
    gf_cm = AsyncMock()
    gf_cm.__aenter__.return_value = gf_session

    with (
        patch.object(gf, "_load_config", lambda a: None),
        patch.object(gf, "get_sessionmaker", return_value=_father_sm(session)),
        patch.object(gf, "post_feature_request", new=_post),
        patch.object(
            gf, "get_godfather_sessionmaker", return_value=MagicMock(return_value=gf_cm)
        ),
    ):
        results = await gf.forward_pending_feature_requests(app)

    assert results[0]["success"] is True
    assert added[0].template == "frizer"
```

- [ ] **Step 2: Pokreni testove da padnu**

Run: `.venv/bin/python -m pytest tests/unit/test_forwarder_template.py -v`
Expected: FAIL — `KeyError: 'template'` / asercione greške

- [ ] **Step 3: Implementiraj**

U `forward_pending_feature_requests`, pre petlje `for fr in pending:` dodati:

```python
        registry_result = await session.execute(
            select(BotRegistry.bot_id, BotRegistry.template)
        )
        templates = {row[0]: row[1] or "" for row in registry_result.all()}
```

U payload dict dodati `"template": templates.get(fr.child_bot_id, ""),`.

U `_insert_feature_request_db` konstruktor `GFFeatureRequestLog(...)` dodati `template=data.get("template", ""),`.

Import: u `src/models.father` import dodati `BotRegistry` (uz postojeći `FeatureRequest`).

- [ ] **Step 4: Pokreni testove + regresija forwardera**

Run: `.venv/bin/python -m pytest tests/unit/test_forwarder_template.py tests/unit/test_godfather_forwarder.py -v`
Expected: sve PASS

- [ ] **Step 5: Commit**

```bash
git add src/services/godfather_forwarder.py tests/unit/test_forwarder_template.py
git commit -m "feat: forwarder salje template u feature request payloadu"
```

---

### Task 4: Agregaciona funkcija `get_cross_category_analytics`

**Files:**
- Modify: `src/godfather/services.py` (dodatak posle `get_all_features`, oko linija 344-348)
- Test: `tests/unit/test_cross_category_analytics.py` (novi)

**Interfaces:**
- Consumes: `FeatureRequestLog.template` (Task 1).
- Produces: `get_cross_category_analytics(db_cfg: DatabaseConfig) -> dict` sa strukturom `{"categories": [{"template": str, "total_bots": int, "requests": [{"request_type": str, "bots": int, "total": int, "pct": int, "sample_description": str}]}], "suggestions": [{"template": str, "request_type": str, "bots": int, "total": int}]}` — koristi Task 5.

- [ ] **Step 1: Napiši testove koji padaju**

```python
# tests/unit/test_cross_category_analytics.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.godfather.services import get_cross_category_analytics


def _num_rows():
    return [
        ("frizer", "masaza", 2, "masaža bi bila super"),
        ("frizer", "cancel_deadline", 1, "duži rok otkazivanja"),
        ("", "online_payment_intent", 1, "plaćanje"),
    ]


def _den_rows():
    return [
        ("frizer", 4),
        ("", 1),
    ]


@pytest.fixture
def analytics_db():
    num_res = MagicMock()
    num_res.all.return_value = _num_rows()
    den_res = MagicMock()
    den_res.all.return_value = _den_rows()
    session = MagicMock()
    session.execute = AsyncMock(side_effect=[num_res, den_res])
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    with patch(
        "src.godfather.services.get_sessionmaker", return_value=MagicMock(return_value=cm)
    ):
        yield


@pytest.mark.asyncio
async def test_categories_grouped_and_sorted(analytics_db):
    out = await get_cross_category_analytics(MagicMock())
    assert len(out["categories"]) == 1
    cat = out["categories"][0]
    assert cat["template"] == "frizer"
    assert cat["total_bots"] == 4
    assert [r["request_type"] for r in cat["requests"]] == ["masaza", "cancel_deadline"]


@pytest.mark.asyncio
async def test_pct_and_counts(analytics_db):
    out = await get_cross_category_analytics(MagicMock())
    req = out["categories"][0]["requests"][0]
    assert req["bots"] == 2
    assert req["total"] == 4
    assert req["pct"] == 50


@pytest.mark.asyncio
async def test_suggestion_at_exact_50_percent(analytics_db):
    out = await get_cross_category_analytics(MagicMock())
    assert out["suggestions"] == [
        {"template": "frizer", "request_type": "masaza", "bots": 2, "total": 4}
    ]


@pytest.mark.asyncio
async def test_below_threshold_no_suggestion(analytics_db):
    out = await get_cross_category_analytics(MagicMock())
    types = [s["request_type"] for s in out["suggestions"]]
    assert "cancel_deadline" not in types


@pytest.mark.asyncio
async def test_empty_template_excluded(analytics_db):
    out = await get_cross_category_analytics(MagicMock())
    templates = [c["template"] for c in out["categories"]]
    assert "" not in templates
```

- [ ] **Step 2: Pokreni testove da padnu**

Run: `.venv/bin/python -m pytest tests/unit/test_cross_category_analytics.py -v`
Expected: FAIL — `ImportError: cannot import name 'get_cross_category_analytics'`

- [ ] **Step 3: Implementiraj funkciju**

Dodati u `src/godfather/services.py` (funkcija koristi već importovane `select`, `func`, `FeatureRequestLog`, `get_sessionmaker`):

```python
async def get_cross_category_analytics(db_cfg: DatabaseConfig) -> dict:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        numerator = await session.execute(
            select(
                FeatureRequestLog.template,
                FeatureRequestLog.request_type,
                func.count(func.distinct(FeatureRequestLog.child_bot_id)),
                func.max(FeatureRequestLog.description),
            )
            .where(FeatureRequestLog.is_implemented.is_(False))
            .where(FeatureRequestLog.template != "")
            .group_by(FeatureRequestLog.template, FeatureRequestLog.request_type)
        )
        denominator = await session.execute(
            select(
                FeatureRequestLog.template,
                func.count(func.distinct(FeatureRequestLog.child_bot_id)),
            )
            .where(FeatureRequestLog.template != "")
            .group_by(FeatureRequestLog.template)
        )

    totals: dict[str, int] = {
        row[0]: int(row[1] or 0) for row in denominator.all()
    }

    categories: dict[str, list] = {}
    suggestions: list = []
    for template, request_type, bots, sample_description in numerator.all():
        bots_int = int(bots or 0)
        total = totals.get(template, 0)
        pct = round(bots_int / total * 100) if total else 0
        categories.setdefault(template, []).append(
            {
                "request_type": request_type,
                "bots": bots_int,
                "total": total,
                "pct": pct,
                "sample_description": sample_description or "",
            }
        )
        if total and bots_int / total >= 0.5:
            suggestions.append(
                {
                    "template": template,
                    "request_type": request_type,
                    "bots": bots_int,
                    "total": total,
                }
            )

    category_list = [
        {
            "template": template,
            "total_bots": totals.get(template, 0),
            "requests": sorted(
                requests, key=lambda r: (-r["bots"], r["request_type"])
            ),
        }
        for template, requests in sorted(categories.items())
    ]
    suggestions.sort(key=lambda s: (-s["bots"], s["template"], s["request_type"]))

    return {"categories": category_list, "suggestions": suggestions}
```

- [ ] **Step 4: Pokreni testove da prođu**

Run: `.venv/bin/python -m pytest tests/unit/test_cross_category_analytics.py -v`
Expected: 5 PASS

- [ ] **Step 5: Commit**

```bash
git add src/godfather/services.py tests/unit/test_cross_category_analytics.py
git commit -m "feat: cross-category agregacija sa 50% pragom predloga"
```

---

### Task 5: UI — sekcija "Po kategorijama" na /features stranici

**Files:**
- Modify: `src/godfather/routes/web_ui.py` (handler `features_list`, linije 110-119; import blok na vrhu)
- Modify: `src/godfather/templates/features.html` (posle div-a sa filter dugmićima, pre glavne `<div class="card">` tabele)
- Test: `tests/unit/test_features_cross_ui.py` (novi)

**Interfaces:**
- Consumes: `get_cross_category_analytics()` (Task 4), login flow (`require_web_session`, BOT_MASTER_KEY).
- Produces: `/features` stranica sa sekcijom "Po kategorijama" (sakrivena kad nema podataka).

- [ ] **Step 1: Napiši testove koji padaju**

```python
# tests/unit/test_features_cross_ui.py
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp_jinja2
import jinja2
import pytest
from aiohttp import web

CROSS = {
    "categories": [
        {
            "template": "frizer",
            "total_bots": 4,
            "requests": [
                {
                    "request_type": "masaza",
                    "bots": 2,
                    "total": 4,
                    "pct": 50,
                    "sample_description": "masaža bi bila super",
                },
                {
                    "request_type": "cancel_deadline",
                    "bots": 1,
                    "total": 4,
                    "pct": 25,
                    "sample_description": "duži rok",
                },
            ],
        }
    ],
    "suggestions": [
        {"template": "frizer", "request_type": "masaza", "bots": 2, "total": 4}
    ],
}

CROSS_EMPTY = {"categories": [], "suggestions": []}


@pytest.fixture(autouse=True)
def _set_key(monkeypatch):
    monkeypatch.setenv("BOT_MASTER_KEY", "test-key")


def _make_app():
    app = web.Application()
    aiohttp_jinja2.setup(
        app, loader=jinja2.FileSystemLoader("src/godfather/templates")
    )
    app["db_cfg"] = MagicMock()
    from src.godfather.routes.web_ui import routes as ui_routes

    app.add_routes(ui_routes)
    return app


@pytest.mark.asyncio
async def test_features_shows_categories_and_suggestions(aiohttp_client):
    with (
        patch(
            "src.godfather.routes.web_ui.get_all_features",
            new_callable=AsyncMock,
            return_value=[],
        ),
        patch(
            "src.godfather.routes.web_ui.get_cross_category_analytics",
            new_callable=AsyncMock,
            return_value=CROSS,
        ),
    ):
        client = await aiohttp_client(_make_app())
        login = await client.post(
            "/login", data={"key": "test-key"}, allow_redirects=False
        )
        resp = await client.get("/features", cookies=login.cookies)
    text = await resp.text()
    assert resp.status == 200
    assert "Po kategorijama" in text
    assert "Dodaj" in text
    assert "masaza" in text
    assert "2 od 4 botova (50%)" in text
    assert "cancel_deadline" in text


@pytest.mark.asyncio
async def test_features_hides_section_when_empty(aiohttp_client):
    with (
        patch(
            "src.godfather.routes.web_ui.get_all_features",
            new_callable=AsyncMock,
            return_value=[],
        ),
        patch(
            "src.godfather.routes.web_ui.get_cross_category_analytics",
            new_callable=AsyncMock,
            return_value=CROSS_EMPTY,
        ),
    ):
        client = await aiohttp_client(_make_app())
        login = await client.post(
            "/login", data={"key": "test-key"}, allow_redirects=False
        )
        resp = await client.get("/features", cookies=login.cookies)
    text = await resp.text()
    assert resp.status == 200
    assert "Po kategorijama" not in text
```

- [ ] **Step 2: Pokreni testove da padnu**

Run: `.venv/bin/python -m pytest tests/unit/test_features_cross_ui.py -v`
Expected: FAIL — `ImportError: cannot import name 'get_cross_category_analytics' from 'src.godfather.routes.web_ui'` (patch cilja nepostojeću referencu)

- [ ] **Step 3: Proširi handler**

U `src/godfather/routes/web_ui.py`: u postojeći import iz services dodati `get_cross_category_analytics` (uz `get_all_features`). Handler `features_list` zameniti krajem:

```python
    features = await get_all_features(request.app["db_cfg"], implemented_filter=implemented)
    cross = await get_cross_category_analytics(request.app["db_cfg"])
    return {"features": features, "cross": cross}
```

- [ ] **Step 4: Dodaj sekciju u features.html**

Posle zatvaranja prvog `<div style="margin-bottom:1rem;">...</div>` bloka (filter dugmići), pre `<div class="card">` sa tabelom, ubaciti:

```html
{% if cross and cross.categories %}
<h2 style="margin:1.5rem 0 0.75rem;">&#128202; Po kategorijama</h2>
{% if cross.suggestions %}
<div class="card" style="margin-bottom:1rem;">
    <strong>Predlozi:</strong>
    <ul>
        {% for s in cross.suggestions %}
        <li>Dodaj <em>{{ s.request_type }}</em> u template <em>{{ s.template }}</em>
            — {{ s.bots }} od {{ s.total }} botova</li>
        {% endfor %}
    </ul>
</div>
{% endif %}
{% for c in cross.categories %}
<div class="card" style="margin-bottom:1rem;">
    <strong>{{ c.template }}</strong> ({{ c.total_bots }} botova ukupno)
    <ul>
        {% for r in c.requests %}
        <li>{{ r.request_type }} — {{ r.bots }} od {{ r.total }} botova ({{ r.pct }}%)</li>
        {% endfor %}
    </ul>
</div>
{% endfor %}
{% endif %}
```

- [ ] **Step 5: Pokreni testove + regresija web UI**

Run: `.venv/bin/python -m pytest tests/unit/test_features_cross_ui.py tests/unit/test_godfather_web_ui.py -v`
Expected: sve PASS

- [ ] **Step 6: Commit**

```bash
git add src/godfather/routes/web_ui.py src/godfather/templates/features.html tests/unit/test_features_cross_ui.py
git commit -m "feat: Po kategorijama sekcija sa predlozima na /features stranici"
```

---

### Task 6: Finalna verifikacija + backlog update

**Files:**
- Modify: `docs/superpowers/backlog.md` (tabela otvorenih stavki linija 10 + sekcija `### 7. Cross-Father analitika i predlozi`, oko linija 175-181)

**Interfaces:**
- Consumes: sve prethodne taskove merge-ovane lokalno.

- [ ] **Step 1: Pokreni kompletan CI lokalno**

Run: `bash scripts/ci.sh`
Expected: ruff clean, full suite green (coverage ≥90%), house-rules 8/8 PASS, verify_commands OK, check_labels exit 0 (WARN-ovi za undo_import ključeve su preegzistirajući, ne blokiraju)

- [ ] **Step 2: Ažuriraj backlog — tabela otvorenih stavki**

U `docs/superpowers/backlog.md` redu tabele (linija ~10):

```
| F6-7 | Cross-Father analitika i predlozi (~40%) | Srednji |
```

zameniti sa:

```
| F6-7 | Cross-Father analitika i predlozi — V1 Završeno 2026-08-21 | Srednji |
```

- [ ] **Step 3: Ažuriraj backlog — sekcija stavke 7**

U sekciji `### 7. Cross-Father analitika i predlozi` zameniti liniju `**Status (verifikovano 2026-08-18):**` i tri bullet-a ispod sa:

```markdown
**Status: [x] Završeno V1 (2026-08-21).** Template kolona u `feature_request_logs`
(backfill iz `child_bot_id` prefiksa), forwarder šalje template iz `BotRegistry`,
agregacija po kategoriji sa heurističkim predlozima (≥50% prag, bez LLM-a),
sekcija "Po kategorijama" na `/features`. Spec:
`specs/2026-08-21-f6-7-cross-father-analytics-design.md`.
**Ograničenje V1:** denominator su botovi koji su ikad tražili nešto — tačni
per-template ukupnosti (SystemReport v2) ostaju kao buduća stavka.
```

- [ ] **Step 4: Commit + merge-ready provera**

```bash
git add docs/superpowers/backlog.md
git commit -m "docs(backlog): F6-7 cross-father analitika V1 — Zavrseno"
git log --oneline -7
```

Expected: 6 task commit-a + ovaj docs commit.
