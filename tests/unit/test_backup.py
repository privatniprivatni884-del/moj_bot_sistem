from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Message, Update, User

from src.config import DatabaseConfig
from src.decorators.owner_check import require_owner
from src.handlers.backup_cmd import cmd_backup
from src.services.backup import _ensure_backup_dir, backup_schema, create_backup


def test_ensure_backup_dir(tmp_path):
    target = tmp_path / "backups"
    with patch("src.services.backup.BACKUP_DIR", target):
        _ensure_backup_dir()
        assert target.exists()


def test_create_backup_creates_file(tmp_path):
    db = DatabaseConfig(
        host="localhost",
        port=5432,
        user="bot",
        password="test",
        database="test_db",
    )

    backup_dir = tmp_path / "backups"
    fake_now = MagicMock()
    fake_now.strftime.return_value = "20260721_120000"
    with (
        patch("src.services.backup.BACKUP_DIR", backup_dir),
        patch("src.services.backup.subprocess.run") as mock_run,
        patch("src.services.backup.now_aware", return_value=fake_now),
    ):
        path = create_backup(db)

    assert isinstance(path, Path)
    assert path.name == "backup_20260721_120000.sql"
    mock_run.assert_called_once()
    cmd = mock_run.call_args[0][0]
    assert "pg_dump" in cmd[0]
    assert "--schema=public" in cmd or "--schema=test" in cmd or any("schema" in a for a in cmd)
    assert mock_run.call_args.kwargs.get("check") is True


def _make_update(user_id: int) -> tuple[MagicMock, MagicMock]:
    msg = MagicMock(spec=Message)
    msg.reply_text = AsyncMock()
    msg.reply_document = AsyncMock()
    user = MagicMock(spec=User)
    user.id = user_id
    update = MagicMock(spec=Update)
    update.effective_user = user
    update.message = msg
    context = MagicMock()
    context.args = []
    context.bot_data = {"_bot_id": "frizer-e276ed25"}
    return update, context


class TestCmdBackup:
    async def test_rejects_non_owner(self):
        update, context = _make_update(user_id=999)
        await require_owner(cmd_backup)(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_backup_success(self, tmp_path):
        update, context = _make_update(user_id=5718409587)
        backup_file = tmp_path / "backups" / "test_backup.sql"
        backup_file.parent.mkdir(parents=True)
        backup_file.write_text("-- pg_dump mock content")

        with patch("src.handlers.backup_cmd.create_backup", return_value=backup_file):
            await cmd_backup(update, context)

        update.message.reply_text.assert_awaited_with("Kreiram backup...")
        update.message.reply_document.assert_awaited_once()

    async def test_backup_failure(self):
        update, context = _make_update(user_id=5718409587)

        with patch("src.handlers.backup_cmd.create_backup", side_effect=Exception("conn refused")):
            await cmd_backup(update, context)

        update.message.reply_text.assert_any_await("Kreiram backup...")
        update.message.reply_text.assert_any_await("Backup nije uspeo: conn refused")


def test_create_backup_fails_gracefully(tmp_path):
    db = DatabaseConfig(
        host="localhost",
        port=5432,
        user="bot",
        password="test",
        database="test_db",
    )

    backup_dir = tmp_path / "backups"
    fake_now = MagicMock()
    fake_now.strftime.return_value = "20260721_120000"
    with (
        patch("src.services.backup.BACKUP_DIR", backup_dir),
        patch("src.services.backup.subprocess.run", side_effect=Exception("pg_dump not found")),
        patch("src.services.backup.now_aware", return_value=fake_now),
    ):
        with pytest.raises(Exception, match="pg_dump not found"):
            create_backup(db)


def test_backup_schema_creates_file(tmp_path):
    db = DatabaseConfig(
        host="localhost",
        port=5432,
        user="bot",
        password="test",
        database="test_db",
    )

    backup_dir = tmp_path / "backups"
    fake_now = MagicMock()
    fake_now.strftime.return_value = "20260721_120000"
    with (
        patch("src.services.backup.BACKUP_DIR", backup_dir),
        patch("src.services.backup.subprocess.run") as mock_run,
        patch("src.services.backup.now_aware", return_value=fake_now),
    ):
        path = backup_schema(db, "child_bot_1", "test-bot")

    assert isinstance(path, Path)
    assert "child_bot_1" in path.name
    assert "test-bot" in path.name
    mock_run.assert_called_once()
    cmd = mock_run.call_args[0][0]
    assert "--schema=child_bot_1" in cmd
