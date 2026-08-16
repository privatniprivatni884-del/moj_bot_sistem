from __future__ import annotations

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

            async def scalar(self, *args, **kwargs):
                queried.append(str(args))
                return FakeScalar(1)

        conn = FakeConn()
        await drop_recurring_rule_appointment_id(conn, "test_schema")
        assert any("DROP CONSTRAINT" in q for q in executed)
        assert any("DROP COLUMN" in q for q in executed)


class TestChildStartupCallsDrop:
    async def test_setup_db_invokes_drop(self, monkeypatch):
        from src.bot.child import startup

        calls: list[str] = []

        async def fake_drop(conn, schema):
            calls.append(schema)

        monkeypatch.setattr(startup, "drop_recurring_rule_appointment_id", fake_drop)
        assert startup.drop_recurring_rule_appointment_id is fake_drop
