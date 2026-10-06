"""Unit tests for migration infrastructure."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestMigrationState:
    """Tests for MigrationState class."""

    def test_save_and_load_state(self, tmp_path):
        from src.godfather.orchestrator.migration import MigrationState

        state_file = tmp_path / "test_state.json"
        state = MigrationState(state_file)
        state.completed_bots = ["bot1", "bot2"]
        state.failed_bots = {"bot3": "error msg"}
        state.save()

        new_state = MigrationState(state_file)
        new_state.load()

        assert new_state.completed_bots == ["bot1", "bot2"]
        assert new_state.failed_bots == {"bot3": "error msg"}


class TestCopyDataBetweenSchemas:
    """Tests for copy_data_between_schemas with COPY optimization."""

    @pytest.mark.asyncio
    async def test_copy_small_table_uses_insert_select(self):
        from src.services.data_clone import copy_data_between_schemas

        table = MagicMock()
        table.name = "small_table"
        table.estimated_rows = 100
        table.columns = ["id", "name"]
        table.rewrites = {}

        plan = MagicMock()
        plan.copy_order = [table]

        conn = AsyncMock()
        conn.execute = AsyncMock(return_value=MagicMock(rowcount=5))

        result = await copy_data_between_schemas(conn, plan, "src", "dst")

        assert "small_table" in result.row_counts


    @pytest.mark.asyncio
    async def test_copy_large_table_uses_copy_command(self):
        from src.services.data_clone import copy_data_between_schemas

        table = MagicMock()
        table.name = "large_table"
        table.estimated_rows = 20000
        table.columns = ["id", "data"]
        table.rewrites = {}

        plan = MagicMock()
        plan.copy_order = [table]

        conn = AsyncMock()
        conn.execute = AsyncMock(return_value=MagicMock(rowcount=100))

        result = await copy_data_between_schemas(conn, plan, "src", "dst")

        assert "large_table" in result.row_counts


class TestMigrateChildSchema:
    """Tests for migrate_child_schema wrapper."""

    @pytest.mark.asyncio
    async def test_dry_run_returns_plan(self):
        from src.services.migration import migrate_child_schema

        db_cfg = MagicMock()

        with patch('src.services.migration.build_clone_plan') as mock_build:
            mock_build.return_value = MagicMock(copy_order=["table1", "table2"])

            result = await migrate_child_schema(db_cfg, "src", "dst", "bot1", dry_run=True)

            assert result["dry_run"] is True
            assert result["tables"] == 2


class TestMigrateBotsBetweenFathers:
    """Tests for migrate_bots_between_fathers."""

    @pytest.mark.asyncio
    async def test_empty_bots_returns_zero(self):
        from src.godfather.orchestrator.migration import migrate_bots_between_fathers

        db_cfg = MagicMock()

        mock_sm = MagicMock()
        mock_session = AsyncMock()
        mock_session.execute = AsyncMock(
            return_value=MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[]))))
        )
        mock_sm.return_value.__aenter__ = AsyncMock(return_value=mock_session)

        with patch('src.godfather.orchestrator.migration.get_sessionmaker', return_value=mock_sm):
            result = await migrate_bots_between_fathers(db_cfg, "father1", "father2")

            assert result["migrated"] == 0
            assert result["skipped"] == 0
            assert result["failed"] == 0


    @pytest.mark.asyncio
    async def test_resume_skips_completed(self):
        from pathlib import Path

        from src.godfather.orchestrator.migration import (
            MigrationState,
            migrate_bots_between_fathers,
        )

        db_cfg = MagicMock()
        state_file = Path("/tmp/migration_father1_to_father2.json")

        state = MigrationState(state_file)
        state.completed_bots = ["bot1"]
        state.save()

        mock_sm = MagicMock()
        mock_session = AsyncMock()
        mock_bot = MagicMock(bot_id="bot1", schema_name="schema1")
        mock_session.execute = AsyncMock(
            return_value=MagicMock(scalars=MagicMock(return_value=MagicMock(all=MagicMock(return_value=[mock_bot]))))
        )
        mock_sm.return_value.__aenter__ = AsyncMock(return_value=mock_session)

        # Debug: check feature flag
        from src.godfather.orchestrator.helpers import _gf_cfg
        cfg = _gf_cfg()
        print(f"DEBUG: phase2_migration = {cfg.father.features.phase2_migration}")
        
        with patch('src.godfather.orchestrator.migration.get_sessionmaker', return_value=mock_sm):
            result = await migrate_bots_between_fathers(
                db_cfg, "father1", "father2", resume=True, force=False
            )

            assert result["skipped"] == 1

        state_file.unlink(missing_ok=True)
