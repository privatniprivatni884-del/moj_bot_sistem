from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.database import drop_recurring_rule_appointment_id
from src.models.child import Base


class TestDropRecurringRuleAppointmentId:
    async def test_sqlite_is_noop(self, tmp_db_path):
        from sqlalchemy.ext.asyncio import create_async_engine

        engine = create_async_engine(tmp_db_path)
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

    @pytest.mark.parametrize(
        ("exists", "expect_drop"),
        [(1, True), (None, False)],
    )
    async def test_pg_branch_with_mocked_conn(self, exists, expect_drop):
        executed: list[str] = []
        queried: list[str] = []

        class FakeDialect:
            name = "postgresql"

            class _Preparer:
                def quote_schema(self, schema: str) -> str:
                    return schema

            identifier_preparer = _Preparer()

        class FakeConn:
            dialect = FakeDialect()

            class _Preparer:
                def quote_schema(self, schema: str) -> str:
                    return schema

            identifier_preparer = _Preparer()

            def __init__(self, scalar_value):
                self._scalar_value = scalar_value

            async def execute(self, stmt):
                executed.append(str(stmt))

            async def scalar(self, *args, **kwargs):
                queried.append(args)
                return self._scalar_value

        conn = FakeConn(exists)
        await drop_recurring_rule_appointment_id(conn, "test_schema")
        assert len(queried) == 2
        if expect_drop:
            assert any("DROP CONSTRAINT" in q for q in executed)
            assert any("DROP COLUMN" in q for q in executed)
        else:
            assert executed == []


class TestChildStartupCallsDrop:
    async def test_setup_db_invokes_drop(self):
        from src.bot.child import startup
        from src.bot.child.startup import _setup_db

        calls: list[str] = []

        async def fake_drop(conn, schema):
            calls.append(schema)

        cfg = MagicMock()
        cfg.database.db_schema = "public"

        mock_conn = AsyncMock()
        mock_conn.run_sync = AsyncMock()
        mock_conn.scalar = AsyncMock(return_value=1)
        mock_conn.execute = AsyncMock()
        mock_engine = MagicMock()
        mock_engine.begin.return_value.__aenter__.return_value = mock_conn
        mock_engine.begin.return_value.__aexit__ = AsyncMock()

        mock_sm = MagicMock()
        with (
            patch("src.database.get_engine", return_value=mock_engine),
            patch("src.database.init_schema", AsyncMock()),
            patch("src.bot.child.get_sessionmaker", return_value=mock_sm),
            patch.object(startup, "drop_recurring_rule_appointment_id", fake_drop),
        ):
            sm = await _setup_db(cfg)

        assert sm is mock_sm
        assert calls == ["public"]
