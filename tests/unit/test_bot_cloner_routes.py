from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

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
            result = await set_cloned_from(MagicMock(), "novi-bot", "frizer-e276ed25")

        assert result["success"] is True
        assert row.cloned_from == "frizer-e276ed25"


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


def _plan_ok(**over):
    plan = {
        "success": True,
        "structure_parity": {"ok": True, "mismatch": {}, "skipped": []},
        "clone_columns": {"appointments": ["id", "owner_id"]},
        "operational": {},
        "plan_token": "t",
    }
    plan.update(over)
    return plan


PARITY_FAIL_PLAN = _plan_ok(
    structure_parity={
        "ok": False,
        "mismatch": {"appointments": {"missing_in_target": ["payment_status"]}},
        "skipped": [],
    }
)


def _get_session_mock():
    mock_session = AsyncMock()
    mock_session.execute.return_value = MagicMock(
        scalar_one_or_none=lambda: None
    )
    mock_cm = MagicMock()
    mock_cm.return_value.__aenter__ = AsyncMock(return_value=AsyncMock(
        execute=AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: None))
    ))
    mock_cm.return_value.__aexit__ = AsyncMock(return_value=False)
    return MagicMock(
        return_value=MagicMock(
            __aenter__=AsyncMock(return_value=AsyncMock(
                execute=AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: None))
            )),
            __aexit__=AsyncMock(return_value=False)
        ))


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
            result = await set_cloned_from(MagicMock(), "novi-bot", "frizer-e276ed25")

        assert result["success"] is True
        assert row.cloned_from == "frizer-e276ed25"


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


def _plan_ok(**over):
    plan = {
        "success": True,
        "structure_parity": {"ok": True, "mismatch": {}, "skipped": []},
        "clone_columns": {"appointments": ["id", "owner_id"]},
        "operational": {},
        "plan_token": "t",
    }
    plan.update(over)
    return plan


PARITY_FAIL_PLAN = _plan_ok(
    structure_parity={
        "ok": False,
        "mismatch": {"appointments": {"missing_in_target": ["payment_status"]}},
        "skipped": [],
    }
)


def _get_session_mock():
    mock_session = AsyncMock()
    mock_session.execute.return_value = MagicMock(
        scalar_one_or_none=lambda: None
    )
    mock_cm = MagicMock()
    mock_cm.return_value.__aenter__ = AsyncMock(return_value=AsyncMock(
        execute=AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: None))
    ))
    mock_cm.return_value.__aexit__ = AsyncMock(return_value=False)
    return MagicMock(
        return_value=MagicMock(
            __aenter__=AsyncMock(return_value=AsyncMock(
                execute=AsyncMock(return_value=MagicMock(scalar_one_or_none=lambda: None))
            )),
            __aexit__=AsyncMock(return_value=False)
        ))


def _make_verify_token_mock():
    return AsyncMock(return_value=True)


def _make_archive_mock():
    return AsyncMock()


def _make_set_cloned_from_mock():
    return AsyncMock()


def _make_mark_failed_mock():
    return AsyncMock()


def _make_session_mock():
    return _get_session_mock()


class TestCloneBotOrder:
    async def test_schema_created_after_create_bot(self):
        order: list[str] = []
        with ExitStack() as stack:
            mock_create = stack.enter_context(patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": True, "bot_id": "novi-bot"})))
            stack.enter_context(patch("src.services.bot_cloner.ensure_schema", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.plan_clone", new=AsyncMock(return_value=_plan_ok())))
            stack.enter_context(patch("src.services.bot_cloner.publish_profile", new=AsyncMock(return_value={"success": True, "id_map": {"owners": {"111": 1}}})))
            stack.enter_context(patch("src.services.bot_cloner.copy_operational", new=AsyncMock(return_value={"success": True, "copied": {}, "skipped": {}})))
            stack.enter_context(patch("src.services.bot_cloner.backup_schema", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.verify_plan_token", new=lambda *a, **k: True))
            stack.enter_context(patch("src.services.bot_cloner.archive_source", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.set_cloned_from", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.get_sessionmaker", return_value=_get_session_mock()))

            from src.services.bot_cloner import clone_bot
            order = []
            async def track_create(*a, **k):
                order.append("create_bot")
                return {"success": True, "bot_id": "novi-bot"}
            async def track_ensure(*a, **k):
                order.append("ensure_schema")
            async def track_plan(*a, **k):
                order.append("plan_clone")
                return _plan_ok()
            async def track_publish(*a, **k):
                order.append("publish_profile")
                return {"success": True, "id_map": {"owners": {"111": 1}}}
            async def track_copy(*a, **k):
                order.append("copy_operational")
                return {"success": True, "copied": {}, "skipped": {}}

            with (
                patch("src.services.bot_cloner.create_bot", new=track_create),
                patch("src.services.bot_cloner.ensure_schema", new=track_ensure),
                patch("src.services.bot_cloner.plan_clone", new=track_plan),
                patch("src.services.bot_cloner.publish_profile", new=track_publish),
                patch("src.services.bot_cloner.copy_operational", new=track_copy),
                patch("src.services.bot_cloner.backup_schema", new=AsyncMock()),
                patch("src.services.bot_cloner.verify_plan_token", new=lambda *a, **k: True),
                patch("src.services.bot_cloner.archive_source", new=AsyncMock()),
                patch("src.services.bot_cloner.set_cloned_from", new=AsyncMock()),
                patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()),
                patch("src.services.bot_cloner.get_sessionmaker", return_value=_get_session_mock()),
            ):
                from src.services.bot_cloner import clone_bot
                order = []
                await clone_bot(
                    MagicMock(), "src-bot", "novi-bot", "bt", "pt", 111, "frizer",
                    include_operational=False,
                )
                assert order.index("create_bot") < order.index("ensure_schema")
                assert order.index("ensure_schema") < order.index("plan_clone")

    async def test_backup_receives_schema_names(self):
        with ExitStack() as stack:
            stack.enter_context(patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": True, "bot_id": "novi-bot"})))
            stack.enter_context(patch("src.services.bot_cloner.ensure_schema", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.plan_clone", new=AsyncMock(return_value=_plan_ok())))
            stack.enter_context(patch("src.services.bot_cloner.publish_profile", new=AsyncMock(return_value={"success": True, "id_map": {"owners": {"111": 1}}})))
            stack.enter_context(patch("src.services.bot_cloner.copy_operational", new=AsyncMock(return_value={"success": True, "copied": {}, "skipped": {}})))
            stack.enter_context(patch("src.services.bot_cloner.backup_schema", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.verify_plan_token", new=lambda *a, **k: True))
            stack.enter_context(patch("src.services.bot_cloner.archive_source", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.set_cloned_from", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.get_sessionmaker", return_value=_get_session_mock()))

            from src.services.bot_cloner import clone_bot
            with patch(
                "src.services.bot_cloner.asyncio.to_thread", new=AsyncMock()
            ) as mock_thread:
                await clone_bot(MagicMock(), "src-bot", "novi-bot", "bt", "pt", 1, "frizer")

        assert mock_thread.await_count == 2
        schemas = [c.args[2] for c in mock_thread.await_args_list]
        assert schemas == ["src_bot", "father"]

    async def test_parity_failure_blocks_before_copy(self):
        with ExitStack() as stack:
            stack.enter_context(patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": True, "bot_id": "novi-bot"})))
            stack.enter_context(patch("src.services.bot_cloner.ensure_schema", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.backup_schema", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.verify_plan_token", new=lambda *a, **k: True))
            stack.enter_context(patch("src.services.bot_cloner.plan_clone", new=AsyncMock(return_value=PARITY_FAIL_PLAN)))
            stack.enter_context(patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.copy_operational", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.get_sessionmaker", return_value=_get_session_mock()))

            from src.services.bot_cloner import clone_bot
            result = await clone_bot(
                MagicMock(), "src-bot", "novi-bot", "bt", "pt", 1, "frizer"
            )
        assert result["success"] is False
        assert result["code"] == 409

    async def test_source_equals_target_rejected(self):
        from src.services.bot_cloner import clone_bot
        result = await clone_bot(
            MagicMock(), "isti-bot", "isti-bot", "bt", "pt", 1, "frizer"
        )
        assert result["success"] is False
        assert result["code"] == 400

    class TestPlanTokenEnforced:
        async def test_missing_token_blocks_before_create_bot(self):
            with ExitStack() as stack:
                stack.enter_context(patch("src.services.bot_cloner.create_bot", new=AsyncMock()))
                stack.enter_context(patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()))
                stack.enter_context(patch("src.services.bot_cloner.get_sessionmaker", return_value=_get_session_mock()))

                from src.services.bot_cloner import clone_bot
                result = await clone_bot(
                    MagicMock(), "src-bot", "novi-bot", "bt", "", 1, "frizer"
                )
            assert result["success"] is False
            assert result["code"] == 409
            assert "plan" in result["error"]

        async def test_invalid_token_blocks_before_create_bot(self):
            with ExitStack() as stack:
                stack.enter_context(patch("src.services.bot_cloner.create_bot", new=AsyncMock()))
                stack.enter_context(patch("src.services.bot_cloner.plan_clone", new=AsyncMock(return_value=_plan_ok())))
                stack.enter_context(patch(
                    "src.services.bot_cloner.verify_plan_token",
                    new=lambda *a, **k: False,
                ))
                stack.enter_context(patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()))
                stack.enter_context(patch("src.services.bot_cloner.get_sessionmaker", return_value=_get_session_mock()))

                from src.services.bot_cloner import clone_bot
                result = await clone_bot(
                    MagicMock(), "src-bot", "novi-bot", "bt", "staro", 1, "frizer"
                )
            assert result["code"] == 409


class TestFailureMarksCloneFailed:
    async def test_copy_failure_marks_status_and_does_not_purge(self):
        with ExitStack() as stack:
            stack.enter_context(patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": True, "bot_id": "novi-bot"})))
            stack.enter_context(patch("src.services.bot_cloner.ensure_schema", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.backup_schema", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.verify_plan_token", new=lambda *a, **k: True))
            stack.enter_context(patch("src.services.bot_cloner.plan_clone", new=AsyncMock(return_value=_plan_ok())))
            stack.enter_context(patch("src.services.bot_cloner.publish_profile", new=AsyncMock(return_value={"success": True, "id_map": {"owners": {"1": 1}}})))
            stack.enter_context(patch(
                "src.services.bot_cloner.copy_operational",
                new=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("fk kršenje")),
            ))
            mock_failed = stack.enter_context(patch(
                "src.services.bot_cloner.mark_clone_failed", new=AsyncMock()
            ))
            stack.enter_context(patch("src.services.bot_cloner.get_sessionmaker", return_value=_get_session_mock()))

            from src.services.bot_cloner import clone_bot
            result = await clone_bot(
                MagicMock(), "src-bot", "novi-bot", "bt", "pt", 1, "frizer"
            )

        assert result["success"] is False
        assert result["status"] == "clone_failed"
        assert result["code"] == 500

    async def test_backup_failure_also_marks_clone_failed(self):
        with ExitStack() as stack:
            stack.enter_context(patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": True, "bot_id": "novi-bot"})))
            stack.enter_context(patch("src.services.bot_cloner.ensure_schema", new=AsyncMock()))
            stack.enter_context(patch(
                "src.services.bot_cloner.asyncio.to_thread",
                new=lambda *a, **k: (_ for _ in ()).throw(RuntimeError("pg_dump pukao")),
            ))
            stack.enter_context(patch("src.services.bot_cloner.verify_plan_token", new=lambda *a, **k: True))
            stack.enter_context(patch("src.services.bot_cloner.plan_clone", new=AsyncMock(return_value=_plan_ok())))
            mock_failed = stack.enter_context(patch(
                "src.services.bot_cloner.mark_clone_failed", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.get_sessionmaker", return_value=_get_session_mock()))

            from src.services.bot_cloner import clone_bot
            result = await clone_bot(
                MagicMock(), "src-bot", "novi-bot", "bt", "pt", 1, "frizer"
            )

        assert result["success"] is False
        assert result["status"] == "clone_failed"

    async def test_existing_target_is_rejected_without_status_change(self):
        with ExitStack() as stack:
            stack.enter_context(patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": False, "error": "bot_id već postoji", "code": 409})))
            mock_failed = stack.enter_context(patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.get_sessionmaker", return_value=_get_session_mock()))

            from src.services.bot_cloner import clone_bot
            result = await clone_bot(
                MagicMock(), "src-bot", "novi-bot", "bt", "pt", 1, "frizer"
            )
        assert result["code"] == 409


class TestBackupRunsOffLoop:
    async def test_backup_uses_asyncio_to_thread(self):
        with ExitStack() as stack:
            stack.enter_context(patch("src.services.bot_cloner.create_bot", new=AsyncMock(return_value={"success": True, "bot_id": "novi-bot"})))
            stack.enter_context(patch("src.services.bot_cloner.ensure_schema", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.plan_clone", new=AsyncMock(return_value=_plan_ok())))
            stack.enter_context(patch("src.services.bot_cloner.verify_plan_token", new=lambda *a, **k: True))
            stack.enter_context(patch("src.services.bot_cloner.publish_profile", new=AsyncMock(return_value={"success": True, "id_map": {"owners": {"111": 1}}})))
            stack.enter_context(patch("src.services.bot_cloner.copy_operational", new=AsyncMock(return_value={"success": True, "copied": {}, "skipped": {}})))
            stack.enter_context(patch("src.services.bot_cloner.backup_schema", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.verify_plan_token", new=lambda *a, **k: True))
            stack.enter_context(patch("src.services.bot_cloner.archive_source", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.set_cloned_from", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.mark_clone_failed", new=AsyncMock()))
            stack.enter_context(patch("src.services.bot_cloner.get_sessionmaker", return_value=_get_session_mock()))

            from src.services.bot_cloner import clone_bot
            with patch(
                "src.services.bot_cloner.asyncio.to_thread", new=AsyncMock()
            ) as mock_thread:
                await clone_bot(MagicMock(), "src-bot", "novi-bot", "bt", "pt", 1, "frizer")

        assert mock_thread.await_count == 2
