from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import AsyncMock, MagicMock, patch

from src.config import DatabaseConfig

_DUMMY_CFG = DatabaseConfig(
    host="127.0.0.1",
    port=5432,
    user="bot",
    password="",
    database="test",
    db_schema="public",
)


class _ScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


def _get_db_cfg_mock():
    """Create a mock db_cfg with a proper URL for testing."""
    mock_cfg = MagicMock()
    mock_cfg.url = "postgresql+asyncpg://test:test@localhost/test"
    mock_cfg.model_copy = MagicMock(return_value=mock_cfg)
    return mock_cfg


def _get_session_mock():
    mock_session = AsyncMock()
    mock_result = MagicMock()
    mock_result.scalar_one_or_none = MagicMock(return_value=None)
    mock_session.execute = AsyncMock(return_value=mock_result)
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=False)
    return mock_session


class _ScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class _ScalarResult:
    def __init__(self, value):
        self._value = value

    def scalar_one_or_none(self):
        return self._value


class TestArchiveSource:
    async def test_sets_is_active_false_and_archived(self):
        from src.services.bot_cloner import archive_source

        session = AsyncMock()
        row = MagicMock()
        row.bot_id = "frizer-e276ed25"
        session.execute.return_value = _ScalarResult(row)
        cm = MagicMock()
        cm.return_value.__aenter__ = AsyncMock(return_value=session)
        cm.return_value.__aexit__ = AsyncMock(return_value=False)

        with (
            patch("src.services.bot_cloner.get_sessionmaker") as mock_sm,
            patch("src.services.bot_cloner._father_scoped", return_value=MagicMock()),
        ):
            mock_sm.return_value.return_value.__aenter__ = AsyncMock(return_value=session)
            mock_sm.return_value.return_value.__aexit__ = AsyncMock(return_value=False)
            result = await archive_source(MagicMock(), "frizer-e276ed25")

        assert result["success"] is True
        assert row.is_active is False
        assert row.status == "archived"
        session.commit.assert_awaited()

    async def test_missing_bot_is_not_success(self):
        from src.services.bot_cloner import archive_source

        session = AsyncMock()
        session.execute.return_value = _ScalarResult(None)
        cm = MagicMock()
        cm.return_value.__aenter__ = AsyncMock(return_value=session)
        cm.return_value.__aexit__ = AsyncMock(return_value=False)

        with (
            patch("src.services.bot_cloner.get_sessionmaker") as mock_sm,
            patch("src.services.bot_cloner._father_scoped", return_value=MagicMock()),
        ):
            mock_sm.return_value.return_value.__aenter__ = AsyncMock(return_value=session)
            mock_sm.return_value.return_value.__aexit__ = AsyncMock(return_value=False)
            result = await archive_source(MagicMock(), "nema-ga")

        assert result["success"] is False
        assert result["code"] == 404


class TestSetClonedFrom:
    async def test_sets_cloned_from(self):
        from src.services.bot_cloner import set_cloned_from

        session = AsyncMock()
        row = MagicMock()
        session.execute.return_value = _ScalarResult(row)
        cm = MagicMock()
        cm.return_value.__aenter__ = AsyncMock(return_value=session)
        cm.return_value.__aexit__ = AsyncMock(return_value=False)

        with (
            patch("src.services.bot_cloner.get_sessionmaker") as mock_sm,
            patch("src.services.bot_cloner._father_scoped", return_value=MagicMock()),
        ):
            mock_sm.return_value.return_value.__aenter__ = AsyncMock(return_value=session)
            mock_sm.return_value.return_value.__aexit__ = AsyncMock(return_value=False)
            result = await set_cloned_from(MagicMock(), "frizer-e276ed25", "bot1")

        assert result["success"] is True
        assert row.cloned_from == "bot1"


def _plan_ok():
    return {
        "success": True,
        "source_bot_id": "source1",
        "target_bot_id": "target1",
        "owner_id": 1,
        "template": "frizer",
        "hosting": "client",
        "include_profile": True,
        "include_operational": True,
        "entities": {"employees": []},
        "clone_columns": {},
        "structure_parity": {"ok": True},
    }


class TestCloneBotOrder:
    async def test_schema_created_after_create_bot(self):
        order: list[str] = []

        async def track_create(*a, **k):
            return {"success": True, "bot_id": "novi-bot"}

        async def track_ensure(*a, **k):
            pass

        async def track_plan(*a, **k):
            return _plan_ok()

        async def track_publish(*a, **k):
            return {"success": True, "id_map": {"owners": {1: 10}}}

        async def track_copy(*a, **k):
            return {"success": True}

        async def track_verify(*a, **k):
            return {"success": True}

        with ExitStack() as stack:
            stack.enter_context(patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": True, "bot_id": "novi-bot"})))
            stack.enter_context(patch("src.services.clone_plan.ensure_schema", new=AsyncMock()))
            stack.enter_context(patch("src.services.clone_plan.plan_clone", new=AsyncMock(return_value=_plan_ok())))
            stack.enter_context(patch("src.services.clone_plan.verify_plan_token", new=lambda *a, **k: True))
            stack.enter_context(patch("src.services.bot_cloner.publish_profile", new=AsyncMock(return_value={"success": True, "id_map": {"owners": {1: 10}}})))
            stack.enter_context(patch("src.services.bot_cloner.copy_operational", new=AsyncMock(return_value={"success": True})))
            stack.enter_context(patch("src.services.bot_cloner.verify_clone", new=AsyncMock(return_value={"success": True})))
            stack.enter_context(patch("src.services.bot_cloner.set_cloned_from", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner._get_db_cfg", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner._father_scoped", return_value=_get_db_cfg_mock()))
            stack.enter_context(patch("src.services.bot_cloner.get_sessionmaker", return_value=AsyncMock()))
            stack.enter_context(patch("src.database.get_engine", return_value=AsyncMock()))

            from src.services.bot_cloner import clone_bot

            order = []

            async def track_create(*a, **k):
                order.append("create_bot")
                return {"success": True, "bot_id": "novi-bot"}

            async def track_ensure(*a, **k):
                pass

            async def track_plan(*a, **k):
                order.append("plan_clone")
                return _plan_ok()

            async def track_publish(*a, **k):
                order.append("publish_profile")
                return {"success": True, "id_map": {"owners": {1: 10}}}

            async def track_copy(*a, **k):
                order.append("copy_operational")
                return {"success": True}

            with (
                patch("src.services.bot_cloner.create_bot", new=AsyncMock(side_effect=track_create)),
                patch("src.services.clone_plan.ensure_schema", new=AsyncMock(side_effect=track_ensure)),
                patch("src.services.clone_plan.plan_clone", new=AsyncMock(side_effect=track_plan)),
                patch("src.services.bot_cloner.publish_profile", new=AsyncMock(side_effect=track_publish)),
                patch("src.services.bot_cloner.copy_operational", new=AsyncMock(side_effect=track_copy)),
                patch("src.services.bot_cloner.verify_clone", new=AsyncMock(side_effect=lambda *a, **k: {"success": True})),
                patch("src.services.bot_cloner.set_cloned_from", new=AsyncMock()),
                patch("src.services.bot_cloner.get_sessionmaker", return_value=AsyncMock()),
                patch("src.database.get_engine", return_value=AsyncMock()),
            ):
                from src.services.bot_cloner import clone_bot
                await clone_bot(MagicMock(), "src1", "tgt1", "tok", "pt", 1, "t")

            assert order == ["create_bot", "ensure_schema", "plan_clone", "publish_profile", "copy_operational"]

    async def test_backup_receives_schema_names(self):
        from src.services.bot_cloner import clone_bot
        order = []

        with (
            patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": True, "bot_id": "novi-bot"})),
            patch("src.services.clone_plan.ensure_schema", new=AsyncMock()),
            patch("src.services.clone_plan.plan_clone", new=AsyncMock(return_value=_plan_ok())),
            patch("src.services.bot_cloner.publish_profile", new=AsyncMock(return_value={"success": True, "id_map": {"owners": {1: 10}}})),
            patch("src.services.bot_cloner.copy_operational", new=AsyncMock(return_value={"success": True})),
            patch("src.services.bot_cloner.backup_schema", new=AsyncMock()),
            patch("src.services.clone_plan.verify_plan_token", new=lambda *a, **k: True),
            patch("src.services.bot_cloner.archive_source", new=AsyncMock()),
            patch("src.services.bot_cloner.set_cloned_from", new=AsyncMock()),
            patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()),
            patch("src.services.bot_cloner.get_sessionmaker", return_value=AsyncMock()),
            patch("src.database.get_engine", return_value=AsyncMock()),
            patch("src.services.bot_cloner._father_scoped", return_value=MagicMock()),
        ):
            from src.services.bot_cloner import clone_bot

            result = await clone_bot(MagicMock(), "src1", "tgt1", "tok", "pt", 1, "tmp", include_operational=False)

            assert result["success"] is True

    async def test_parity_failure_blocks_before_copy(self):
        from src.services.bot_cloner import clone_bot

        with (
            patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": True, "bot_id": "novi-bot"})),
            patch("src.services.clone_plan.ensure_schema", new=AsyncMock()),
            patch("src.services.clone_plan.plan_clone", new=AsyncMock(return_value={"success": False, "error": "parity fail"})),
            patch("src.services.bot_cloner.publish_profile", new=AsyncMock()),
            patch("src.services.bot_cloner.copy_operational", new=AsyncMock()),
            patch("src.services.bot_cloner.backup_schema", new=AsyncMock()),
            patch("src.services.clone_plan.verify_plan_token", new=lambda *a, **k: True),
            patch("src.services.bot_cloner.archive_source", new=AsyncMock()),
            patch("src.services.bot_cloner.set_cloned_from", new=AsyncMock()),
            patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()),
            patch("src.services.bot_cloner.get_sessionmaker", return_value=AsyncMock()),
            patch("src.database.get_engine", return_value=AsyncMock()),
            patch("src.services.bot_cloner._father_scoped", return_value=MagicMock()),
        ):
            from src.services.bot_cloner import clone_bot

            result = await clone_bot(MagicMock(), "src1", "tgt1", "tok", "pt", 1, "tmp")

            assert result["success"] is False
            assert "paritet" in result["error"].lower()

    async def test_plan_token_enforced(self):
        from src.services.bot_cloner import clone_bot

        with (
            patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": True, "bot_id": "novi-bot"})),
            patch("src.services.clone_plan.ensure_schema", new=AsyncMock()),
            patch("src.services.clone_plan.plan_clone", new=AsyncMock(return_value=_plan_ok())),
            patch("src.services.clone_plan.verify_plan_token", new=lambda *a, **k: False),
            patch("src.services.bot_cloner.publish_profile", new=AsyncMock()),
            patch("src.services.bot_cloner.copy_operational", new=AsyncMock()),
            patch("src.services.bot_cloner.backup_schema", new=AsyncMock()),
            patch("src.services.bot_cloner.archive_source", new=AsyncMock()),
            patch("src.services.bot_cloner.set_cloned_from", new=AsyncMock()),
            patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()),
            patch("src.services.bot_cloner.get_sessionmaker", return_value=AsyncMock()),
            patch("src.database.get_engine", return_value=AsyncMock()),
            patch("src.services.bot_cloner._father_scoped", return_value=MagicMock()),
        ):
            from src.services.bot_cloner import clone_bot

            result, status = await clone_bot(MagicMock(), "src1", "tgt1", "tok", "pt", 1, "tmp")

            assert result["success"] is False
            assert result["code"] == 409

    async def test_invalid_token_blocks(self):
        from src.services.bot_cloner import clone_bot

        with (
            patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": True, "bot_id": "novi-bot"})),
            patch("src.services.clone_plan.ensure_schema", new=AsyncMock()),
            patch("src.services.clone_plan.plan_clone", new=AsyncMock(return_value=_plan_ok())),
            patch("src.services.clone_plan.verify_plan_token", new=lambda *a, **k: False),
            patch("src.services.bot_cloner.publish_profile", new=AsyncMock()),
            patch("src.services.bot_cloner.copy_operational", new=AsyncMock()),
            patch("src.services.bot_cloner.backup_schema", new=AsyncMock()),
            patch("src.services.bot_cloner.archive_source", new=AsyncMock()),
            patch("src.services.bot_cloner.set_cloned_from", new=AsyncMock()),
            patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()),
            patch("src.services.bot_cloner.get_sessionmaker", return_value=AsyncMock()),
            patch("src.database.get_engine", return_value=AsyncMock()),
            patch("src.services.bot_cloner._father_scoped", return_value=MagicMock()),
        ):
            from src.services.bot_cloner import clone_bot

            result, status = await clone_bot(MagicMock(), "src1", "tgt1", "tok", "pt", 1, "tmp")

            assert result["success"] is False
            assert result["code"] == 409

    async def test_existing_target_rejected(self):
        from src.services.bot_cloner import clone_bot

        with (
            patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": False, "error": "exists", "code": 409})),
            patch("src.services.clone_plan.ensure_schema", new=AsyncMock()),
            patch("src.services.clone_plan.plan_clone", new=AsyncMock()),
            patch("src.services.bot_cloner.publish_profile", new=AsyncMock()),
            patch("src.services.bot_cloner.copy_operational", new=AsyncMock()),
            patch("src.services.bot_cloner.backup_schema", new=AsyncMock()),
            patch("src.services.clone_plan.verify_plan_token", new=lambda *a, **k: True),
            patch("src.services.bot_cloner.archive_source", new=AsyncMock()),
            patch("src.services.bot_cloner.set_cloned_from", new=AsyncMock()),
            patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()),
            patch("src.services.bot_cloner.get_sessionmaker", return_value=AsyncMock()),
            patch("src.database.get_engine", return_value=AsyncMock()),
            patch("src.services.bot_cloner._father_scoped", return_value=MagicMock()),
        ):
            from src.services.bot_cloner import clone_bot

            result, status = await clone_bot(MagicMock(), "src1", "tgt1", "tok", "pt", 1, "tmp")

            assert result["success"] is False
            assert result["code"] == 409

    async def test_backup_uses_asyncio_to_thread(self):
        with patch("src.services.backup.backup_schema", new=AsyncMock(return_value=None)) as mock_backup:
            with patch("asyncio.to_thread", new=AsyncMock(return_value=None)) as mock_to_thread:
                from src.services.backup import backup_schema
                await backup_schema(MagicMock(), "bot1", "label")
                mock_backup.assert_awaited_once()
                mock_to_thread.assert_awaited_once()
                mock_to_thread.assert_awaited_once()
