# Migracija na Python 3.12 + Supervisor sistem — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Premestiti ceo sistem na Python 3.12 (jedini interpreter, zamena `.venv`), dodati CrewAI kao opcionalnu zavisnost iza `FATHER_AI_ENABLED` flaga, i implementirati supervisor sistem (dnevno/nedeljno/mesečno) koji agregira podatke iz baze, pravi izveštaje heuristikom, a LLM/CrewAI obradu rezerviše iza flaga.

**Architecture:** Python 3.12 zamena venv-a. Novi modul `src/crews/father/supervisor.py` sa `SUPERVISOR_PERIODS` registrom i generičkom `supervisor_loop`. `rules.py` dobija `build_daily_items`, `build_weekly_trends`, `build_monthly_proposals`. `db.py` dobija `aggregate_daily`, `aggregate_weekly`, `aggregate_monthly`, `save_supervisor_report`. Nova tabela `supervisor_reports` u `src/models/father.py`. CrewAI putanja gated: `src/crews/father/crew_supervisor.py`. `src/bot/father.py` menja stari `_supervisor_loop` → `supervisor_loop`; `src/father/supervisor_crew.py` se uklanja.

**Tech Stack:** Python 3.12, SQLAlchemy 2.0 asyncio, asyncpg, aiohttp, pytest, crewai==0.11.2 (opcionalno).

## Global Constraints

- `src/*.py` ne sme preći 400 linija (provera u `scripts/check_house_rules.sh`).
- `ruff check src/ tests/` čisto pre commit-a; line-length 100.
- Bez komentara u kodu osim ako se traže; bez emoji-ja.
- Korisnički vidljive poruke: srpski.
- TDD: test se piše pre implementacije.
- Ceo suite zelen pre commit-a: `.venv/bin/python -m pytest -q` (coverage ≥ 90).
- Pin-ovi iz `pyproject.toml` se zadržavaju — bez nadogradnje verzija (osim `crewai` koji se dodaje).
- Stari `.venv` se ne briše dok novi ne prođe ceo suite na 3.12.
- Pre-commit hook zahteva aktiviran venv: `source .venv/bin/activate && git commit`.
- Restart botova = odluka vlasnika (traži potvrdu pre izvršenja).
- Commit stil: postojeća konvencija (kratke imperative poruke).

---

## Task 1: Instalacija python3.12 + zamena `.venv` + migracija skripti

**Files:**
- Modify: `pyproject.toml` (bez izmena u ovom task-u osim ako zahtev)
- Modify: `scripts/setup-system.sh` (varijabla za python)
- Modify: `scripts/deploy.sh`, `scripts/check_system.sh` (ako koriste eksplicitnu verziju)
- Ops: `dnf install python3.12`, kreiranje novog venv-a, pun suite

**Context:** Sistem je na Python 3.14.6 (jedini interpreter). CrewAI 0.11.2 vuče `langchain<0.2` → `numpy<2` → `numpy 1.26.4` koji nema cp314 wheel (verifikovano `pip install --dry-run`). Fedora 44 nudi `python3.12` paket. Zamenjujemo `.venv` na 3.12.

- [ ] **Step 1: Proveri dostupnost paketa**

Run: `dnf list available python3.12`
Expected: `python3.12` (3.12.13-6) dostupan.

- [ ] **Step 2: Instaliraj python3.12 (traži vlasnika za sudo)**

```bash
sudo dnf install -y python3.12
```

Ovo zahteva sudo — pitaj vlasnika za potvrdu pre pokretanja (AGENTS.md: instalacije bez pitanja se ne pokreću).

- [ ] **Step 3: Verify interpreter**

Run: `python3.12 --version`
Expected: `Python 3.12.x`.

- [ ] **Step 4: Backup trenutnog dep seta**

```bash
.venv/bin/pip freeze > /tmp/venv_py314_freeze.txt
```

- [ ] **Step 5: Kreiraj novi venv na 3.12 i instaliraj deps**

```bash
mv .venv .venv-py314-backup
python3.12 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -e .
.venv/bin/pip install -e ".[dev]"
```

Expected: svi pin-ovi instalirani na 3.12 (numpy nije u glavnim dep-ovima, pa nema rizika).

- [ ] **Step 6: Pokreni ceo suite na 3.12**

Run: `.venv/bin/python -m pytest -q`
Expected: svi zeleni, coverage ≥ 90.

- [ ] **Step 7: Pokreni kućni red**

Run: `bash scripts/check_house_rules.sh`
Expected: bez regresije metrika.

- [ ] **Step 8: Ažuriraj `scripts/setup-system.sh` da koristi 3.12**

Trenutno `python3 -m venv` — na sistemu `python3` je 3.14. Promeni na varijablu:

```bash
PYTHON_BIN="${PYTHON_BIN:-python3.12}"
"$PYTHON_BIN" -m venv "$INSTALL_DIR/.venv"
```

- [ ] **Step 9: Proveri da li druge skripte koriste eksplicitnu verziju**

`scripts/deploy.sh` i `scripts/check_system.sh` koriste `.venv/bin/...` (relativno) — ne menjaju se. `scripts/systemd/child-bot@.service` koristi `/opt/moj_bot_sistem/.venv/bin/python` — samo dokumentovati (WSL, ne aktivirati).

- [ ] **Step 10: Obriši backup venv (tek posle zelenog suite-a, uz potvrdu vlasnika)**

```bash
rm -rf .venv-py314-backup
```

Ako vlasnik želi zadržati backup duže, preskočiti ovaj korak.

- [ ] **Step 11: Commit**

```bash
git add scripts/setup-system.sh
git commit -m "ops: migracija venv-a na python 3.12"
```

---

## Task 2: CrewAI instalacija na 3.12 (Gate — Plan A ili Plan B)

**Files:**
- Modify: `pyproject.toml` (opcionalna zavisnost `ai`)
- Ops: `pip install crewai`

**Context:** Design sekcija 8. Ako CrewAI pukne i na 3.12 → Plan B (AsyncGroq fallback). Odluka se donosi na osnovu ovog task-a, PRE supervisor implementacije.

- [ ] **Step 1: Dodaj `ai` opcionalnu zavisnost u `pyproject.toml`**

```toml
[project.optional-dependencies]
ai = [
    "crewai==0.11.2",
]
```

- [ ] **Step 2: Pokušaj instalaciju crewai na 3.12**

```bash
.venv/bin/pip install "crewai==0.11.2"
```

Expected (Plan A): instalira se uspešno (numpy 1.26.4 ima cp312 wheel).
Expected (Plan B): metadata-generation-failed ili slično → plan B.

- [ ] **Step 3: Verify import**

```bash
.venv/bin/python -c "import crewai; print(crewai.__version__)"
```

- [ ] **Step 4: Commit pyproject promenu**

```bash
git add pyproject.toml
git commit -m "feat: crewai kao opcionalna ai zavisnost"
```

- [ ] **Step 5: Zabeleži odluku u backlog (A ili B)**

U `docs/superpowers/backlog.md` dodaj napomenu koji plan je aktivan (A = CrewAI, B = AsyncGroq fallback). Ovaj izbor usmerava Task 6 (crew_supervisor.py).

---

## Task 3: `SupervisorReport` model + nova tabela `supervisor_reports`

**Files:**
- Modify: `src/models/father.py` (nova tabela `SupervisorReport`)
- Modify: `src/crews/father/db.py` (opciono — `save_supervisor_report` se dodaje u Task 4)
- Test: `tests/unit/test_models_father.py` (ili postojeći model test fajl)

**Interfaces:**
- Produces: SQLAlchemy model `SupervisorReport` u tabeli `supervisor_reports` (schema `father`)

- [ ] **Step 1: Napiši failing test**

Ako postoji `tests/unit/test_models_father.py`, proširi; inače kreiraj. Test da model ima očekivane kolone (koristi `__table_args__["schema"] == "father"` i `__tablename__ == "supervisor_reports"`).

- [ ] **Step 2: Pokreni test i potvrdi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_models_father.py -v --no-cov`
Expected: FAIL (model ne postoji).

- [ ] **Step 3: Dodaj model u `src/models/father.py`**

```python
class SupervisorReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "supervisor_reports"
    __table_args__ = {"schema": FATHER_SCHEMA}

    period: Mapped[str] = mapped_column(String(20), nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    total_bots: Mapped[int] = mapped_column(Integer, default=0)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_insights: Mapped[int] = mapped_column(Integer, default=0)
    total_escalations: Mapped[int] = mapped_column(Integer, default=0)
    silent_bots: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str] = mapped_column(Text, default="")
    details_json: Mapped[str] = mapped_column(Text, default="{}")
```

(Proveri da li `IdentifiedMixin` već dodaje `id` + timestamps — da, koristi ga `AiInsight`.)

- [ ] **Step 4: Pokreni test i potvrdi da prolazi**

Run: `.venv/bin/python -m pytest tests/unit/test_models_father.py -v --no-cov`
Expected: PASS.

- [ ] **Step 5: Ruff + suite**

Run: `.venv/bin/ruff check src/ tests/` i `.venv/bin/python -m pytest -q`
Expected: čisto + zeleni.

- [ ] **Step 6: Commit**

```bash
git add src/models/father.py tests/unit/test_models_father.py
git commit -m "feat: supervisor_reports model"
```

---

## Task 4: Agregacije + `save_supervisor_report` u `db.py`

**Files:**
- Modify: `src/crews/father/db.py` (dodati `aggregate_daily`, `aggregate_weekly`, `aggregate_monthly`, `save_supervisor_report`)
- Test: `tests/unit/test_crews_father_db.py`

**Interfaces:**
- Consumes: `DatabaseConfig`, `get_sessionmaker`, `get_engine`, `_active_child_bots`, `now_aware`, `SupervisorReport`, `BotRegistry`, `AiInsight`, `AiDecision`, `FeatureRequest`
- Produces:
  - `aggregate_daily(db_cfg, tz="Europe/Belgrade") -> dict` → `{"total_bots", "total_appointments", "total_insights", "total_escalations", "silent_bots"}`
  - `aggregate_weekly(db_cfg, tz="Europe/Belgrade") -> dict` → isto za 7 dana
  - `aggregate_monthly(db_cfg, month: str | None = None) -> dict` → čita `MonthlyReport` tabelu za mesec
  - `save_supervisor_report(db_cfg, report) -> int` → `SupervisorReport` ID

- [ ] **Step 1: Napiši failing testove**

Dodaj u `tests/unit/test_crews_father_db.py` (mock session + `_active_child_bots` pattern kao postojeći testovi):

```python
from src.models.father import SupervisorReport


@pytest.mark.asyncio
async def test_save_supervisor_report_returns_id():
    db_cfg = MagicMock(spec=DatabaseConfig)
    report = SupervisorReport(
        period="daily",
        period_start=datetime(2026, 8, 8, tzinfo=timezone.utc),
        period_end=datetime(2026, 8, 9, tzinfo=timezone.utc),
    )
    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)
    mock_record = MagicMock()
    mock_record.id = 7

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db.SupervisorReport", return_value=mock_record),
    ):
        result = await save_supervisor_report(db_cfg, report)

    assert result == 7
    session.add.assert_called_once_with(mock_record)
    session.commit.assert_awaited_once()


@pytest.mark.asyncio
async def test_aggregate_daily_counts():
    db_cfg = MagicMock(spec=DatabaseConfig)
    session = AsyncMock()
    session.__aenter__.return_value = session
    sm = MagicMock(return_value=session)

    def fake_scalar(column):
        values = {1: 2, 2: 5, 3: 1}
        return values[column]

    session.scalar.side_effect = fake_scalar
    session.scalars.return_value.all.return_value = ["frizer-e276ed25", "salon-b2"]
    session.execute.return_value.scalar_one_or_none.return_value = 0

    with (
        patch("src.crews.father.db.get_sessionmaker", return_value=sm),
        patch("src.crews.father.db._active_child_bots", return_value=[("frizer-e276ed25", "frizer_e276ed25")]),
    ):
        stats = await aggregate_daily(db_cfg)

    assert stats["total_bots"] == 2
    assert stats["total_insights"] == 1
    assert stats["total_escalations"] == 1
    assert stats["silent_bots"] == 0
```

*Napomena:* agregacije koriste realne SQL upite — pri implementaciji prilagodi mock-ove stvarnoj strukturi (broj i redosled `scalar`/`scalars` poziva). Glavni cilj testova: potvrditi da se brojevi iz DB mapiraju u dict.

- [ ] **Step 2: Pokreni test i potvrdi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_father_db.py::test_save_supervisor_report_returns_id -v --no-cov`
Expected: FAIL (funkcije ne postoje).

- [ ] **Step 3: Implementiraj u `src/crews/father/db.py`**

```python
async def _count_bots(db_cfg: DatabaseConfig) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(func.count()).select_from(BotRegistry).where(BotRegistry.is_active.is_(True))
        )
        return int(result.scalar_one() or 0)


async def _count_insights(db_cfg: DatabaseConfig, since: datetime) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(func.count()).select_from(AiInsight).where(AiInsight.created_at >= since)
        )
        return int(result.scalar_one() or 0)


async def _count_escalations(db_cfg: DatabaseConfig, since: datetime) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(func.count()).select_from(AiDecision).where(
                AiDecision.created_at >= since, AiDecision.decision_type == "escalation"
            )
        )
        return int(result.scalar_one() or 0)


async def _count_silent_bots(db_cfg: DatabaseConfig, cutoff: datetime) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(func.count()).select_from(BotRegistry).where(
                BotRegistry.is_active.is_(True),
                BotRegistry.last_report_at.is_(None),
                BotRegistry.created_at < cutoff,
            )
        )
        return int(result.scalar_one() or 0)


async def aggregate_daily(db_cfg: DatabaseConfig, tz: str = "Europe/Belgrade") -> dict:
    now = now_aware(tz)
    since = now - timedelta(hours=24)
    total_appointments = 0
    for bot_id, schema in await _active_child_bots(db_cfg):
        total_appointments += await _count_appointments_since(db_cfg, schema, since)
    return {
        "total_bots": await _count_bots(db_cfg),
        "total_appointments": total_appointments,
        "total_insights": await _count_insights(db_cfg, since),
        "total_escalations": await _count_escalations(db_cfg, since),
        "silent_bots": await _count_silent_bots(db_cfg, now - timedelta(hours=24)),
    }
```

Za `_count_appointments_since` (broj `confirmed` appointmenta u bot šemi od `since`):

```python
async def _count_appointments_since(
    db_cfg: DatabaseConfig, schema: str, since: datetime
) -> int:
    sm = get_sessionmaker(db_cfg)
    preparer = get_engine(db_cfg).dialect.identifier_preparer
    q = preparer.quote_schema(schema)
    async with sm() as session:
        result = await session.execute(
            sa_text(f"SELECT COUNT(*) FROM {q}.appointments WHERE status = 'confirmed' AND created_at >= :since").bindparams(since=since)
        )
        return int(result.scalar_one() or 0)
```

`aggregate_weekly` = isto sa `since = now - timedelta(days=7)`.

`aggregate_monthly(db_cfg, month: str | None = None)` — čita `MonthlyReport` tabelu:

```python
async def aggregate_monthly(
    db_cfg: DatabaseConfig, month: str | None = None
) -> dict:
    if month is None:
        month = now_aware().strftime("%Y-%m")
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        result = await session.execute(
            select(MonthlyReport).where(MonthlyReport.month == month)
        )
        rows = result.scalars().all()
    total_appointments = sum(r.total_appointments for r in rows)
    total_revenue = sum(r.total_revenue for r in rows)
    new_clients = sum(r.new_clients for r in rows)
    return {
        "month": month,
        "total_bots": len(rows),
        "total_appointments": total_appointments,
        "total_revenue": total_revenue,
        "new_clients": new_clients,
        "returning_clients": sum(r.returning_clients for r in rows),
    }
```

`save_supervisor_report`:

```python
async def save_supervisor_report(db_cfg: DatabaseConfig, report: SupervisorReport) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        session.add(report)
        await session.commit()
        return report.id
```

*Napomena:* `report.id` je dostupan jer `expire_on_commit=False` (vidi `get_sessionmaker` u `src/database.py`).

- [ ] **Step 4: Pokreni testove i potvrdi da prolaze**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_father_db.py -v --no-cov`
Expected: PASS (prilagodi mock-ove stvarnom broju DB poziva).

- [ ] **Step 5: Ruff + ceo suite**

Run: `.venv/bin/ruff check src/ tests/` i `.venv/bin/python -m pytest -q`
Expected: čisto + zeleni, coverage ≥ 90.

- [ ] **Step 6: Commit**

```bash
git add src/crews/father/db.py tests/unit/test_crews_father_db.py
git commit -m "feat: supervisor agregacije i save_supervisor_report"
```

---

## Task 5: Heurističke `build_*` funkcije u `rules.py`

**Files:**
- Modify: `src/crews/father/rules.py` (dodati `build_daily_items`, `build_weekly_trends`, `build_monthly_proposals`)
- Test: `tests/unit/test_crews_rules.py`

**Interfaces:**
- Consumes: agregacioni dict-ovi iz Task 4 (`total_bots`, `total_appointments`, `total_insights`, `total_escalations`, `silent_bots`, `month`, `total_revenue`, `new_clients`, `returning_clients`)
- Produces:
  - `build_daily_items(stats: dict) -> tuple[list[dict], list[dict]]` → `(items, critical)`; `items` su insight-like `{"action", "severity", "message"}`, `critical` su escalation-like
  - `build_weekly_trends(cur: dict, prev: dict) -> tuple[list[dict], list[dict]]` → trend poruke (pad/rast appointmenta)
  - `build_monthly_proposals(stats: dict) -> tuple[list[dict], list[dict]]` → strategija + predlozi

- [ ] **Step 1: Napiši failing test**

Dodaj u `tests/unit/test_crews_rules.py`:

```python
from src.crews.father.rules import (
    build_daily_items,
    build_monthly_proposals,
    build_weekly_trends,
)


def test_build_daily_items_healthy():
    items, critical = build_daily_items(
        {"total_bots": 1, "total_appointments": 5, "total_insights": 0,
         "total_escalations": 0, "silent_bots": 0}
    )
    assert critical == []
    assert len(items) >= 1
    assert "total_bots" in items[0]["message"] or "izveštaj" in items[0]["message"]


def test_build_daily_items_silent_bot_critical():
    items, critical = build_daily_items(
        {"total_bots": 2, "total_appointments": 0, "total_insights": 0,
         "total_escalations": 0, "silent_bots": 1}
    )
    assert len(critical) >= 1
    assert critical[0]["severity"] == "critical"


def test_build_weekly_trends_growth_and_decline():
    cur = {"total_appointments": 30}
    prev = {"total_appointments": 20}
    items, critical = build_weekly_trends(cur, prev)
    assert any("rast" in it["message"] for it in items)

    cur2 = {"total_appointments": 10}
    prev2 = {"total_appointments": 20}
    items2, critical2 = build_weekly_trends(cur2, prev2)
    assert len(critical2) >= 1


def test_build_monthly_proposals_empty_feature_requests():
    stats = {"month": "2026-08", "total_bots": 1, "total_appointments": 100,
             "total_revenue": 0.0, "new_clients": 5, "returning_clients": 3}
    items, critical = build_monthly_proposals(stats)
    assert isinstance(items, list)
    assert isinstance(critical, list)
```

- [ ] **Step 2: Pokreni test i potvrdi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_rules.py -v --no-cov`
Expected: FAIL (funkcije ne postoje).

- [ ] **Step 3: Implementiraj u `src/crews/father/rules.py`**

```python
def build_daily_items(stats: dict) -> tuple[list[dict], list[dict]]:
    items: list[dict] = []
    critical: list[dict] = []
    items.append(
        {
            "action": "info",
            "severity": "info",
            "message": f"Dnevni izveštaj: {stats.get('total_bots', 0)} botova, "
            f"{stats.get('total_appointments', 0)} termina.",
        }
    )
    if stats.get("total_escalations", 0) > 0:
        items.append(
            {
                "action": "alert",
                "severity": "warning",
                "message": f"{stats.get('total_escalations', 0)} eskalacija danas.",
            }
        )
    if stats.get("silent_bots", 0) > 0:
        critical.append(
            {
                "action": "escalate",
                "severity": "critical",
                "message": f"{stats.get('silent_bots', 0)} botova ne šalje izveštaje.",
            }
        )
    return items, critical


def build_weekly_trends(cur: dict, prev: dict) -> tuple[list[dict], list[dict]]:
    items: list[dict] = []
    critical: list[dict] = []
    cur_appt = cur.get("total_appointments", 0)
    prev_appt = prev.get("total_appointments", 0)
    if prev_appt > 0:
        delta = (cur_appt - prev_appt) / prev_appt
        if delta < -0.2:
            critical.append(
                {
                    "action": "escalate",
                    "severity": "critical",
                    "message": "Termini opali preko 20% u odnosu na prethodnu nedelju.",
                }
            )
        elif delta > 0.2:
            items.append(
                {
                    "action": "info",
                    "severity": "info",
                    "message": f"Rast termina od {int(delta * 100)}% u odnosu na prethodnu nedelju.",
                }
            )
    return items, critical


def build_monthly_proposals(stats: dict) -> tuple[list[dict], list[dict]]:
    items: list[dict] = []
    critical: list[dict] = []
    items.append(
        {
            "action": "info",
            "severity": "info",
            "message": f"Mesečni izveštaj za {stats.get('month', '')}: "
            f"{stats.get('total_appointments', 0)} termina, "
            f"{stats.get('new_clients', 0)} novih klijenata.",
        }
    )
    revenue = stats.get("total_revenue", 0.0)
    if revenue and revenue < 0:
        critical.append(
            {
                "action": "escalate",
                "severity": "critical",
                "message": "Prihod u minusu ovog meseca.",
            }
        )
    return items, critical
```

- [ ] **Step 4: Pokreni testove i potvrdi da prolaze**

Run: `.venv/bin/python -m pytest tests/unit/test_crews_rules.py -v --no-cov`
Expected: PASS.

- [ ] **Step 5: Ruff + suite**

Run: `.venv/bin/ruff check src/ tests/` i `.venv/bin/python -m pytest -q`
Expected: čisto + zeleni.

- [ ] **Step 6: Commit**

```bash
git add src/crews/father/rules.py tests/unit/test_crews_rules.py
git commit -m "feat: supervisor heurističke build_* funkcije"
```

---

## Task 6: `supervisor.py` — registar perioda + `supervisor_loop`

**Files:**
- Create: `src/crews/father/supervisor.py`
- Test: `tests/unit/test_supervisor.py`

**Interfaces:**
- Consumes: `father_ai_enabled()`, `aggregate_daily`, `aggregate_weekly`, `aggregate_monthly`, `save_supervisor_report`, `build_daily_items`, `build_weekly_trends`, `build_monthly_proposals`, `save_escalation`, `save_insight`, `EscalationRequest`, `MentorInsight`, `SupervisorReport` model
- Produces:
  - `SUPERVISOR_PERIODS: dict[str, dict]` — registar perioda
  - `supervisor_loop(app) -> None` — generička petlja, startuje se iz `src/bot/father.py`
  - `_run_period(db_cfg, period: str, stats: dict) -> None` — agregacija → rules → DB upis

- [ ] **Step 1: Napiši failing test**

Kreiraj `tests/unit/test_supervisor.py`:

```python
from datetime import datetime, timedelta, timezone

from src.crews.father.supervisor import SUPERVISOR_PERIODS


def test_supervisor_periods_registry():
    assert set(SUPERVISOR_PERIODS) == {"daily", "weekly", "monthly"}
    assert SUPERVISOR_PERIODS["daily"]["interval"] == 86400
    assert SUPERVISOR_PERIODS["weekly"]["interval"] == 604800
    assert SUPERVISOR_PERIODS["monthly"]["interval"] == 2592000
    assert all("aggregate" in spec and "rules" in spec for spec in SUPERVISOR_PERIODS.values())


@pytest.mark.asyncio
async def test_run_period_daily_writes_report():
    db_cfg = MagicMock(spec=DatabaseConfig)
    stats = {"total_bots": 1, "total_appointments": 3, "total_insights": 0,
             "total_escalations": 0, "silent_bots": 0}

    with (
        patch("src.crews.father.supervisor.aggregate_daily", AsyncMock(return_value=stats)),
        patch("src.crews.father.supervisor.build_daily_items", return_value=([], [])),
        patch("src.crews.father.supervisor.save_supervisor_report", AsyncMock(return_value=1)),
        patch("src.crews.father.supervisor.father_ai_enabled", return_value=False),
    ):
        await _run_period(db_cfg, "daily")

    from src.crews.father.supervisor import save_supervisor_report as ssr
    ssr.assert_awaited_once()
```

*Napomena:* prilagodi mock-ove realnom implementacijom `_run_period` (kako period mapira na aggregate/rules funkcije).

- [ ] **Step 2: Pokreni test i potvrdi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_supervisor.py -v --no-cov`
Expected: FAIL (modul ne postoji).

- [ ] **Step 3: Implementiraj `src/crews/father/supervisor.py`**

```python
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from src.config import DatabaseConfig
from src.crews.father.config import father_ai_enabled
from src.crews.father.db import (
    aggregate_daily,
    aggregate_monthly,
    aggregate_weekly,
    save_escalation,
    save_supervisor_report,
)
from src.crews.father.rules import (
    build_daily_items,
    build_monthly_proposals,
    build_weekly_trends,
)
from src.crews.models import EscalationRequest
from src.models.father import SupervisorReport

logger = logging.getLogger(__name__)

SUPERVISOR_BOT_ID = "supervisor"
SUPERVISOR_CHECK_INTERVAL = 3600

SUPERVISOR_PERIODS = {
    "daily": {
        "interval": 86400,
        "aggregate": aggregate_daily,
        "rules": build_daily_items,
    },
    "weekly": {
        "interval": 604800,
        "aggregate": aggregate_weekly,
        "rules": build_weekly_trends,
    },
    "monthly": {
        "interval": 2592000,
        "aggregate": aggregate_monthly,
        "rules": build_monthly_proposals,
    },
}


async def _run_period(db_cfg: DatabaseConfig, period: str) -> None:
    spec = SUPERVISOR_PERIODS[period]
    stats = await spec["aggregate"](db_cfg)
    items, critical = spec["rules"](stats)
    for crit in critical:
        req = EscalationRequest(
            source_bot_id=SUPERVISOR_BOT_ID,
            reason=crit["message"],
            severity=crit.get("severity", "warning"),
            details={"period": period},
        )
        await save_escalation(db_cfg, req)
    for item in items:
        insight = MentorInsight(
            action=item.get("action", "info"),
            message=item["message"],
            severity=item.get("severity", "info"),
        )
        await save_insight(db_cfg, SUPERVISOR_BOT_ID, insight)
    period_start = _period_start(period)
    report = SupervisorReport(
        period=period,
        period_start=period_start,
        period_end=period_start + timedelta(seconds=SUPERVISOR_PERIODS[period]["interval"]),
        total_bots=stats.get("total_bots", 0),
        total_appointments=stats.get("total_appointments", 0),
        total_insights=stats.get("total_insights", 0),
        total_escalations=stats.get("total_escalations", 0),
        silent_bots=stats.get("silent_bots", 0),
        summary=_build_summary(period, stats),
        details_json=json.dumps(stats, default=str),
    )
    await save_supervisor_report(db_cfg, report)
    if father_ai_enabled():
        await _run_crew(db_cfg, period, stats)


async def _run_crew(db_cfg: DatabaseConfig, period: str, stats: dict) -> None:
    try:
        from src.crews.father.crew_supervisor import run_supervisor_crew

        await run_supervisor_crew(db_cfg, period, stats)
    except Exception:
        logger.exception("Crew supervisor failed for period %s", period)
```

Helper funkcije:

```python
def _period_start(period: str) -> datetime:
    now = datetime.now(timezone.utc)
    interval = SUPERVISOR_PERIODS[period]["interval"]
    return now - timedelta(seconds=interval)


def _build_summary(period: str, stats: dict) -> str:
    return f"{period} izveštaj: {stats.get('total_bots', 0)} botova, {stats.get('total_appointments', 0)} termina."
```

`supervisor_loop` (generička petlja — startuje se iz father.py):

```python
async def supervisor_loop(app) -> None:
    last_run: dict[str, datetime] = {}
    while True:
        try:
            await asyncio.sleep(SUPERVISOR_CHECK_INTERVAL)
            db_cfg = app.get("db_cfg")
            if not db_cfg:
                continue
            now = datetime.now(timezone.utc)
            for period, spec in SUPERVISOR_PERIODS.items():
                last = last_run.get(period)
                if last is None or now - last >= timedelta(seconds=spec["interval"]):
                    await _run_period(db_cfg, period)
                    last_run[period] = now
        except asyncio.CancelledError:
            break
        except Exception:
            logger.exception("Supervisor loop error")
```

- [ ] **Step 4: Pokreni testove i potvrdi da prolaze**

Run: `.venv/bin/python -m pytest tests/unit/test_supervisor.py -v --no-cov`
Expected: PASS.

- [ ] **Step 5: Ruff + suite**

Run: `.venv/bin/ruff check src/ tests/` i `.venv/bin/python -m pytest -q`
Expected: čisto + zeleni, coverage ≥ 90.

- [ ] **Step 6: Commit**

```bash
git add src/crews/father/supervisor.py tests/unit/test_supervisor.py
git commit -m "feat: supervisor loop sa registrom perioda"
```

---

## Task 7: `crew_supervisor.py` — CrewAI putanja (gated)

**Files:**
- Create: `src/crews/father/crew_supervisor.py`
- Test: `tests/unit/test_crew_supervisor.py`

**Context:** Ova putanja se pokreće samo kada je `FATHER_AI_ENABLED=true` (default false → heuristika). Ako je Task 2 završen na Plan B (AsyncGroq), koristi `AsyncGroq` umesto CrewAI (isti interfejs `run_supervisor_crew`). Import CrewAI je lazy (unutar funkcije) da modul radi i bez instalacije.

**Interfaces:**
- Produces:
  - `run_supervisor_crew(db_cfg, period: str, stats: dict) -> dict` — izlaz u `AiDecision` formatu (`decision_type`, `summary`, `details`, `risk_level`)

- [ ] **Step 1: Napiši failing test**

```python
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.crews.father.crew_supervisor import run_supervisor_crew


@pytest.mark.asyncio
async def test_run_supervisor_crew_returns_decision():
    db_cfg = MagicMock(spec=DatabaseConfig)
    stats = {"total_bots": 1, "total_appointments": 3}

    with (
        patch("src.crews.father.crew_supervisor.save_decision", AsyncMock(return_value=1)),
        patch("src.crews.father.crew_supervisor._crew_decision", AsyncMock(return_value={
            "summary": "sve ok",
            "risk_level": "info",
        })),
    ):
        result = await run_supervisor_crew(db_cfg, "daily", stats)

    assert result["summary"] == "sve ok"
    assert result["risk_level"] == "info"
```

- [ ] **Step 2: Pokreni test i potvrdi da pada**

Run: `.venv/bin/python -m pytest tests/unit/test_crew_supervisor.py -v --no-cov`
Expected: FAIL (modul ne postoji).

- [ ] **Step 3: Implementiraj `src/crews/father/crew_supervisor.py`**

Plan A (CrewAI — struktura za 0.11.2):

```python
from __future__ import annotations

import logging

from src.config import DatabaseConfig
from src.crews.father.db import save_decision

logger = logging.getLogger(__name__)


async def run_supervisor_crew(
    db_cfg: DatabaseConfig, period: str, stats: dict
) -> dict:
    decision = await _crew_decision(db_cfg, period, stats)
    decision_id = await save_decision(db_cfg, {**decision, "decision_type": f"supervisor_{period}"})
    decision["id"] = decision_id
    return decision


async def _crew_decision(
    db_cfg: DatabaseConfig, period: str, stats: dict
) -> dict:
    try:
        from crewai import Agent, Crew, Task

        strategist = Agent(
            role="Strateg",
            goal="Analiziraj agregirane podatke sistema i predloži akcije",
            backstory="Sistemski strateg koji sagledava celo okruženje botova.",
            allow_delegation=False,
        )
        safety = Agent(
            role="Safety Gate",
            goal="Proveri da predlozi ne nose rizik",
            backstory="Sigurnosni revizor koji blokira rizične predloge.",
            allow_delegation=False,
        )
        analysis = Task(
            description=f"Analiziraj period '{period}' sa podacima: {stats}",
            expected_output="Kratak sažetak i rizik (info/warning/critical)",
            agent=strategist,
        )
        review = Task(
            description="Proveri predlog na rizik i vrati finalnu odluku",
            expected_output="Odluka: odobreno ili odbijeno",
            agent=safety,
        )
        crew = Crew(agents=[strategist, safety], tasks=[analysis, review], verbose=False)
        result = crew.kickoff()
        return {
            "summary": str(result) or "Supervisor analiza bez konkretnog izveštaja",
            "risk_level": "info",
            "details": {"period": period, "source": "crewai"},
            "solution": {},
        }
    except Exception as exc:
        logger.exception("CrewAI execution failed for %s: %s", period, exc)
        return {
            "summary": f"CrewAI analiza nije uspela: {exc}",
            "risk_level": "warning",
            "details": {"period": period, "source": "crewai", "error": str(exc)},
            "solution": {},
        }
```

Plan B (AsyncGroq — ako Task 2 padne): zameni `_crew_decision` telo pozivom `chat_completion` iz `src/father/groq_client.py` sa promptom koji opisuje period+stats, bez CrewAI importa.

- [ ] **Step 4: Pokreni testove i potvrdi da prolaze**

Run: `.venv/bin/python -m pytest tests/unit/test_crew_supervisor.py -v --no-cov`
Expected: PASS (mock-ovano, bez stvarnih Groq/CrewAI poziva).

- [ ] **Step 5: Ruff + suite**

Run: `.venv/bin/ruff check src/ tests/` i `.venv/bin/python -m pytest -q`
Expected: čisto + zeleni.

- [ ] **Step 6: Commit**

```bash
git add src/crews/father/crew_supervisor.py tests/unit/test_crew_supervisor.py
git commit -m "feat: crew supervisor (gated FATHER_AI_ENABLED)"
```

---

## Task 8: Wire u `src/bot/father.py` + uklanjanje starog supervisor_crew

**Files:**
- Modify: `src/bot/father.py` (`_start_background_tasks`: zameni `_supervisor_loop` → `supervisor_loop`)
- Delete: `src/father/supervisor_crew.py`
- Test: postojeći `tests/unit/test_father.py` (ili gde se testira `_start_background_tasks`)

**Context:** Stari `_supervisor_loop` (src/bot/father.py:198-216) poziva Groq bezuslovno svakih 24h. Zamenjuje se novim `supervisor_loop` (heuristika + gated CrewAI). Stari `_crew_loop` (father.py:158-195, Groq svakih ~60s) NIJE deo ovog plana — ostaje (backlog B2, izvan opsega).

- [ ] **Step 1: Izmeni `_start_background_tasks`**

```python
from src.crews.father.supervisor import supervisor_loop

# u _start_background_tasks:
tasks.append(asyncio.create_task(supervisor_loop(app)))
```

Ukloni red `tasks.append(asyncio.create_task(_supervisor_loop(app)))` i stari `_supervisor_loop` definiciju.

- [ ] **Step 2: Ukloni `src/father/supervisor_crew.py`**

```bash
rm src/father/supervisor_crew.py
```

Proveri da niko drugi ne importuje `src.father.supervisor_crew` (grep). Ako ga `src/bot/father.py` importuje — ukloni import.

- [ ] **Step 3: Ažuriraj/potvrdi testove**

Run: `.venv/bin/python -m pytest -q`
Expected: zeleni. Ako `_start_background_tasks` test postoji, ažuriraj da očekuje `supervisor_loop` umesto `_supervisor_loop`.

- [ ] **Step 4: Ruff + kućni red**

Run: `.venv/bin/ruff check src/ tests/` i `bash scripts/check_house_rules.sh`
Expected: čisto + bez regresije.

- [ ] **Step 5: Commit**

```bash
git rm src/father/supervisor_crew.py
git add src/bot/father.py
git commit -m "feat: father koristi novi supervisor_loop; uklonjen stari supervisor_crew"
```

---

## Task 9: Restart botova na 3.12 + verifikacija (traži potvrdu vlasnika)

**Files:**
- Ops: restart godfather → father → child
- Modify: `docs/superpowers/backlog.md` (status)

**Context:** Botovi trenutno rade na 3.14 venv-u. Posle zamene `.venv` (Task 1) i svih supervisor izmena, restartuju se na novi 3.12 venv. Restart = odluka vlasnika (AGENTS.md).

- [ ] **Step 1: Pitaj vlasnika za potvrdu restarta**

Prikaži kratak plan: koja 3 procesa se restartuju, redosled, očekivano trajanje pauze.

- [ ] **Step 2: Restart godfather**

```bash
kill <godfather_pid> && sleep 2 && cd /home/dju/ai-workspace/development/moj_bot_sistem && set -a && source .env && set +a && setsid nohup .venv/bin/python -m src.bot.godfather >> /tmp/bot_godfather.log 2>&1 < /dev/null & disown
```

- [ ] **Step 3: Restart father**

Ista komanda sa `src.bot.father` i `/tmp/bot_father.log`.

- [ ] **Step 4: Restart child**

Ista komanda sa `src.bot.child` i `/tmp/bot_child.log`.

- [ ] **Step 5: Verifikuj health**

```bash
curl -s localhost:8002/health && curl -s localhost:8001/health
```

Expected: `{"status": "ok"}` za oba. Child: `tail /tmp/bot_child.log` pokazuje `Event flush loop task started`.

- [ ] **Step 6: Verifikuj da je father na 3.12 i da nema Groq poziva iz supervisor-a**

```bash
grep -E "Python 3\.1[24]|supervisor_loop|Crew supervisor" /tmp/bot_father.log | tail
```

Napomena: stari `_crew_loop` (Groq svakih ~60s) i dalje radi — to NIJE bug iz ovog plana. Provera je da se novi `supervisor_loop` pokrenuo (log ili odsustvo error-a vezanih za supervisor).

- [ ] **Step 7: Ažuriraj backlog**

U `docs/superpowers/backlog.md`:

```markdown
- **Status:** Sistem migriran na Python 3.12. Supervisor (dnevno/nedeljno/mesečno) aktivan, LLM putanja rezervisana iza `FATHER_AI_ENABLED`. Stari father `_crew_loop` (Groq) i dalje radi — čeka odluku vlasnika (backlog B2).
```

- [ ] **Step 8: Commit**

```bash
git add docs/superpowers/backlog.md
git commit -m "docs: python 3.12 migracija i supervisor status u backlogu"
```

---

## Task 10: Docs i zatvaranje B3

**Files:**
- Modify: `docs/superpowers/backlog.md` (B3 status: restart izvršen)
- Modify: `docs/superpowers/plans/2026-08-07-b3-report-otpornost.md` (ako je potrebno)

- [ ] **Step 1: Zatvori B3 u backlogu**

Označi B3 kao završen (Tasks 1-2 merged, Task 3 restart izvršen). Dodaj napomenu da je father-Groq `_crew_loop` prenet na backlog B2.

- [ ] **Step 2: Ažuriraj B2 sa trenutnim statusom**

```markdown
- **Status:** LLM rezervisan preko `FATHER_AI_ENABLED` (default `false`). Stari `_crew_loop` u `src/bot/father.py` i dalje poziva Groq svakih ~60s bezuslovno — treba ga ugasiti ili prebaciti na flag. Čeka odluku vlasnika o Groq tier-u/modelu.
```

- [ ] **Step 3: Commit**

```bash
git add docs/superpowers/backlog.md
git commit -m "docs: B3 zatvoren, B2 status azuriran"
```

---

## Self-Review

**1. Spec coverage (design 2026-08-08-python-3-12-migracija-i-supervisor-design.md):**
- Migracija na 3.12 + zamena venv → Task 1 ✅
- CrewAI kao opcionalna dep + Gate/Plan B → Task 2 ✅
- `supervisor_reports` tabela → Task 3 ✅
- Agregacije + `save_supervisor_report` → Task 4 ✅
- Heurističke `build_*` funkcije → Task 5 ✅
- `SUPERVISOR_PERIODS` registar + `supervisor_loop` → Task 6 ✅
- CrewAI putanja gated → Task 7 ✅
- `_start_background_tasks` zamena + brisanje `supervisor_crew.py` → Task 8 ✅
- Restart botova na 3.12 → Task 9 ✅
- Backlog/B3 zatvaranje → Task 10 ✅

**2. Placeholder scan:** Nema TBD/TODO. SQL/mock-ovi u Task 4 zavise od stvarnog broja DB poziva — prilagoditi pri implementaciji (deo normalnog TDD podešavanja). `_run_period` u Task 6 tretira weekly/monthly razlike kroz registar — pri implementaciji potvrditi da `aggregate_weekly`/`aggregate_monthly` vraćaju `total_bots` itd. u istom obliku (konzistentnost ključeva).

**3. Type consistency:** `SupervisorReport` model se koristi u Task 4 (`save_supervisor_report`) i Task 6 (`_run_period`). `build_*` funkcije vraćaju `tuple[list[dict], list[dict]]` — konzistentno u Task 5 i 6. `save_escalation` prima `EscalationRequest` (Task 6) — postojeći interfejs. `run_supervisor_crew` izlaz ide u `save_decision` (Task 7) — postojeći interfejs.
