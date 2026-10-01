from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from scripts.cleanup_orphan_schemas import (
    RegistryUnavailableError,
    _is_valid_ident,
    classify_orphans,
    count_rows,
    discover_orphan_schemas,
    drop_schemas,
    get_registered_bot_ids,
    list_schemas,
    main,
)


async def _fake_registry(*args, **kwargs):
    return {"frizer_e276ed25", "zubar_00001111"}


def _fake_counts(counts):
    async def _count(url, schema):
        return counts[schema]

    return _count


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _FakeConn:
    def __init__(self, result):
        self._result = result

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, *args, **kwargs):
        return _FakeResult(self._result)


class _FakeEngine:
    def __init__(self, result):
        self._conn = _FakeConn(result)

    def connect(self):
        return self._conn

    async def dispose(self):
        pass


@pytest.mark.asyncio
async def test_discover_orphan_schemas():
    schemas = ["father", "godfather", "public", "pg_catalog", "config",
               "frizer_e276ed25", "zubar_00001111", "star_palac_abcd"]
    with patch(
        "scripts.cleanup_orphan_schemas.list_schemas", new=AsyncMock(return_value=schemas)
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
    with patch(
        "scripts.cleanup_orphan_schemas.list_schemas", new=AsyncMock(return_value=schemas)
    ), patch(
        "scripts.cleanup_orphan_schemas.get_registered_bot_ids", new=AsyncMock(return_value=set())
    ):
        orphans = await discover_orphan_schemas("postgresql+asyncpg://x")
    assert "frizer_e276ed25" in orphans


@pytest.mark.asyncio
async def test_unavailable_registry_raises():
    schemas = ["frizer_e276ed25"]
    with patch(
        "scripts.cleanup_orphan_schemas.list_schemas", new=AsyncMock(return_value=schemas)
    ), patch(
        "scripts.cleanup_orphan_schemas.get_registered_bot_ids", new=AsyncMock(return_value=None)
    ):
        with pytest.raises(RegistryUnavailableError):
            await discover_orphan_schemas("postgresql+asyncpg://x")


@pytest.mark.asyncio
async def test_main_aborts_when_registry_unavailable():
    with patch(
        "scripts.cleanup_orphan_schemas.discover_orphan_schemas",
        new=AsyncMock(side_effect=RegistryUnavailableError("nije dostupan")),
    ), patch(
        "scripts.cleanup_orphan_schemas.drop_schemas", new=AsyncMock()
    ) as drop_mock:
        code = await main(["--execute", "--db-url", "postgresql+asyncpg://x"])
    assert code == 2
    drop_mock.assert_not_awaited()


@pytest.mark.asyncio
async def test_registered_bot_ids_normalize_dash_to_underscore():
    fake_engine = _FakeEngine([("frizer-e276ed25",), ("zubar-00001111",)])
    with patch(
        "scripts.cleanup_orphan_schemas.create_async_engine",
        return_value=fake_engine,
    ):
        registered = await get_registered_bot_ids("postgresql+asyncpg://x")
    assert registered == {"frizer_e276ed25", "zubar_00001111"}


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
        counts = {"a": 0, "b": 0, "c": 5, "d": 0}
        removable, refused = classify_orphans(orphans, counts, set())
        assert removable == ["a", "b", "d"]
        assert refused == [("c", 5)]


class TestIsValidIdent:
    @pytest.mark.parametrize("value", ["child", "frizer_e276ed25", "father1"])
    def test_accepts_legit_identifiers(self, value):
        assert _is_valid_ident(value) is True

    @pytest.mark.parametrize(
        "value", ["", 'a"b', "a;b", "a-b", "a b", 'x"; DROP TABLE y; --']
    )
    def test_rejects_unsafe_identifiers(self, value):
        assert _is_valid_ident(value) is False


class _TableNameResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows


class _TableNameConn(_FakeConn):
    async def execute(self, stmt, params=None):
        if "information_schema.tables" in str(stmt):
            return _TableNameResult(["order items"])
        raise AssertionError("brojanje redova ne sme da se izvrsi za nevalidno ime tabele")


class TestCountRowsRejectsUnsafeTable:
    async def test_rejects_table_name_with_space(self):
        engine = _FakeEngine([])
        engine._conn = _TableNameConn([])
        with patch(
            "scripts.cleanup_orphan_schemas.create_async_engine", return_value=engine
        ):
            with pytest.raises(ValueError, match="nebezbedan naziv tabele"):
                await count_rows("postgresql+asyncpg://x/y", "shema")


class TestCountRowsRejectsUnsafeSchema:
    async def test_rejects_quoted_schema_name(self):
        with pytest.raises(ValueError, match="nebezbedan naziv"):
            await count_rows("postgresql+asyncpg://x/y", 'a"; DROP TABLE z; --')


class _CountingResult:
    def __init__(self, *, tables=None, count=None):
        self._tables = tables
        self._count = count

    def scalars(self):
        return self

    def all(self):
        return self._tables

    def scalar_one(self):
        return self._count


class _CountingConn:
    def __init__(self, tables, counts):
        self._tables = tables
        self._counts = iter(counts)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, stmt, params=None):
        if "information_schema.tables" in str(stmt):
            return _CountingResult(tables=self._tables)
        return _CountingResult(count=next(self._counts))


class TestCountRowsHappyPath:
    async def test_sums_counts_across_tables(self):
        engine = _FakeEngine([])
        engine._conn = _CountingConn(["a", "b", "c"], [0, 5, 3])
        with patch(
            "scripts.cleanup_orphan_schemas.create_async_engine", return_value=engine
        ):
            total = await count_rows("postgresql+asyncpg://x/y", "shema")
        assert total == 8

    async def test_zero_tables_returns_zero(self):
        engine = _FakeEngine([])
        engine._conn = _CountingConn([], [])
        with patch(
            "scripts.cleanup_orphan_schemas.create_async_engine", return_value=engine
        ):
            assert await count_rows("postgresql+asyncpg://x/y", "shema") == 0


class _RowsResult:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


class _ScalarConn:
    def __init__(self, rows):
        self._rows = rows

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, *args, **kwargs):
        return _RowsResult(self._rows)


class _ScalarEngine:
    def __init__(self, rows):
        self._conn = _ScalarConn(rows)

    def connect(self):
        return self._conn

    async def dispose(self):
        pass


class TestListSchemas:
    async def test_returns_schema_names(self):
        engine = _ScalarEngine([("father",), ("child",)])
        with patch(
            "scripts.cleanup_orphan_schemas.create_async_engine", return_value=engine
        ):
            schemas = await list_schemas("postgresql+asyncpg://x/y")
        assert schemas == ["father", "child"]


class _BeginConn:
    def __init__(self):
        self.statements = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def execute(self, stmt, params=None):
        self.statements.append(str(stmt))


class _BeginEngine:
    def __init__(self):
        self._conn = _BeginConn()

    def begin(self):
        return self._conn

    async def dispose(self):
        pass


class TestDropSchemas:
    async def test_drops_each_schema_with_cascade(self):
        engine = _BeginEngine()
        with patch(
            "scripts.cleanup_orphan_schemas.create_async_engine", return_value=engine
        ):
            await drop_schemas("postgresql+asyncpg://x/y", ["child", "father9"])
        joined = " ".join(engine._conn.statements)
        assert 'DROP SCHEMA IF EXISTS "child" CASCADE' in joined
        assert 'DROP SCHEMA IF EXISTS "father9" CASCADE' in joined


class TestMainWithCounts:
    @pytest.mark.asyncio
    async def test_main_refuses_schema_with_rows_and_returns_1(self):
        with patch(
            "scripts.cleanup_orphan_schemas.discover_orphan_schemas",
            new=AsyncMock(return_value=["ziv"]),
        ), patch(
            "scripts.cleanup_orphan_schemas.count_rows",
            new=AsyncMock(return_value=27),
        ), patch(
            "scripts.cleanup_orphan_schemas.drop_schemas", new=AsyncMock()
        ) as drop_mock:
            code = await main(["--execute", "--db-url", "postgresql+asyncpg://x"])
        assert code == 1
        drop_mock.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_main_allows_schema_with_rows_when_explicit(self):
        with patch(
            "scripts.cleanup_orphan_schemas.discover_orphan_schemas",
            new=AsyncMock(return_value=["ziv"]),
        ), patch(
            "scripts.cleanup_orphan_schemas.count_rows",
            new=AsyncMock(return_value=27),
        ), patch(
            "scripts.cleanup_orphan_schemas.drop_schemas", new=AsyncMock()
        ) as drop_mock:
            code = await main(
                ["--execute", "--db-url", "postgresql+asyncpg://x", "--allow", "ziv"]
            )
        assert code == 0
        drop_mock.assert_awaited_once()
        args = drop_mock.await_args[0]
        assert args[0] == "postgresql+asyncpg://x"
        assert args[1] == ["ziv"]

    @pytest.mark.asyncio
    async def test_main_drops_only_empty_schema_not_the_one_with_rows(self):
        counts = {"prazan": 0, "ziv": 27}
        with patch(
            "scripts.cleanup_orphan_schemas.discover_orphan_schemas",
            new=AsyncMock(return_value=["prazan", "ziv"]),
        ), patch(
            "scripts.cleanup_orphan_schemas.count_rows",
            new=AsyncMock(side_effect=_fake_counts(counts)),
        ), patch(
            "scripts.cleanup_orphan_schemas.drop_schemas", new=AsyncMock()
        ) as drop_mock:
            code = await main(["--execute", "--db-url", "postgresql+asyncpg://x"])
        assert code == 1
        drop_mock.assert_awaited_once()
        assert drop_mock.await_args[0][1] == ["prazan"]

    @pytest.mark.asyncio
    async def test_main_drops_live_schema_when_allowed_together_with_empty(self):
        counts = {"prazan": 0, "ziv": 27}
        with patch(
            "scripts.cleanup_orphan_schemas.discover_orphan_schemas",
            new=AsyncMock(return_value=["prazan", "ziv"]),
        ), patch(
            "scripts.cleanup_orphan_schemas.count_rows",
            new=AsyncMock(side_effect=_fake_counts(counts)),
        ), patch(
            "scripts.cleanup_orphan_schemas.drop_schemas", new=AsyncMock()
        ) as drop_mock:
            code = await main(
                ["--execute", "--db-url", "postgresql+asyncpg://x", "--allow", "ziv"]
            )
        assert code == 0
        drop_mock.assert_awaited_once()
        assert drop_mock.await_args[0][1] == ["prazan", "ziv"]

    @pytest.mark.asyncio
    async def test_main_aborts_on_count_rows_value_error(self):
        with patch(
            "scripts.cleanup_orphan_schemas.discover_orphan_schemas",
            new=AsyncMock(return_value=["los_schema"]),
        ), patch(
            "scripts.cleanup_orphan_schemas.count_rows",
            new=AsyncMock(side_effect=ValueError("nebezbedan naziv tabele: 'order items'")),
        ), patch(
            "scripts.cleanup_orphan_schemas.drop_schemas", new=AsyncMock()
        ) as drop_mock:
            code = await main(["--execute", "--db-url", "postgresql+asyncpg://x"])
        assert code == 2
        drop_mock.assert_not_awaited()
