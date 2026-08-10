from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Document, Update
from telegram.ext import CallbackQueryHandler, MessageHandler

from src.decorators.owner_check import require_owner
from src.handlers.bulk_import import (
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
        await require_owner(cmd_import)(mock_update, mock_context)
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

    @patch("src.handlers.bulk_import.load_config")
    async def test_cmd_import_shows_type_buttons(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        await cmd_import(mock_update, mock_context)
        args, kwargs = mock_update.message.reply_text.call_args
        kb = kwargs["reply_markup"]
        flat = [b for row in kb.inline_keyboard for b in row]
        cbs = [b.callback_data for b in flat]
        labels = [b.text for b in flat]
        assert "import_type_employees" in cbs
        assert "import_type_promotions" in cbs
        assert "import_type_services" in cbs
        assert any(t.startswith("👥") for t in labels)
        assert any(t.startswith("🎯") for t in labels)
        assert any(t.startswith("💼") for t in labels)


class TestCmdExport:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await require_owner(cmd_export)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args


class TestImportTemplates:
    def test_promotion_template_has_header_and_example(self):
        from src.handlers.bulk_import.templates import build_promotion_template_csv

        out = build_promotion_template_csv()
        assert "title,start_date,end_date,discount_type,discount_value,services" in out
        assert "PRIMER" in out

    def test_service_template_has_header_and_example(self):
        from src.handlers.bulk_import.templates import build_service_template_csv

        out = build_service_template_csv()
        assert "name,duration_minutes,price" in out
        assert "PRIMER" in out


class TestSendTemplateCsv:
    @pytest.mark.parametrize(
        "import_type,expected_fname,expected_header",
        [
            (
                "promotions",
                "template_promotions.csv",
                "title,start_date,end_date,discount_type,discount_value,services",
            ),
            ("services", "template_services.csv", "name,duration_minutes,price"),
            (
                "employees",
                "template_import.csv",
                "name,telegram_id,phone,day,start_time,end_time,services",
            ),
        ],
    )
    async def test_sends_correct_template(self, import_type, expected_fname, expected_header):
        from src.handlers.bulk_import.templates import _send_template_csv

        message = AsyncMock()
        await _send_template_csv(message, MagicMock(), import_type=import_type)
        message.reply_document.assert_awaited_once()
        call_kwargs = message.reply_document.call_args.kwargs
        assert call_kwargs["filename"] == expected_fname
        content = call_kwargs["document"].read().decode("utf-8")
        assert expected_header in content

    async def test_promotions_template_contains_example_row(self):
        from src.handlers.bulk_import.templates import _send_template_csv

        message = AsyncMock()
        await _send_template_csv(message, MagicMock(), import_type="promotions")
        content = message.reply_document.call_args.kwargs["document"].read().decode("utf-8")
        assert "PRIMER" in content

    async def test_services_template_contains_example_row(self):
        from src.handlers.bulk_import.templates import _send_template_csv

        message = AsyncMock()
        await _send_template_csv(message, MagicMock(), import_type="services")
        content = message.reply_document.call_args.kwargs["document"].read().decode("utf-8")
        assert "PRIMER" in content

    async def test_defaults_to_employees_template(self):
        from src.handlers.bulk_import.templates import _send_template_csv

        message = AsyncMock()
        await _send_template_csv(message, MagicMock())
        message.reply_document.assert_awaited_once()
        call_kwargs = message.reply_document.call_args.kwargs
        assert call_kwargs["filename"] == "template_import.csv"
        content = call_kwargs["document"].read().decode("utf-8")
        assert "name,telegram_id,phone,day,start_time,end_time,services" in content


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
        await require_owner(cmd_import_log)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args


class TestCmdUndoImport:
    @patch("src.handlers.bulk_import.load_config")
    async def test_rejects_non_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await require_owner(cmd_undo_import)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args


class TestHandlerDefinitions:
    def test_import_handler_type(self):
        from src.handlers.bulk_import import (
            import_callback_handler,
            import_file_handler,
        )

        assert isinstance(import_file_handler, MessageHandler)
        assert isinstance(import_callback_handler, CallbackQueryHandler)


class TestGetOwnerDbId:
    @patch("src.handlers.bulk_import.load_config")
    async def test_returns_id_when_found(self, mock_load, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        session = AsyncMock()
        result = MagicMock()
        result.scalar_one_or_none.return_value = MagicMock(id=42)
        session.execute.return_value = result
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session

        from src.handlers.bulk_import import _get_owner_db_id

        owner_id = await _get_owner_db_id(sm, 5718409587)
        assert owner_id == 42

    @patch("src.handlers.bulk_import.load_config")
    async def test_returns_none_when_not_found(self, mock_load, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        session = AsyncMock()
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute.return_value = result
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session

        from src.handlers.bulk_import import _get_owner_db_id

        owner_id = await _get_owner_db_id(sm, 5718409587)
        assert owner_id is None


class TestFormatErrors:
    def test_empty_errors_returns_empty_string(self):
        from src.handlers.bulk_import import _format_errors

        assert _format_errors([]) == ""

    def test_errors_without_hints(self):
        from src.handlers.bulk_import import _format_errors

        errors = [
            {"row": 1, "field": "name", "value": "", "message": "Polje je obavezno"},
            {"row": 2, "field": "phone", "value": "abc", "message": "Nije validan broj"},
        ]
        result = _format_errors(errors)
        assert "Pronadene greske" in result
        assert 'Red 1: "name" = "" — Polje je obavezno' in result
        assert 'Red 2: "phone" = "abc" — Nije validan broj' in result

    def test_errors_with_hints(self):
        from src.handlers.bulk_import import _format_errors

        errors = [
            {
                "row": 1,
                "field": "name",
                "value": "",
                "message": "Polje je obavezno",
                "hint": "Unesi ime",
            },
        ]
        result = _format_errors(errors)
        assert "Unesi ime" in result
        assert "hint" in result or "Unesi ime" in result


class TestHandleImportCallback:
    @pytest.fixture
    def mock_query(self):
        query = AsyncMock()
        query.message = AsyncMock()
        return query

    @patch("src.handlers.bulk_import.load_config")
    async def test_template_csv_callback(
        self, mock_load, mock_update, mock_context, mock_cfg, mock_query
    ):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = mock_query
        mock_query.data = "import_template_csv"

        with patch("src.handlers.bulk_import._send_template_csv", AsyncMock()) as mock_send:
            from src.handlers.bulk_import import handle_import_callback

            await handle_import_callback(mock_update, mock_context)
            mock_query.answer.assert_awaited_once()
            mock_send.assert_awaited_once_with(mock_query.message, mock_context)

    @patch("src.handlers.bulk_import.load_config")
    async def test_template_json_callback(
        self, mock_load, mock_update, mock_context, mock_cfg, mock_query
    ):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = mock_query
        mock_query.data = "import_template_json"

        with patch("src.handlers.bulk_import._send_template_json", AsyncMock()) as mock_send:
            from src.handlers.bulk_import import handle_import_callback

            await handle_import_callback(mock_update, mock_context)
            mock_send.assert_awaited_once_with(mock_query.message, mock_context)

    @patch("src.handlers.bulk_import.load_config")
    async def test_help_callback(self, mock_load, mock_update, mock_context, mock_cfg, mock_query):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = mock_query
        mock_query.data = "import_help"

        from src.handlers.bulk_import import handle_import_callback

        await handle_import_callback(mock_update, mock_context)
        mock_query.answer.assert_awaited_once()
        mock_query.edit_message_text.assert_awaited_once()

    @patch("src.handlers.bulk_import.load_config")
    async def test_confirm_callback(
        self, mock_load, mock_update, mock_context, mock_cfg, mock_query
    ):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = mock_query
        mock_query.data = "import_confirm"

        with patch("src.handlers.bulk_import._do_import", AsyncMock()) as mock_do:
            from src.handlers.bulk_import import handle_import_callback

            await handle_import_callback(mock_update, mock_context)
            mock_do.assert_awaited_once_with(mock_query, mock_context, mode="merge", strict=True)

    @patch("src.handlers.bulk_import.load_config")
    async def test_confirm_lenient_callback(
        self, mock_load, mock_update, mock_context, mock_cfg, mock_query
    ):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = mock_query
        mock_query.data = "import_confirm_lenient"

        with patch("src.handlers.bulk_import._do_import", AsyncMock()) as mock_do:
            from src.handlers.bulk_import import handle_import_callback

            await handle_import_callback(mock_update, mock_context)
            mock_do.assert_awaited_once_with(mock_query, mock_context, mode="merge", strict=False)

    @patch("src.handlers.bulk_import.load_config")
    async def test_confirm_replace_callback(
        self, mock_load, mock_update, mock_context, mock_cfg, mock_query
    ):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = mock_query
        mock_query.data = "import_confirm_replace"

        with patch("src.handlers.bulk_import._do_import", AsyncMock()) as mock_do:
            from src.handlers.bulk_import import handle_import_callback

            await handle_import_callback(mock_update, mock_context)
            mock_do.assert_awaited_once_with(mock_query, mock_context, mode="replace", strict=True)

    @patch("src.handlers.bulk_import.load_config")
    async def test_cancel_callback(
        self, mock_load, mock_update, mock_context, mock_cfg, mock_query
    ):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = mock_query
        mock_query.data = "import_cancel"
        mock_context.user_data = {"import_data": {"rows": []}}

        from src.handlers.bulk_import import handle_import_callback

        await handle_import_callback(mock_update, mock_context)
        mock_query.answer.assert_awaited_once()
        mock_query.edit_message_text.assert_awaited_once_with("Import otkazan.")
        assert "import_data" not in mock_context.user_data

    @patch("src.handlers.bulk_import.load_config")
    async def test_import_type_callback_sets_type_and_sends_template(
        self, mock_load, mock_update, mock_context, mock_cfg, mock_query
    ):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = mock_query
        mock_query.data = "import_type_promotions"

        with patch("src.handlers.bulk_import._send_template_csv", AsyncMock()) as mock_send:
            from src.handlers.bulk_import import handle_import_callback

            await handle_import_callback(mock_update, mock_context)
        assert mock_context.user_data["_import_type"] == "promotions"
        mock_send.assert_awaited_once_with(
            mock_query.message, mock_context, import_type="promotions"
        )

    @patch("src.handlers.bulk_import.load_config")
    async def test_import_menu_back_clears_state_and_reshows_types(
        self, mock_load, mock_update, mock_context, mock_cfg, mock_query
    ):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = mock_query
        mock_query.data = "import_menu"
        mock_context.user_data = {
            "import_data": {"rows": []},
            "_import_type": "employees",
        }

        from src.handlers.bulk_import import handle_import_callback

        await handle_import_callback(mock_update, mock_context)
        mock_query.answer.assert_awaited_once()
        mock_query.edit_message_text.assert_awaited_once()
        assert "import_data" not in mock_context.user_data
        kb = mock_query.edit_message_text.call_args[1]["reply_markup"]
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert "import_type_employees" in data
        assert "import_type_promotions" in data


class TestDoImport:
    @patch("src.handlers.bulk_import.load_config")
    async def test_no_sessionmaker(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        query = AsyncMock()
        query.message = AsyncMock()
        mock_context.bot_data = {}
        mock_context.user_data = {
            "import_data": {"rows": [], "owner_id": 1, "filename": "test.csv"}
        }

        from src.handlers.bulk_import import _do_import

        await _do_import(query, mock_context, mode="merge", strict=True)
        query.edit_message_text.assert_awaited_once_with("Greska: baza nije dostupna.")

    @patch("src.handlers.bulk_import.load_config")
    async def test_no_import_data(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        query = AsyncMock()
        query.message = AsyncMock()
        mock_context.user_data = {}

        from src.handlers.bulk_import import _do_import

        await _do_import(query, mock_context, mode="merge", strict=True)
        query.edit_message_text.assert_awaited_once_with("Nema podataka za import.")

    @patch("src.handlers.bulk_import.load_config")
    async def test_failed_import_with_errors(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        query = AsyncMock()
        query.message = AsyncMock()
        mock_context.user_data = {
            "import_data": {"rows": [{"name": "Test"}], "owner_id": 1, "filename": "test.csv"}
        }

        with patch("src.handlers.bulk_import.import_rows_async", AsyncMock()) as mock_import:
            log = MagicMock()
            log.status = "failed"
            log.errors_json = json.dumps(
                [{"row": 1, "field": "name", "value": "", "message": "Obavezno"}]
            )
            mock_import.return_value = log

            from src.handlers.bulk_import import _do_import

            await _do_import(query, mock_context, mode="merge", strict=True)
            query.edit_message_text.assert_awaited_once()
            args = query.edit_message_text.call_args[0][0]
            assert "Import nije uspeo" in args
            assert "Obavezno" in args
            assert "import_data" not in mock_context.user_data

    @patch("src.handlers.bulk_import.load_config")
    async def test_failed_import_no_errors_json(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        query = AsyncMock()
        query.message = AsyncMock()
        mock_context.user_data = {
            "import_data": {"rows": [{"name": "Test"}], "owner_id": 1, "filename": "test.csv"}
        }

        with patch("src.handlers.bulk_import.import_rows_async", AsyncMock()) as mock_import:
            log = MagicMock()
            log.status = "failed"
            log.errors_json = None
            mock_import.return_value = log

            from src.handlers.bulk_import import _do_import

            await _do_import(query, mock_context, mode="merge", strict=True)
            assert "import nije uspeo" in query.edit_message_text.call_args[0][0].lower()
            assert "import_data" not in mock_context.user_data

    @patch("src.handlers.bulk_import.load_config")
    async def test_successful_import_merge(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        query = AsyncMock()
        query.message = AsyncMock()
        mock_context.user_data = {
            "import_data": {"rows": [{"name": "Test"}], "owner_id": 1, "filename": "test.csv"}
        }

        with patch("src.handlers.bulk_import.import_rows_async", AsyncMock()) as mock_import:
            log = MagicMock()
            log.status = "completed"
            log.imported_employees = 3
            log.imported_schedules = 5
            mock_import.return_value = log

            from src.handlers.bulk_import import _do_import

            await _do_import(query, mock_context, mode="merge", strict=True)
            msg = query.edit_message_text.call_args[0][0]
            assert "Import uspesan" in msg
            assert "Merge" in msg
            assert "import_data" not in mock_context.user_data

    @patch("src.handlers.bulk_import.load_config")
    async def test_successful_import_replace(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        query = AsyncMock()
        query.message = AsyncMock()
        mock_context.user_data = {
            "import_data": {"rows": [{"name": "Test"}], "owner_id": 1, "filename": "test.csv"}
        }

        with patch("src.handlers.bulk_import.import_rows_async", AsyncMock()) as mock_import:
            log = MagicMock()
            log.status = "completed"
            log.imported_employees = 2
            log.imported_schedules = 4
            mock_import.return_value = log

            from src.handlers.bulk_import import _do_import

            await _do_import(query, mock_context, mode="replace", strict=True)
            msg = query.edit_message_text.call_args[0][0]
            assert "Replace" in msg
            assert "import_data" not in mock_context.user_data


class TestHandleImportFileExtended:
    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_no_sessionmaker(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_context.bot_data = {"_bot_id": "test_bot"}
        doc = MagicMock(spec=Document)
        doc.file_name = "data.csv"
        mock_update.message.document = doc

        from src.handlers.bulk_import import handle_import_file

        await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: baza nije dostupna.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_owner_not_found(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = None
        doc = MagicMock(spec=Document)
        doc.file_name = "data.csv"
        mock_update.message.document = doc

        from src.handlers.bulk_import import handle_import_file

        await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: vlasnik nije pronadjen.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_download_error(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        doc = MagicMock(spec=Document)
        doc.file_name = "data.csv"
        file = AsyncMock()
        file.download_as_bytearray.side_effect = Exception("Network fail")
        doc.get_file = AsyncMock(return_value=file)
        mock_update.message.document = doc

        from src.handlers.bulk_import import handle_import_file

        await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greska pri preuzimanju fajla. Pokusaj ponovo."
        )

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_parse_error_csv(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        doc = MagicMock(spec=Document)
        doc.file_name = "data.csv"
        file = AsyncMock()
        file.download_as_bytearray.return_value = b"name,day\n"
        doc.get_file = AsyncMock(return_value=file)
        mock_update.message.document = doc

        with patch("src.handlers.bulk_import.parse_csv", side_effect=ValueError("Invalid CSV")):
            from src.handlers.bulk_import import handle_import_file

            await handle_import_file(mock_update, mock_context)
            mock_update.message.reply_text.assert_awaited_once_with("Invalid CSV")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_empty_rows(self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        doc = MagicMock(spec=Document)
        doc.file_name = "data.csv"
        file = AsyncMock()
        file.download_as_bytearray.return_value = b"name,day\n"
        doc.get_file = AsyncMock(return_value=file)
        mock_update.message.document = doc

        with patch("src.handlers.bulk_import.parse_csv", return_value=[]):
            from src.handlers.bulk_import import handle_import_file

            await handle_import_file(mock_update, mock_context)
            mock_update.message.reply_text.assert_awaited_once_with(
                "Fajl je prazan ili nema validnih redova."
            )

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_validation_errors(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        doc = MagicMock(spec=Document)
        doc.file_name = "data.csv"
        file = AsyncMock()
        file.download_as_bytearray.return_value = b"name,day\n"
        doc.get_file = AsyncMock(return_value=file)
        mock_update.message.document = doc

        with (
            patch("src.handlers.bulk_import.parse_csv", return_value=[{"name": "Test", "day": 0}]),
            patch(
                "src.handlers.bulk_import.validate_rows",
                AsyncMock(
                    return_value=([], [{"row": 1, "field": "name", "value": "", "message": "Err"}])
                ),
            ),
        ):
            from src.handlers.bulk_import import handle_import_file

            await handle_import_file(mock_update, mock_context)
            mock_update.message.reply_text.assert_awaited_once()
            args = mock_update.message.reply_text.call_args[0][0]
            assert "Pronadjeno 1 greske" in args

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_successful_csv_flow(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        doc = MagicMock(spec=Document)
        doc.file_name = "data.csv"
        file = AsyncMock()
        file.download_as_bytearray.return_value = b"name,day,services\n"
        doc.get_file = AsyncMock(return_value=file)
        mock_update.message.document = doc

        rows = [
            {"name": "Marko", "day": 0, "services": ["sisanje"]},
            {"name": "Jelena", "day": 1, "services": ["farbanje", "sisanje"]},
        ]
        with (
            patch("src.handlers.bulk_import.parse_csv", return_value=rows),
            patch("src.handlers.bulk_import.validate_rows", AsyncMock(return_value=(rows, []))),
        ):
            from src.handlers.bulk_import import handle_import_file

            await handle_import_file(mock_update, mock_context)
            assert mock_context.user_data["import_data"]["owner_id"] == 1
            assert mock_context.user_data["import_data"]["format"] == "csv"
            mock_update.message.reply_text.assert_awaited_once()
            args = mock_update.message.reply_text.call_args[0][0]
            assert "Validacija prosla" in args
            assert "2" in args  # total_days
            assert "3" in args  # total_svc

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_successful_json_flow(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        doc = MagicMock(spec=Document)
        doc.file_name = "data.json"
        file = AsyncMock()
        file.download_as_bytearray.return_value = b'[{"name":"Test"}]'
        doc.get_file = AsyncMock(return_value=file)
        mock_update.message.document = doc

        rows = [{"name": "Test", "day": 0, "services": ["sisanje"]}]
        with (
            patch("src.handlers.bulk_import.parse_json", return_value=rows),
            patch("src.handlers.bulk_import.validate_rows", AsyncMock(return_value=(rows, []))),
        ):
            from src.handlers.bulk_import import handle_import_file

            await handle_import_file(mock_update, mock_context)
            assert mock_context.user_data["import_data"]["format"] == "json"


class TestImportConfirmationBackChain:
    def _make_doc(self, content: bytes):
        doc = MagicMock(spec=Document)
        doc.file_name = "data.csv"
        file = AsyncMock()
        file.download_as_bytearray.return_value = content
        doc.get_file = AsyncMock(return_value=file)
        return doc

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_employees_confirmation_has_back_and_cancel(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        mock_update.message.document = self._make_doc(b"name,day,services\n")
        rows = [{"name": "Marko", "day": 0, "services": ["sisanje"]}]
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock())
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        with (
            patch("src.handlers.bulk_import.parse_csv", return_value=rows),
            patch("src.handlers.bulk_import.validate_rows", AsyncMock(return_value=(rows, []))),
        ):
            from src.handlers.bulk_import import handle_import_file

            await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        kb = mock_update.message.reply_text.call_args[1]["reply_markup"]
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert "import_menu" in data
        assert "import_cancel" in data

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_promotions_confirmation_has_back_and_cancel(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        mock_update.message.document = self._make_doc(b"title,start_date\n")
        mock_context.user_data["_import_type"] = "promotions"
        rows = [{"title": "Letnja", "start_date": "01.08.2026"}]
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock())
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        with (
            patch("src.handlers.bulk_import.parse_csv", return_value=rows),
            patch(
                "src.services.importer.validate_promotion_rows", return_value=(rows, [])
            ),
        ):
            from src.handlers.bulk_import import handle_import_file

            await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        kb = mock_update.message.reply_text.call_args[1]["reply_markup"]
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert "import_menu" in data
        assert "import_cancel" in data

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_services_confirmation_has_back_and_cancel(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        mock_update.message.document = self._make_doc(b"name,duration_minutes\n")
        mock_context.user_data["_import_type"] = "services"
        rows = [{"name": "Šišanje", "duration_minutes": 30}]
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(return_value=MagicMock())
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        with (
            patch("src.handlers.bulk_import.parse_csv", return_value=rows),
            patch("src.services.importer.validate_service_rows", return_value=(rows, [])),
        ):
            from src.handlers.bulk_import import handle_import_file

            await handle_import_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        kb = mock_update.message.reply_text.call_args[1]["reply_markup"]
        data = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert "import_menu" in data
        assert "import_cancel" in data


class TestCmdTemplateExtended:
    @patch("src.handlers.bulk_import.load_config")
    async def test_template_csv_rejects_non_owner(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await require_owner(cmd_template_csv)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.bulk_import.load_config")
    async def test_template_json_rejects_non_owner(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_update.effective_user.id = 999
        mock_load.return_value = mock_cfg
        await require_owner(cmd_template_json)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )


class TestCmdExportExtended:
    @patch("src.handlers.bulk_import.load_config")
    async def test_no_sessionmaker(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.bot_data = {"_bot_id": "test_bot"}
        await cmd_export(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: baza nije dostupna.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_owner_not_found(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = None
        await cmd_export(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: vlasnik nije pronadjen.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_no_employees(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        session = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute.return_value = result
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_export(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Nema zaposlenih za export.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_csv_export_with_schedules(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1

        emp = MagicMock()
        emp.id = 10
        emp.name = "Marko"
        emp.telegram_id = 12345
        emp.phone = "555-0100"
        emp.is_active = True

        schedule = MagicMock()
        schedule.employee_id = 10
        schedule.day_of_week = 0
        schedule.start_time.strftime.return_value = "09:00"
        schedule.end_time.strftime.return_value = "17:00"

        session = AsyncMock()
        call_count = 0

        async def execute_side_effect(*args, **kwargs):
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                r = MagicMock()
                r.scalars.return_value.all.return_value = [emp]
                call_count += 1
                return r
            elif call_count == 1:
                r = MagicMock()
                r.scalars.return_value.all.return_value = [schedule]
                call_count += 1
                return r
            elif call_count == 2:
                r = MagicMock()
                r.all.return_value = [(10, "sisanje")]
                call_count += 1
                return r
            return result

        session.execute = MagicMock(side_effect=execute_side_effect)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = []

        await cmd_export(mock_update, mock_context)
        mock_update.message.reply_document.assert_awaited_once()
        call_kwargs = mock_update.message.reply_document.call_args.kwargs
        assert call_kwargs["filename"] == "export_employees.csv"

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_csv_export_without_schedules(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1

        emp = MagicMock()
        emp.id = 10
        emp.name = "Marko"
        emp.telegram_id = None
        emp.phone = ""
        emp.is_active = True

        session = AsyncMock()

        call_count = 0

        async def execute_side_effect(*args, **kwargs):
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                r = MagicMock()
                r.scalars.return_value.all.return_value = [emp]
                call_count += 1
                return r
            elif call_count == 1:
                r = MagicMock()
                r.scalars.return_value.all.return_value = []
                call_count += 1
                return r
            elif call_count == 2:
                r = MagicMock()
                r.all.return_value = [(10, "sisanje")]
                call_count += 1
                return r
            return result

        session.execute = MagicMock(side_effect=execute_side_effect)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = []

        await cmd_export(mock_update, mock_context)
        mock_update.message.reply_document.assert_awaited_once()

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_json_export(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1

        emp = MagicMock()
        emp.id = 10
        emp.name = "Marko"
        emp.telegram_id = 12345
        emp.phone = ""
        emp.is_active = True

        schedule = MagicMock()
        schedule.employee_id = 10
        schedule.day_of_week = 0
        schedule.start_time.strftime.return_value = "09:00"
        schedule.end_time.strftime.return_value = "17:00"

        session = AsyncMock()
        call_count = 0

        async def execute_side_effect(*args, **kwargs):
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                r = MagicMock()
                r.scalars.return_value.all.return_value = [emp]
                call_count += 1
                return r
            elif call_count == 1:
                r = MagicMock()
                r.scalars.return_value.all.return_value = [schedule]
                call_count += 1
                return r
            elif call_count == 2:
                r = MagicMock()
                r.all.return_value = []
                call_count += 1
                return r
            return result

        session.execute = MagicMock(side_effect=execute_side_effect)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = ["json"]

        await cmd_export(mock_update, mock_context)
        mock_update.message.reply_document.assert_awaited_once()
        call_kwargs = mock_update.message.reply_document.call_args.kwargs
        assert call_kwargs["filename"] == "export_employees.json"


class TestCmdExportPromotionsServices:
    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    @patch("src.handlers.bulk_import.export_promotions")
    async def test_export_promotions_csv(
        self, mock_export, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        mock_export.return_value = (
            "title,start_date,end_date,discount_type,discount_value,services\n"
            "PRIMER,01.08.2026,31.08.2026,procenat,10,Sisanje"
        )
        session = AsyncMock()
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = ["promotions"]

        await cmd_export(mock_update, mock_context)
        mock_export.assert_awaited_once_with(session, 1)
        mock_update.message.reply_document.assert_awaited_once()
        call_kwargs = mock_update.message.reply_document.call_args.kwargs
        assert call_kwargs["filename"] == "export_promotions.csv"
        content = call_kwargs["document"].read().decode("utf-8")
        assert "title,start_date,end_date,discount_type,discount_value,services" in content

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    @patch("src.handlers.bulk_import.export_promotions")
    async def test_export_promotions_empty(
        self, mock_export, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        mock_export.return_value = ""
        session = AsyncMock()
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = ["promotions"]

        await cmd_export(mock_update, mock_context)
        mock_export.assert_awaited_once_with(session, 1)
        mock_update.message.reply_text.assert_awaited_once_with("Nema promocija za export.")
        mock_update.message.reply_document.assert_not_called()

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    @patch("src.handlers.bulk_import.export_services")
    async def test_export_services_csv(
        self, mock_export, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        mock_export.return_value = "name,duration_minutes,price\nSisanje,30,15"
        session = AsyncMock()
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = ["services"]

        await cmd_export(mock_update, mock_context)
        mock_export.assert_awaited_once_with(session, 1)
        mock_update.message.reply_document.assert_awaited_once()
        call_kwargs = mock_update.message.reply_document.call_args.kwargs
        assert call_kwargs["filename"] == "export_services.csv"
        content = call_kwargs["document"].read().decode("utf-8")
        assert "name,duration_minutes,price" in content

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    @patch("src.handlers.bulk_import.export_services")
    async def test_export_services_empty(
        self, mock_export, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        mock_export.return_value = ""
        session = AsyncMock()
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = ["services"]

        await cmd_export(mock_update, mock_context)
        mock_export.assert_awaited_once_with(session, 1)
        mock_update.message.reply_text.assert_awaited_once_with("Nema usluga za export.")
        mock_update.message.reply_document.assert_not_called()


class TestCmdImportLogExtended:
    @patch("src.handlers.bulk_import.load_config")
    async def test_no_sessionmaker(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.bot_data = {"_bot_id": "test_bot"}
        await cmd_import_log(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: baza nije dostupna.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_owner_not_found(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = None
        await cmd_import_log(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: vlasnik nije pronadjen.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_no_logs(self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        session = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute.return_value = result
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_import_log(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Nema istorije importa.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_with_logs(self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1

        log_completed = MagicMock()
        log_completed.id = 1
        log_completed.status = "completed"
        log_completed.filename = "data.csv"
        log_completed.format = "csv"
        log_completed.imported_employees = 3
        log_completed.imported_schedules = 5
        log_completed.mode = "merge"
        log_completed.strict_mode = True
        log_completed.created_at.strftime.return_value = "01.01.2024 12:00"

        log_failed = MagicMock()
        log_failed.id = 2
        log_failed.status = "failed"
        log_failed.filename = "bad.csv"
        log_failed.format = "json"
        log_failed.imported_employees = 0
        log_failed.imported_schedules = 0
        log_failed.mode = "merge"
        log_failed.strict_mode = True
        log_failed.created_at.strftime.return_value = "02.01.2024 12:00"

        log_rolled_back = MagicMock()
        log_rolled_back.id = 3
        log_rolled_back.status = "rolled_back"
        log_rolled_back.filename = "old.csv"
        log_rolled_back.format = "csv"
        log_rolled_back.imported_employees = 2
        log_rolled_back.imported_schedules = 4
        log_rolled_back.mode = "replace"
        log_rolled_back.strict_mode = False
        log_rolled_back.created_at.strftime.return_value = "03.01.2024 12:00"

        session = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = [log_completed, log_failed, log_rolled_back]
        session.execute.return_value = result
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_import_log(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        msg = mock_update.message.reply_text.call_args[0][0]
        assert "Istorija importa" in msg
        assert "#1" in msg
        assert "#2" in msg
        assert "#3" in msg


class TestCmdUndoImportExtended:
    @patch("src.handlers.bulk_import.load_config")
    async def test_no_args(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = []
        await cmd_undo_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Koristi: /ponisti_import <id_importa>"
        )

    @patch("src.handlers.bulk_import.load_config")
    async def test_invalid_arg(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["abc"]
        await cmd_undo_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("ID mora biti broj.")

    @patch("src.handlers.bulk_import.load_config")
    async def test_no_sessionmaker(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["1"]
        mock_context.bot_data = {"_bot_id": "test_bot"}
        await cmd_undo_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: baza nije dostupna.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_owner_not_found(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = None
        mock_context.args = ["1"]
        await cmd_undo_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: vlasnik nije pronadjen.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_log_not_found(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        mock_context.args = ["99"]

        session = AsyncMock()
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute.return_value = result
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_undo_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Import #99 nije pronadjen.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_already_rolled_back(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        mock_context.args = ["1"]

        log = MagicMock()
        log.id = 1
        log.status = "rolled_back"

        session = AsyncMock()
        result = MagicMock()
        result.scalar_one_or_none.return_value = log
        session.execute.return_value = result
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_undo_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Import #1 je vec ponisten.")

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    @patch("src.handlers.bulk_import.undo_import_async")
    async def test_successful_undo(
        self, mock_undo, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        mock_context.args = ["5"]
        mock_undo.return_value = 3

        log = MagicMock()
        log.id = 5
        log.status = "completed"

        session = AsyncMock()
        result = MagicMock()
        result.scalar_one_or_none.return_value = log
        session.execute.return_value = result
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_undo_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Import #5 ponisten.\nVraceno 3 zaposlenih."
        )


class TestExportBulkQueryOptimization:
    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_exactly_three_queries_for_multiple_employees(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1

        emps = []
        for i in range(5):
            e = MagicMock()
            e.id = 10 + i
            e.name = f"Emp{i}"
            e.telegram_id = 1000 + i
            e.phone = f"555-000{i}"
            e.is_active = True
            emps.append(e)

        schedules = []
        for e in emps:
            for day in range(3):
                s = MagicMock()
                s.employee_id = e.id
                s.day_of_week = day
                s.start_time.strftime.return_value = "09:00"
                s.end_time.strftime.return_value = "17:00"
                schedules.append(s)

        svc_rows = [(e.id, f"svc_{e.id}") for e in emps]

        session = AsyncMock()
        call_count = 0

        async def execute_side_effect(*args, **kwargs):
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                r = MagicMock()
                r.scalars.return_value.all.return_value = emps
                call_count += 1
                return r
            elif call_count == 1:
                r = MagicMock()
                r.scalars.return_value.all.return_value = schedules
                call_count += 1
                return r
            elif call_count == 2:
                r = MagicMock()
                r.all.return_value = svc_rows
                call_count += 1
                return r
            return result

        session.execute = MagicMock(side_effect=execute_side_effect)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = []

        await cmd_export(mock_update, mock_context)

        assert session.execute.call_count == 3
        mock_update.message.reply_document.assert_awaited_once()

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_services_grouped_correctly_per_employee(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1

        emp_a = MagicMock()
        emp_a.id = 10
        emp_a.name = "Ana"
        emp_a.telegram_id = 111
        emp_a.phone = "111"
        emp_a.is_active = True

        emp_b = MagicMock()
        emp_b.id = 20
        emp_b.name = "Bojan"
        emp_b.telegram_id = 222
        emp_b.phone = "222"
        emp_b.is_active = True

        svc_rows = [
            (10, "sisanje"),
            (10, "farbanje"),
            (20, "manikir"),
        ]

        session = AsyncMock()
        call_count = 0

        async def execute_side_effect(*args, **kwargs):
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                r = MagicMock()
                r.scalars.return_value.all.return_value = [emp_a, emp_b]
                call_count += 1
                return r
            elif call_count == 1:
                r = MagicMock()
                r.scalars.return_value.all.return_value = []
                call_count += 1
                return r
            elif call_count == 2:
                r = MagicMock()
                r.all.return_value = svc_rows
                call_count += 1
                return r
            return result

        session.execute = MagicMock(side_effect=execute_side_effect)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = ["json"]

        await cmd_export(mock_update, mock_context)

        call_kwargs = mock_update.message.reply_document.call_args.kwargs
        doc_io = call_kwargs["document"]
        doc_bytes = doc_io.read()
        import json

        data = json.loads(doc_bytes.decode("utf-8"))

        ana = next(d for d in data if d["name"] == "Ana")
        bojan = next(d for d in data if d["name"] == "Bojan")
        assert set(ana["services"]) == {"sisanje", "farbanje"}
        assert bojan["services"] == ["manikir"]

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_csv_output_format_preserved(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1

        emp = MagicMock()
        emp.id = 10
        emp.name = "Marko"
        emp.telegram_id = 12345
        emp.phone = "555-0100"
        emp.is_active = True

        schedule = MagicMock()
        schedule.employee_id = 10
        schedule.day_of_week = 0
        schedule.start_time.strftime.return_value = "09:00"
        schedule.end_time.strftime.return_value = "17:00"

        session = AsyncMock()
        call_count = 0

        async def execute_side_effect(*args, **kwargs):
            nonlocal call_count
            result = MagicMock()
            if call_count == 0:
                r = MagicMock()
                r.scalars.return_value.all.return_value = [emp]
                call_count += 1
                return r
            elif call_count == 1:
                r = MagicMock()
                r.scalars.return_value.all.return_value = [schedule]
                call_count += 1
                return r
            elif call_count == 2:
                r = MagicMock()
                r.all.return_value = [(10, "sisanje")]
                call_count += 1
                return r
            return result

        session.execute = MagicMock(side_effect=execute_side_effect)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.args = []

        await cmd_export(mock_update, mock_context)

        call_kwargs = mock_update.message.reply_document.call_args.kwargs
        doc_io = call_kwargs["document"]
        content = doc_io.read().decode("utf-8")
        lines = [line.strip() for line in content.strip().splitlines()]
        assert lines[0] == "name,telegram_id,phone,day,start_time,end_time,services"
        assert "Marko" in lines[1]
        assert "12345" in lines[1]
        assert "09:00" in lines[1]
        assert "17:00" in lines[1]
        assert "sisanje" in lines[1]


class TestHandleImportFileByType:
    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_handle_import_file_promotions_validates_and_confirms(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        doc = MagicMock(spec=Document)
        doc.file_name = "promo.csv"
        file = AsyncMock()
        file.download_as_bytearray.return_value = (
            b"title,start_date,end_date,discount_type,discount_value,services\n"
            b"Letnja,01.08.2026,31.08.2026,procenat,10,Sisanje"
        )
        doc.get_file = AsyncMock(return_value=file)
        mock_update.message.document = doc
        mock_context.user_data["_import_type"] = "promotions"

        svc = MagicMock()
        svc.name = "Sisanje"
        session = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = [svc]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        with patch("src.services.importer.validate_promotion_rows", return_value=([{}], [])):
            from src.handlers.bulk_import import handle_import_file

            await handle_import_file(mock_update, mock_context)

        assert mock_context.user_data["import_data"]["owner_id"] == 1
        assert mock_context.user_data["import_data"]["format"] == "csv"
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Promocija" in args
        kb = mock_update.message.reply_text.call_args.kwargs["reply_markup"]
        flat = [b for row in kb.inline_keyboard for b in row]
        cbs = [b.callback_data for b in flat]
        assert "import_confirm" in cbs
        assert "import_cancel" in cbs

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_handle_import_file_services_validates_and_confirms(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        doc = MagicMock(spec=Document)
        doc.file_name = "services.csv"
        file = AsyncMock()
        file.download_as_bytearray.return_value = b"name,duration_minutes,price\nFarbanje,60,25"
        doc.get_file = AsyncMock(return_value=file)
        mock_update.message.document = doc
        mock_context.user_data["_import_type"] = "services"

        session = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        with patch("src.services.importer.validate_service_rows", return_value=([{}], [])):
            from src.handlers.bulk_import import handle_import_file

            await handle_import_file(mock_update, mock_context)

        assert mock_context.user_data["import_data"]["owner_id"] == 1
        assert mock_context.user_data["import_data"]["format"] == "csv"
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Usluga" in args
        kb = mock_update.message.reply_text.call_args.kwargs["reply_markup"]
        flat = [b for row in kb.inline_keyboard for b in row]
        cbs = [b.callback_data for b in flat]
        assert "import_confirm" in cbs
        assert "import_cancel" in cbs

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_handle_import_file_promotions_shows_errors(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        doc = MagicMock(spec=Document)
        doc.file_name = "promo.csv"
        file = AsyncMock()
        file.download_as_bytearray.return_value = (
            b"title,start_date,end_date,discount_type,discount_value,services\n"
            b"Letnja,01.08.2026,31.08.2026,procenat,10,Sisanje"
        )
        doc.get_file = AsyncMock(return_value=file)
        mock_update.message.document = doc
        mock_context.user_data["_import_type"] = "promotions"

        session = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        with patch(
            "src.services.importer.validate_promotion_rows",
            return_value=([], [{"row": 1, "field": "title", "value": "", "message": "Obavezno"}]),
        ):
            from src.handlers.bulk_import import handle_import_file

            await handle_import_file(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Pronadjeno 1 greske" in args
        assert "import_data" not in mock_context.user_data

    @patch("src.handlers.bulk_import.load_config")
    @patch("src.handlers.bulk_import._get_owner_db_id")
    async def test_handle_import_file_promotions_uses_real_validator(
        self, mock_get_owner, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_get_owner.return_value = 1
        doc = MagicMock(spec=Document)
        doc.file_name = "promo.csv"
        file = AsyncMock()
        file.download_as_bytearray.return_value = (
            b"title,start_date,end_date,discount_type,discount_value,services\n"
            b"Letnja,01.08.2027,31.08.2027,procenat,10,Sisanje"
        )
        doc.get_file = AsyncMock(return_value=file)
        mock_update.message.document = doc
        mock_context.user_data["_import_type"] = "promotions"

        svc = MagicMock()
        svc.name = "Sisanje"
        session = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = [svc]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        from src.handlers.bulk_import import handle_import_file

        await handle_import_file(mock_update, mock_context)

        rows = mock_context.user_data["import_data"]["rows"]
        assert len(rows) == 1
        assert rows[0]["title"] == "Letnja"
        assert rows[0]["discount_type"] == "percent"
        assert rows[0]["services"] == ["Sisanje"]
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Promocija: 1" in args


class TestDoImportByType:
    @patch("src.handlers.bulk_import.load_config")
    async def test_do_import_promotions_uses_sync_session(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        query = AsyncMock()
        mock_context.user_data = {
            "_import_type": "promotions",
            "import_data": {"rows": [{"title": "Letnja"}], "owner_id": 1, "filename": "promo.csv"},
        }

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.commit = AsyncMock()
        log = MagicMock()
        log.imported_promotions = 2
        session.run_sync = AsyncMock(return_value=log)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with patch("src.services.importer.import_promotion_rows", return_value=log) as mock_import:
            from src.handlers.bulk_import import _do_import

            await _do_import(query, mock_context, mode="merge", strict=True)

        session.run_sync.assert_awaited_once_with(
            mock_import, [{"title": "Letnja"}], 1, filename="promo.csv"
        )
        session.commit.assert_awaited_once()
        query.edit_message_text.assert_awaited_once_with("Promocija dodato: 2")
        assert "import_data" not in mock_context.user_data

    @patch("src.handlers.bulk_import.load_config")
    async def test_do_import_services_uses_sync_session(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        query = AsyncMock()
        mock_context.user_data = {
            "_import_type": "services",
            "import_data": {"rows": [{"name": "Farbanje"}], "owner_id": 1, "filename": "svc.csv"},
        }

        session = AsyncMock()
        session.__aenter__.return_value = session
        session.commit = AsyncMock()
        log = MagicMock()
        log.imported_services = 3
        session.run_sync = AsyncMock(return_value=log)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with patch("src.services.importer.import_service_rows", return_value=log) as mock_import:
            from src.handlers.bulk_import import _do_import

            await _do_import(query, mock_context, mode="merge", strict=True)

        session.run_sync.assert_awaited_once_with(
            mock_import, [{"name": "Farbanje"}], 1, filename="svc.csv"
        )
        session.commit.assert_awaited_once()
        query.edit_message_text.assert_awaited_once_with("Usluga dodato: 3")
        assert "import_data" not in mock_context.user_data
