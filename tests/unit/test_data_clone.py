from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from src.services.data_clone import (
    COPY_ORDER,
    FK_REWRITE,
    _missing_mappings,
    build_insert_sql,
    copy_operational,
)


class TestCopyOrder:
    def test_does_not_include_profile_tables(self):
        assert "owners" not in COPY_ORDER
        assert "services" not in COPY_ORDER
        assert "employees" not in COPY_ORDER

    def test_appointments_after_its_dependencies(self):
        assert COPY_ORDER.index("employee_schedules") < COPY_ORDER.index("appointments")
        assert COPY_ORDER.index("employee_services") < COPY_ORDER.index("appointments")
        assert COPY_ORDER.index("recurring_rules") < COPY_ORDER.index("appointments")


class TestBuildInsertSql:
    def test_lists_columns_explicitly_on_both_sides(self):
        sql = build_insert_sql("src", "dst", "appointments", ["id", "owner_id"], {})
        assert sql.count("*") == 0
        assert '"id", "owner_id"' in sql
        assert '"dst"."appointments"' in sql
        assert '"src"."appointments"' in sql

    def test_no_select_star_ever(self):
        for table in COPY_ORDER:
            sql = build_insert_sql("src", "dst", table, ["id"], {})
            assert "*" not in sql

    def test_quotes_schema_and_table(self):
        sql = build_insert_sql("frizer_e2", "novi_b0", "appointments", ["id"], {})
        assert 'INSERT INTO "novi_b0"."appointments"' in sql
        assert 'FROM "frizer_e2"."appointments"' in sql

    def test_never_emits_undeclared_alias(self):
        sql = build_insert_sql("src", "dst", "appointments", ["id", "owner_id"], {})
        assert "src." not in sql
        assert "dst." not in sql

    def test_rewrites_fk_through_id_map(self):
        rewrites = {"employee_id": "employees"}
        sql = build_insert_sql(
            "src", "dst", "appointments", ["id", "employee_id"], rewrites
        )
        assert "clone_id_map" in sql
        assert '"src"."appointments"."employee_id"' in sql
        assert "LIMIT 1" in sql

    def test_nullable_fk_keeps_null_when_unmapped(self):
        rewrites = {"employee_id": "employees"}
        sql = build_insert_sql(
            "src", "dst", "appointments", ["employee_id"], rewrites,
            frozenset(["employee_id"])
        )
        assert "COALESCE" in sql


class TestFkRewriteTable:
    def test_appointments_rewrites_all_four_fks(self):
        assert set(FK_REWRITE["appointments"]) == {
            "owner_id", "service_id", "employee_id", "recurring_rule_id",
        }

    def test_client_history_rewrites_owner(self):
        assert set(FK_REWRITE["client_history"]) == {"owner_id"}

    def test_employee_services_rewrites_both(self):
        assert set(FK_REWRITE["employee_services"]) == {"employee_id", "service_id"}

    def test_recurring_rules_table_itself_is_not_rewritten(self):
        assert FK_REWRITE["recurring_rules"] == {}

    def test_client_telegram_id_is_never_rewritten(self):
        assert "client_telegram_id" not in FK_REWRITE["appointments"]


class TestMissingMappings:
    def test_reports_entity_without_pair_by_name(self):

        columns = {"appointments": ["id", "service_id"]}
        id_map = {"services": {"11": 4}}
        entities = {
            "owners": [{"source_id": 7, "name": "vlasnik"}],
            "services": [
                {"source_id": 11, "name": "Friziranje"},
                {"source_id": 12, "name": "Bojanje"},
            ],
            "employees": [],
        }

        missing = _missing_mappings(columns, id_map, entities)

        assert missing == ["services 'Bojanje' (id 12)"]

    def test_passes_when_every_entity_has_pair(self):

        columns = {"appointments": ["id", "service_id"]}
        id_map = {"owners": {"7": 1}, "services": {"11": 4}, "employees": {}}
        entities = {
            "owners": [{"source_id": 7, "name": "vlasnik"}],
            "services": [{"source_id": 11, "name": "Friziranje"}],
            "employees": [],
        }

        assert _missing_mappings(columns, id_map, entities) == []

    def test_reports_unmapped_category_without_entities(self):

        columns = {"appointments": ["id", "service_id", "employee_id"]}
        assert _missing_mappings(columns, {"services": {"11": 4}}, None) == [
            "appointments.employee_id->employees",
        ]


class TestOccupiedTarget:
    async def test_returns_409_when_target_has_rows(self):
        with patch(
            "src.services.data_clone.child_session"
        ), patch(
            "src.services.data_clone._occupied_target_tables",
            new=AsyncMock(return_value={"appointments": 3}),
        ):
            result = await copy_operational(
                MagicMock(), "src-bot", "dst-bot",
                {"appointments": ["id"]}, {"services": {"1": 1}},
            )

        assert result["success"] is False
        assert result["code"] == 409
        assert result["occupied"] == {"appointments": 3}

    async def test_skips_check_on_dry_run(self):
        with patch("src.services.data_clone.child_session"), patch(
            "src.services.data_clone._occupied_target_tables",
            new=AsyncMock(return_value={"appointments": 3}),
        ) as mock_occupied:
            result = await copy_operational(
                MagicMock(), "src-bot", "dst-bot",
                {"appointments": ["id"]}, {"services": {"1": 1}}, dry_run=True,
            )

        assert result["dry_run"] is True
        mock_occupied.assert_not_awaited()


class TestCopyOperationalGuards:
    async def test_missing_nonnull_mapping_blocks_before_any_insert(self):
        session = AsyncMock()
        cm = MagicMock()
        cm.return_value.__aenter__ = AsyncMock(return_value=session)
        cm.return_value.__aexit__ = AsyncMock(return_value=False)
        id_map = {"owners": {}, "services": {}, "employees": {}}
        columns = {"appointments": ["id", "owner_id"]}

        with patch("src.services.data_clone.child_session", new=cm):
            result = await copy_operational(
                MagicMock(), "src-bot", "dst-bot", columns, id_map
            )

        assert result["success"] is False
        assert "id_map" in result["error"]
        session.execute.assert_not_awaited()

    async def test_employee_services_without_id_map_is_skipped_and_reported(self):
        session = AsyncMock()
        session.execute.return_value.all.return_value = []
        session.execute.return_value.first.return_value = None
        cm = MagicMock()
        cm.return_value.__aenter__ = AsyncMock(return_value=session)
        cm.return_value.__aexit__ = AsyncMock(return_value=False)
        columns = {
            "recurring_rules": ["id"],
            "employee_schedules": ["id"],
            "appointments": ["id"],
            "client_history": ["id"],
        }

        with patch("src.services.data_clone.child_session", new=cm), \
             patch("src.services.data_clone._occupied_target_tables", new=AsyncMock(return_value={})):
            result = await copy_operational(
                MagicMock(), "src-bot", "dst-bot", columns, {"owners": {"111": 1}}
            )

        assert result["success"] is True
        assert "employee_services" in result["skipped"]
        assert result["skipped"]["employee_services"] == "nema id_map za veze zaposleni->usluga"

    async def test_dry_run_does_not_execute_inserts(self):
        session = AsyncMock()
        cm = MagicMock()
        cm.return_value.__aenter__ = AsyncMock(return_value=session)
        cm.return_value.__aexit__ = AsyncMock(return_value=False)

        with patch("src.services.data_clone.child_session", new=cm):
            await copy_operational(
                MagicMock(),
                "src-bot",
                "dst-bot",
                {"recurring_rules": ["id"]},
                {"owners": {"111": 1}},
                dry_run=True,
            )

        for call in session.execute.await_args_list:
            assert "INSERT" not in str(call).upper()
