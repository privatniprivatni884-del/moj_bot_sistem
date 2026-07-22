from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Document, Update
from telegram.ext import CallbackQueryHandler, CommandHandler, MessageHandler, filters

from src.handlers.bulk_import import (
    _get_owner_db_id,
    cmd_export,
    cmd_import,
    cmd_import_log,
    cmd_template_csv,
    cmd_template_json,
    cmd_undo_import,
    handle_import_file,
)


@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock(spec=Update)
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 5718409587
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.args = []
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": MagicMock()}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 5718409587
    return cfg


class TestCmdImport:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await cmd_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args

    @patch("src.handlers.bulk_import.load_config")
    async def test_shows_instructions(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        await cmd_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Import" in args


class TestCmdExport:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await cmd_export(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args




class TestCmdTemplate:
    @patch("src.handlers.bulk_import.load_config")
    async def test_template_csv_sends_file(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        await cmd_template_csv(mock_update, mock_context)
        mock_update.message.reply_document.assert_awaited_once()

    @patch("src.handlers.bulk_import.load_config")
    async def test_template_json_sends_file(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        await cmd_template_json(mock_update, mock_context)
        mock_update.message.reply_document.assert_awaited_once()


class TestHandleImportFile:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner_file(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_not_called()

    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_no_document(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.message.document = None
        await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_called_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "dokument" in args

    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_wrong_format(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        doc = MagicMock(spec=Document)
        doc.mime_type = "application/pdf"
        doc.file_name = "data.pdf"
        mock_update.message.document = doc
        await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_called_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "CSV" in args or "JSON" in args


class TestCmdImportLog:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await cmd_import_log(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args


class TestCmdUndoImport:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await cmd_undo_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args


class TestHandlerDefinitions:
    def test_import_handler_type(self):
        from src.handlers.bulk_import import (
            export_handler,
            import_callback_handler,
            import_file_handler,
            import_handler,
            import_log_handler,
            template_csv_handler,
            template_json_handler,
            undo_import_handler,
        )
        assert isinstance(import_handler, CommandHandler)
        assert isinstance(export_handler, CommandHandler)
        assert isinstance(template_csv_handler, CommandHandler)
        assert isinstance(template_json_handler, CommandHandler)
        assert isinstance(import_log_handler, CommandHandler)
        assert isinstance(undo_import_handler, CommandHandler)
        assert isinstance(import_file_handler, MessageHandler)
        assert isinstance(import_callback_handler, CallbackQueryHandler)
