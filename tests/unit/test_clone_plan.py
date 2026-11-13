from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date, time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.config import DatabaseConfig
from src.models.base import Base
from src.models.child import (
    Appointment,
    Employee,
    EmployeeService,  # noqa: F401 - drži jaku referencu za SQLAlchemy registry
    Owner,
    RecurringRule,
    Service,
)

_DUMMY_CFG = DatabaseConfig(
    host="127.0.0.1",
    port=5432,
    user="bot",
    password="",
    database="test",
    db_schema="public",
)


def _child_tables():
    names = {
        "owners",
        "services",
        "employees",
        "recurring_rules",
        "appointments",
    }
    return [t for n, t in Base.metadata.tables.items() if n in names]


class _Rows:
    def __init__(self, names):
        self._names = names

    def all(self):
        return [(n,) for n in self._names]


def _rows(names):
    return _Rows(names)


@pytest_asyncio.fixture
async def clone_plan_session():
    engine = create_async_engine("sqlite+aiosqlite://", echo=False)
    async with engine.begin() as conn:
        for table in _child_tables():
            await conn.run_sync(table.create)
    sm = async_sessionmaker(engine, expire_on_commit=False)

    @asynccontextmanager
    async def _cm(db_cfg, bot_id):
        async with sm() as session:
            yield session

    yield _cm, engine
    await engine.dispose()


class TestEnsureSchema:
    async def test_creates_schema_and_tables(self, clone_plan_session):
        from src.services.clone_plan import ensure_schema

        cm_func, engine = clone_plan_session
        with patch("src.services.clone_plan.child_session", new=cm_func), \
             patch("src.services.clone_plan.get_engine", return_value=engine), \
             patch("src.services.clone_plan.init_schema", new=AsyncMock()):
            await ensure_schema(_DUMMY_CFG, "test-bot")
            await ensure_schema(_DUMMY_CFG, "test-bot")

        async with cm_func(_DUMMY_CFG, "test_bot") as session:
            from sqlalchemy import text
            result = await session.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='owners'"))
            assert result.scalar_one_or_none() is not None

    async def test_bot_id_dash_becomes_underscore(self, clone_plan_session):
        from src.services.clone_plan import ensure_schema

        cm_func, engine = clone_plan_session
        with patch("src.services.clone_plan.child_session", new=cm_func), \
             patch("src.services.clone_plan.get_engine", return_value=engine), \
             patch("src.services.clone_plan.init_schema", new=AsyncMock()):
            await ensure_schema(_DUMMY_CFG, "frizer-e276ed25")

        async with cm_func(_DUMMY_CFG, "frizer_e276ed25") as session:
            from sqlalchemy import text
            result = await session.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='owners'"))
            assert result.scalar_one_or_none() is not None


class _Rows:
    def __init__(self, names):
        self._names = names

    def all(self):
        return [(n,) for n in self._names]


def _rows(names):
    return _Rows(names)


class TestReadColumns:
    async def test_returns_column_list_per_table(self, clone_plan_session):
        from src.services.clone_plan import read_columns

        cm_func, _ = clone_plan_session
        with patch("src.services.clone_plan.child_session") as mock_cm:
            session = AsyncMock()
            mock_cm.return_value.__aenter__ = AsyncMock(return_value=session)
            mock_cm.return_value.__aexit__ = AsyncMock(return_value=False)

            class _TableRows:
                def __init__(self, rows):
                    self.rows = rows

                def all(self):
                    return self.rows

            async def execute_mock(*args, **kwargs):
                return _TableRows([
                    ("appointments", "id"),
                    ("appointments", "owner_id"),
                    ("appointments", "payment_status"),
                    ("client_history", "id"),
                    ("client_history", "owner_id"),
                ])
            session.execute = execute_mock

            cols = await read_columns(MagicMock(), "frizer_e276ed25")

        assert cols["appointments"] == ["id", "owner_id", "payment_status"]
        assert cols["client_history"] == ["id", "owner_id"]


class TestCompareParity:
    def test_identical_sets_pass_even_if_order_differs(self):
        from src.services.clone_plan import compare_parity

        parity = compare_parity(
            {"owners": ["id", "telegram_id", "name"]},
            {"owners": ["name", "telegram_id", "id"]},
        )
        assert parity["ok"] is True
        assert parity["mismatch"] == {}

    def test_target_missing_column_blocks(self):
        from src.services.clone_plan import compare_parity

        parity = compare_parity(
            {"owners": ["id", "is_worker", "onboarding_complete"]},
            {"owners": ["id"]},
        )
        assert parity["ok"] is False
        assert parity["mismatch"]["owners"]["missing_in_target"] == [
            "is_worker",
            "onboarding_complete",
        ]

    def test_target_extra_column_is_warning_not_block(self):
        from src.services.clone_plan import compare_parity

        parity = compare_parity(
            {"owners": ["id"]},
            {"owners": ["id", "is_worker"]},
        )
        assert parity["ok"] is True
        assert parity["mismatch"]["owners"]["extra_in_target"] == ["is_worker"]

    def test_missing_table_in_target_blocks(self):
        from src.services.clone_plan import compare_parity

        parity = compare_parity({"appointments": ["id"]}, {})
        assert parity["ok"] is False
        assert "appointments" in parity["mismatch"]

    def test_missing_table_in_source_is_skipped(self):
        from src.services.clone_plan import compare_parity

        parity = compare_parity({}, {"appointments": ["id"]})
        assert parity["ok"] is True
        assert "appointments" in parity["skipped"]


class TestPlanClone:
    async def test_counts_rows_per_table(self):
        from src.services.clone_plan import CLONE_TABLES, plan_clone

        source_cols = {"appointments": ["id"], "client_history": ["id"]}
        target_cols = {"appointments": ["id"], "client_history": ["id"]}

        async def fake_cols(db_cfg, bot_id):
            return source_cols if bot_id == "src-bot" else target_cols

        counts = {table: (27 if table == "appointments" else 5 if table == "client_history" else 0) for table in CLONE_TABLES}
        with (
            patch("src.services.clone_plan.read_columns", new=fake_cols),
            patch(
                "src.services.clone_plan.count_rows",
                new=AsyncMock(return_value=counts),
            ),
            patch("src.services.clone_plan.read_source_profile", new=AsyncMock(return_value=None)),
        ):
            plan = await plan_clone(MagicMock(), "src-bot", "dst-bot")

        assert plan["operational"]["appointments"] == 27
        assert plan["operational"]["client_history"] == 5
        assert plan["structure_parity"]["ok"] is True

    async def test_never_writes(self):
        from src.services.clone_plan import plan_clone

        source_cols = {"appointments": ["id"]}

        async def fake_cols(db_cfg, bot_id):
            return source_cols

        session = AsyncMock()
        cm = MagicMock()
        cm.return_value.__aenter__ = AsyncMock(return_value=session)
        cm.return_value.__aexit__ = AsyncMock(return_value=False)

        with (
            patch("src.services.clone_plan.read_columns", new=fake_cols),
            patch("src.services.clone_plan.child_session", new=cm),
            patch("src.services.clone_plan.count_rows", new=AsyncMock(return_value={})),
            patch("src.services.clone_plan.read_source_profile", new=AsyncMock(return_value=None)),
        ):
            await plan_clone(MagicMock(), "src-bot", "dst-bot")

        session.commit.assert_not_awaited()
        for call in session.execute.await_args_list:
            assert "INSERT" not in str(call).upper()
            assert "UPDATE" not in str(call).upper()
            assert "DELETE" not in str(call).upper()


class TestReadSourceProfile:
    async def test_returns_none_without_source(self, clone_plan_session):
        from src.services.clone_plan import read_source_profile

        cm_func, _ = clone_plan_session
        with patch("src.services.clone_plan.child_session", new=cm_func):
            result = await read_source_profile(_DUMMY_CFG, None)
            assert result is None

    async def test_returns_none_for_invalid_bot_id(self, clone_plan_session):
        from src.services.clone_plan import read_source_profile

        cm_func, _ = clone_plan_session
        with patch("src.services.clone_plan.child_session", new=cm_func):
            result = await read_source_profile(_DUMMY_CFG, "../etc/passwd")
            assert result is None

    async def test_builds_pairs_for_owner_services_and_employees(self, clone_plan_session):
        from src.services.clone_plan import read_source_profile

        cm_func, _ = clone_plan_session

        async with cm_func(_DUMMY_CFG, "source-bot") as session:
            owner = Owner(telegram_id=7, name="Vlasnik")
            session.add(owner)
            await session.flush()

            svc1 = Service(owner_id=owner.id, name="Friziranje", description="friziranje", duration_minutes=30, price=30.0)
            svc2 = Service(owner_id=owner.id, name="Bojanje", description="bojanje", duration_minutes=60, price=60.0)
            session.add_all([svc1, svc2])
            await session.flush()

            emp1 = Employee(owner_id=owner.id, name="Ana", phone="111", telegram_id=222)
            emp2 = Employee(owner_id=owner.id, name="Marko", phone="222", telegram_id=333)
            session.add_all([emp1, emp2])
            await session.flush()

            rule1 = RecurringRule(frequency="weekly", day_of_week=1, end_date=date(2030, 12, 31), is_active=True)
            session.add(rule1)
            await session.flush()

            appt = Appointment(
                owner_id=owner.id,
                service_id=svc1.id,
                employee_id=emp1.id,
                client_telegram_id=12345,
                client_name="Test Klijent",
                client_phone="",
                appointment_date=date(2025, 1, 15),
                start_time=time(10, 0),
                end_time=time(10, 30),
                status="confirmed",
                cancellation_code="CANCEL123",
                location="",
                notes="",
                recurring_rule_id=rule1.id,
            )
            session.add(appt)

            await session.commit()

        with patch("src.services.clone_plan.child_session", new=cm_func):
            result = await read_source_profile(_DUMMY_CFG, "source-bot")

        assert result is not None
        assert result["owner_id"] == owner.id
        assert result["owner_name"] == "Vlasnik"
        assert len(result["services"]) == 2
        assert [(s.source_id, s.name) for s in result["services"]] == [
            (svc1.id, "Friziranje"),
            (svc2.id, "Bojanje"),
        ]
        assert [(e["source_id"], e["name"]) for e in result["employees"]] == [
            (emp1.id, "Ana"),
            (emp2.id, "Marko"),
        ]
        assert result["recurring_rule_ids"] == [(str(rule1.id), rule1.id)]

    async def test_skips_recurring_rules_without_appointments(self, clone_plan_session):
        from src.services.clone_plan import read_source_profile

        cm_func, _ = clone_plan_session

        async with cm_func(_DUMMY_CFG, "source-bot2") as session:
            owner = Owner(telegram_id=8, name="Vlasnik2")
            session.add(owner)
            await session.flush()

            rule1 = RecurringRule(frequency="weekly", day_of_week=1, end_date=date(2030, 12, 31), is_active=True)
            session.add(rule1)
            await session.commit()

        with patch("src.services.clone_plan.child_session", new=cm_func):
            result = await read_source_profile(_DUMMY_CFG, "source-bot2")

        assert result is not None
        assert result["recurring_rule_ids"] == []


_DUMMY_CFG = DatabaseConfig(
    host="127.0.0.1",
    port=5432,
    user="bot",
    password="",
    database="test",
    db_schema="public",
)


def _child_tables():
    names = {
        "owners",
        "services",
        "employees",
        "recurring_rules",
        "appointments",
    }
    return [t for n, t in Base.metadata.tables.items() if n in names]


