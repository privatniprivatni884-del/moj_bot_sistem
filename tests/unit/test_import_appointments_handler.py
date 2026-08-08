from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CallbackQueryHandler, CommandHandler, MessageHandler

from src.decorators.owner_check import require_owner
from src.handlers.import_appointments import (
    _do_appointment_import,
    cmd_appointment_import_log,
    cmd_import_appointments,
    cmd_undo_appointment_import,
    handle_import_appointment_callback,
    handle_import_appointment_file,
)
from src.models.child import ImportAppointmentLog


@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock()
    update.message = AsyncMock()
    update.effective_user = MagicMock()
    update.effective_user.id = 8855637769
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.args = []
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    return cfg


@pytest.fixture(autouse=True)
def _mock_owner_id():
    with patch("src.handlers.import_appointments._get_owner_id", return_value=8855637769):
        yield


@pytest.fixture(autouse=True)
def _owner_gate_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    with patch("src.decorators.owner_check.load_config", return_value=cfg):
        yield


def _mock_query():
    query = MagicMock()
    query.answer = AsyncMock()
    query.edit_message_text = AsyncMock()
    return query


def _make_session():
    session = AsyncMock()
    session.__aenter__.return_value = session
    session.add = MagicMock()
    session.flush = AsyncMock()
    session.commit = AsyncMock()
    return session


def _mock_owner_query(session, owner_id=1):
    owner_result = MagicMock()
    owner_result.scalar_one_or_none.return_value = MagicMock(id=owner_id)
    session.execute.return_value = owner_result


class TestCmdImportAppointments:
    async def test_shows_import_menu(self, mock_update, mock_context):
        await cmd_import_appointments(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args
        kb = args.kwargs.get("reply_markup")
        cbs = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert set(cbs) == {
            "import_appointment_template_csv",
            "import_appointment_template_json",
            "import_appointment_help",
        }

    async def test_rejects_non_owner(self, mock_update, mock_context):
        mock_update.effective_user.id = 999
        await require_owner(cmd_import_appointments)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    def test_handler_registered(self):
        from src.handlers.import_appointments import cmd_import_appointments_handler

        assert isinstance(cmd_import_appointments_handler, CommandHandler)
        assert cmd_import_appointments_handler.commands == {"import_termini"}


class TestHandleImportAppointmentCallback:
    async def test_template_csv_sends_document(self, mock_context):
        query = _mock_query()
        query.data = "import_appointment_template_csv"
        update = MagicMock()
        update.callback_query = query
        query.message.reply_document = AsyncMock()
        await handle_import_appointment_callback(update, mock_context)
        query.answer.assert_awaited_once()
        query.message.reply_document.assert_awaited_once()
        args = query.message.reply_document.call_args.kwargs
        assert args["filename"] == "template_termini.csv"

    async def test_template_json_sends_document(self, mock_context):
        query = _mock_query()
        query.data = "import_appointment_template_json"
        update = MagicMock()
        update.callback_query = query
        query.message.reply_document = AsyncMock()
        await handle_import_appointment_callback(update, mock_context)
        query.message.reply_document.assert_awaited_once()
        assert query.message.reply_document.call_args.kwargs["filename"] == "template_termini.json"

    async def test_help_shows_instructions(self, mock_context):
        query = _mock_query()
        query.data = "import_appointment_help"
        update = MagicMock()
        update.callback_query = query
        await handle_import_appointment_callback(update, mock_context)
        query.edit_message_text.assert_awaited_once()
        assert "UTF-8" in query.edit_message_text.call_args[0][0]

    async def test_cancel_clears_state(self, mock_context):
        mock_context.user_data["import_appointment_data"] = {"rows": []}
        query = _mock_query()
        query.data = "import_appointment_cancel"
        update = MagicMock()
        update.callback_query = query
        await handle_import_appointment_callback(update, mock_context)
        assert "import_appointment_data" not in mock_context.user_data
        query.edit_message_text.assert_awaited_once_with("Import termina otkazan.")

    def test_handler_pattern(self):
        from src.handlers.import_appointments import handle_import_appointment_callback_handler

        assert isinstance(handle_import_appointment_callback_handler, CallbackQueryHandler)
        assert handle_import_appointment_callback_handler.pattern.pattern == r"^import_appointment_"


class TestHandleImportAppointmentFile:
    @patch("src.handlers.import_appointments._get_owner_id")
    async def test_rejects_non_owner(self, mock_owner, mock_update, mock_context):
        mock_owner.return_value = 999
        mock_update.effective_user.id = 123
        await handle_import_appointment_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_not_called()

    async def test_rejects_no_document(self, mock_update, mock_context):
        mock_update.message.document = None
        await handle_import_appointment_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Posalji dokument (CSV ili JSON fajl)."
        )

    @patch("src.handlers.import_appointments._get_owner_id")
    async def test_rejects_wrong_format(self, mock_owner, mock_update, mock_context):
        mock_owner.return_value = 8855637769
        mock_update.message.document = MagicMock()
        mock_update.message.document.file_name = "fajl.txt"
        await handle_import_appointment_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Podrzani formati: CSV (.csv) i JSON (.json)."
        )

    @patch("src.handlers.import_appointments._get_owner_id")
    async def test_rejects_no_sessionmaker(self, mock_owner, mock_update, mock_context):
        mock_owner.return_value = 8855637769
        mock_update.message.document = MagicMock()
        mock_update.message.document.file_name = "termini.csv"
        mock_context.bot_data["_sessionmaker"] = None
        await handle_import_appointment_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: baza nije dostupna.")

    @patch("src.handlers.import_appointments._get_owner_id")
    @patch("src.handlers.import_appointments._get_owner_db_id")
    async def test_rejects_owner_not_found(self, mock_db_id, mock_owner, mock_update, mock_context):
        mock_owner.return_value = 8855637769
        mock_db_id.return_value = None
        mock_update.message.document = MagicMock()
        mock_update.message.document.file_name = "termini.csv"
        sm = MagicMock()
        mock_context.bot_data["_sessionmaker"] = sm
        await handle_import_appointment_file(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: vlasnik nije pronadjen.")

    @patch("src.handlers.import_appointments._get_owner_db_id")
    @patch("src.handlers.import_appointments._get_owner_id")
    async def test_successful_csv_flow_shows_preview(
        self, mock_owner, mock_db_id, mock_update, mock_context
    ):
        mock_owner.return_value = 8855637769
        mock_db_id.return_value = 1
        doc = MagicMock()
        doc.file_name = "termini.csv"
        f = AsyncMock()
        f.download_as_bytearray.return_value = (
            "client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status\n"
            "Marko,,,Šišanje,Marko,2026-08-01,10:00,10:30,,,confirmed".encode("utf-8")
        )
        doc.get_file = AsyncMock(return_value=f)
        mock_update.message.document = doc

        session = _make_session()
        _mock_owner_query(session)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        with patch(
            "src.handlers.import_appointments.validate_appointment_rows",
            new=AsyncMock(
                return_value=([{"date": "2026-08-01", "service_name": "Šišanje"}], [], [])
            ),
        ):
            await handle_import_appointment_file(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args
        kb = args.kwargs.get("reply_markup")
        cbs = [b.callback_data for row in kb.inline_keyboard for b in row]
        assert cbs == ["import_appointment_confirm", "import_appointment_cancel"]
        assert "Validacija uspesna" in args[0][0]
        assert mock_context.user_data["import_appointment_data"]["format"] == "csv"

    @patch("src.handlers.import_appointments._get_owner_db_id")
    @patch("src.handlers.import_appointments._get_owner_id")
    async def test_validation_errors_reply(self, mock_owner, mock_db_id, mock_update, mock_context):
        mock_owner.return_value = 8855637769
        mock_db_id.return_value = 1
        doc = MagicMock()
        doc.file_name = "termini.csv"
        f = AsyncMock()
        f.download_as_bytearray.return_value = (
            "client_name,client_phone,client_telegram_id,service_name,employee_name,date,start_time,end_time,location,extra_data,status\n"
            "Marko,,,Nepostojeca,Marko,2026-08-01,10:00,10:30,,,confirmed".encode("utf-8")
        )
        doc.get_file = AsyncMock(return_value=f)
        mock_update.message.document = doc

        session = _make_session()
        _mock_owner_query(session)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        with patch(
            "src.handlers.import_appointments.validate_appointment_rows",
            new=AsyncMock(
                return_value=(
                    [],
                    [{"row": 2, "field": "date", "value": "abc", "message": "usluga ne postoji"}],
                    [],
                )
            ),
        ):
            await handle_import_appointment_file(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_once()
        assert "greske" in mock_update.message.reply_text.call_args[0][0].lower()

    def test_file_handler_registered(self):
        from src.handlers.import_appointments import import_appointment_file_handler

        assert isinstance(import_appointment_file_handler, MessageHandler)


class TestDoAppointmentImport:
    async def test_no_data(self, mock_context):
        query = _mock_query()
        mock_context.user_data["import_appointment_data"] = None
        await _do_appointment_import(query, mock_context)
        query.edit_message_text.assert_awaited_once_with(
            "Nema podataka za import. Pokreni /import_termini."
        )

    async def test_no_sessionmaker(self, mock_context):
        query = _mock_query()
        mock_context.user_data["import_appointment_data"] = {
            "rows": [],
            "owner_id": 1,
            "filename": "a.csv",
            "format": "csv",
        }
        mock_context.bot_data["_sessionmaker"] = None
        await _do_appointment_import(query, mock_context)
        query.edit_message_text.assert_awaited_once_with("Greska: baza nije dostupna.")

    async def test_success_import(self, mock_context):
        query = _mock_query()
        mock_context.user_data["import_appointment_data"] = {
            "rows": [{"client_name": "Marko"}],
            "owner_id": 1,
            "filename": "a.csv",
            "format": "csv",
        }
        session = _make_session()
        session.flush = AsyncMock()
        session.add = MagicMock()
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session

        # add mora postaviti log.id
        def _fake_add(obj):
            if isinstance(obj, ImportAppointmentLog):
                obj.id = 42
            return None

        session.add.side_effect = _fake_add
        mock_context.bot_data["_sessionmaker"] = sm

        with patch(
            "src.handlers.import_appointments.import_appointments",
            new=AsyncMock(return_value=([7, 8], [])),
        ):
            await _do_appointment_import(query, mock_context)

        query.edit_message_text.assert_awaited_once()
        assert "Uspesno uvezeno 2 termina" in query.edit_message_text.call_args[0][0]
        assert "import_appointment_data" not in mock_context.user_data

    async def test_import_with_errors(self, mock_context):
        query = _mock_query()
        mock_context.user_data["import_appointment_data"] = {
            "rows": [{"client_name": "Marko"}],
            "owner_id": 1,
            "filename": "a.csv",
            "format": "csv",
        }
        session = _make_session()

        def _fake_add(obj):
            if isinstance(obj, ImportAppointmentLog):
                obj.id = 42
            return None

        session.add.side_effect = _fake_add
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm

        with patch(
            "src.handlers.import_appointments.import_appointments",
            new=AsyncMock(
                return_value=(
                    [7],
                    [{"row": 2, "field": "date", "value": "abc", "message": "greska"}],
                )
            ),
        ):
            await _do_appointment_import(query, mock_context)

        txt = query.edit_message_text.call_args[0][0]
        assert "Import zavrsen sa greskama" in txt
        assert "Log ID: #42" in txt


class TestCmdAppointmentImportLog:
    async def test_rejects_non_owner(self, mock_update, mock_context):
        mock_update.effective_user.id = 999
        await require_owner(cmd_appointment_import_log)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_no_sessionmaker(self, mock_update, mock_context):
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_appointment_import_log(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: baza nije dostupna.")

    @patch("src.handlers.import_appointments._get_owner_db_id")
    async def test_no_logs(self, mock_db_id, mock_update, mock_context):
        mock_db_id.return_value = 1
        session = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.return_value = cm
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_appointment_import_log(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Nema istorije importa termina.")

    @patch("src.handlers.import_appointments._get_owner_db_id")
    async def test_shows_logs(self, mock_db_id, mock_update, mock_context):
        mock_db_id.return_value = 1
        log = MagicMock(spec=ImportAppointmentLog)
        log.id = 5
        log.filename = "termini.csv"
        log.format = "csv"
        log.status = "completed"
        log.imported_appointments = 3
        log.total_rows = 3
        log.created_at = MagicMock()
        log.created_at.strftime.return_value = "01.08.2026 10:00"
        session = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = [log]
        session.execute = AsyncMock(return_value=result)
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.return_value = cm
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_appointment_import_log(mock_update, mock_context)
        txt = mock_update.message.reply_text.call_args[0][0]
        assert "#5" in txt
        assert "3 termina od 3 redova" in txt

    def test_handler_registered(self):
        from src.handlers.import_appointments import cmd_appointment_import_log_handler

        assert isinstance(cmd_appointment_import_log_handler, CommandHandler)
        assert cmd_appointment_import_log_handler.commands == {"import_termini_log"}


class TestCmdUndoAppointmentImport:
    async def test_rejects_non_owner(self, mock_update, mock_context):
        mock_update.effective_user.id = 999
        await require_owner(cmd_undo_appointment_import)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_no_args(self, mock_update, mock_context):
        mock_context.args = []
        await cmd_undo_appointment_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Koristi: /ponisti_import_termina <id_importa>"
        )

    async def test_invalid_id(self, mock_update, mock_context):
        mock_context.args = ["abc"]
        await cmd_undo_appointment_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("ID mora biti broj.")

    async def test_no_sessionmaker(self, mock_update, mock_context):
        mock_context.args = ["5"]
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_undo_appointment_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greska: baza nije dostupna.")

    @patch("src.handlers.import_appointments.undo_import")
    async def test_not_found(self, mock_undo, mock_update, mock_context):
        mock_context.args = ["5"]
        mock_undo.return_value = 0
        sm = MagicMock()
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_undo_appointment_import(mock_update, mock_context)
        mock_undo.assert_awaited_once_with(5, sm)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Import #5 nije pronadjen ili je vec ponisten."
        )

    @patch("src.handlers.import_appointments.undo_import")
    async def test_success(self, mock_undo, mock_update, mock_context):
        mock_context.args = ["5"]
        mock_undo.return_value = 3
        sm = MagicMock()
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_undo_appointment_import(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Import #5 ponisten.\nObrisano 3 termina."
        )

    def test_handler_registered(self):
        from src.handlers.import_appointments import cmd_undo_appointment_import_handler

        assert isinstance(cmd_undo_appointment_import_handler, CommandHandler)
        assert cmd_undo_appointment_import_handler.commands == {"ponisti_import_termina"}
