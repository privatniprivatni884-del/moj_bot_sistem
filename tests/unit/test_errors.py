from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

from src.handlers.errors import format_error


class TestFormatError:
    def test_error_format_has_four_parts(self):
        msg = format_error(
            "Neispravan format.",
            "/dodaj_uslugu <naziv> <trajanje_min> <cena>",
            "/dodaj_uslugu Šišanje 30 1500",
        )
        assert "Neispravan format." in msg
        assert "Koristite: /dodaj_uslugu <naziv> <trajanje_min> <cena>" in msg
        assert "Primer: /dodaj_uslugu Šišanje 30 1500" in msg

    def test_error_without_example(self):
        msg = format_error("Neispravan format.", "/obrisi_usluga <id>")
        assert "Neispravan format." in msg
        assert "Koristite: /obrisi_usluga <id>" in msg
        assert "Primer:" not in msg

    def test_error_with_prerequisite(self):
        msg = format_error(
            "Nema usluga za povezivanje.",
            "/dodaj_uslugu_zaposlenom <id_zaposlenog> <id_usluge>",
            "/dodaj_uslugu_zaposlenom 1 2",
            "Prvo dodajte uslugu: /dodaj_uslugu <naziv> <min> <cena> (primer: /dodaj_uslugu Šišanje 30 1500), pa onda ponovo pokrenite ovu komandu.",
        )
        assert "Nema usluga za povezivanje." in msg
        assert "Koristite: /dodaj_uslugu_zaposlenom <id_zaposlenog> <id_usluge>" in msg
        assert "Primer: /dodaj_uslugu_zaposlenom 1 2" in msg
        assert "Prvo dodajte uslugu:" in msg


# Category: Usluge (Services)
class TestServicesErrorFormat:
    @patch("src.decorators.owner_check.load_config")
    async def test_add_service_invalid_format_uses_template(self, mock_load):
        from src.decorators.owner_check import require_owner
        from src.handlers.services import cmd_add_service

        mock_load.return_value = MagicMock()
        mock_load.return_value.bot.owner_id = 123456789

        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 123456789
        context = MagicMock()
        context.args = ["Test"]
        context.bot_data = {"_bot_id": "test", "_sessionmaker": None}

        await require_owner(cmd_add_service)(update, context)

        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan format." in msg
        assert "Koristite: /dodaj_uslugu" in msg
        assert "Primer: /dodaj_uslugu" in msg

    @patch("src.decorators.owner_check.load_config")
    async def test_remove_service_invalid_format_uses_template(self, mock_load):
        from src.decorators.owner_check import require_owner
        from src.handlers.services import cmd_remove_service

        mock_load.return_value = MagicMock()
        mock_load.return_value.bot.owner_id = 123456789

        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 123456789
        context = MagicMock()
        context.args = []
        context.bot_data = {"_bot_id": "test", "_sessionmaker": None}

        await require_owner(cmd_remove_service)(update, context)

        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan format." in msg
        assert "Koristite: /obrisi_usluga" in msg
        assert "Primer: /obrisi_usluga" in msg


# Category: Zaposleni (Employees)
class TestEmployeesErrorFormat:
    @patch("src.decorators.owner_check.load_config")
    async def test_add_employee_invalid_format_uses_template(self, mock_load):
        from src.decorators.owner_check import require_owner
        from src.handlers.employees import cmd_add_employee

        mock_load.return_value = MagicMock()
        mock_load.return_value.bot.owner_id = 123456789

        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 123456789
        context = MagicMock()
        context.args = []
        context.bot_data = {"_bot_id": "test", "_sessionmaker": None}

        await require_owner(cmd_add_employee)(update, context)

        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan format." in msg
        assert "Koristite: /dodaj_zaposlenog" in msg
        assert "Primer: /dodaj_zaposlenog" in msg


# Category: Raspored (Schedule)
class TestScheduleErrorFormat:
    @patch("src.decorators.owner_check.load_config")
    async def test_schedule_override_invalid_format_uses_template(self, mock_load):
        from src.decorators.owner_check import require_owner
        from src.handlers.schedule_overrides import cmd_modify_day

        mock_load.return_value = MagicMock()
        mock_load.return_value.bot.owner_id = 123456789

        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 123456789
        context = MagicMock()
        context.args = ["bad"]
        context.bot_data = {"_bot_id": "test", "_sessionmaker": None}

        await require_owner(cmd_modify_day)(update, context)

        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan format." in msg
        assert "Koristite: /izmeni_dan" in msg
        assert "Primer: /izmeni_dan" in msg


# Category: Uvoz (Import)
class TestImportErrorFormat:
    @patch("src.decorators.owner_check.load_config")
    async def test_import_appointments_invalid_format_uses_template(self, mock_load):
        from src.decorators.owner_check import require_owner
        from src.handlers.import_appointments import cmd_undo_appointment_import

        mock_load.return_value = MagicMock()
        mock_load.return_value.bot.owner_id = 123456789

        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 123456789
        context = MagicMock()
        context.args = []
        context.bot_data = {"_bot_id": "test", "_sessionmaker": None}

        await require_owner(cmd_undo_appointment_import)(update, context)

        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan format." in msg
        assert "Koristite: /ponisti_import_termina" in msg
        assert "Primer: /ponisti_import_termina" in msg


# Category: Blacklist
class TestBlacklistErrorFormat:
    @patch("src.decorators.owner_check.load_config")
    async def test_block_invalid_format_uses_template(self, mock_load):
        from src.decorators.owner_check import require_owner
        from src.handlers.blacklist import cmd_block

        mock_load.return_value = MagicMock()
        mock_load.return_value.bot.owner_id = 123456789

        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 123456789
        context = MagicMock()
        context.args = ["not_a_number"]
        context.bot_data = {"_bot_id": "test", "_sessionmaker": None}

        await require_owner(cmd_block)(update, context)

        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan ID." in msg
        assert "Koristite: /blokiraj" in msg
        assert "Primer:" in msg or "razlog" in msg


# Category: Klijenti (Clients)
class TestClientsErrorFormat:
    @patch("src.decorators.owner_check.load_config")
    async def test_client_invalid_format_uses_template(self, mock_load):
        from src.decorators.owner_check import require_owner
        from src.handlers.client_commands import cmd_client

        mock_load.return_value = MagicMock()
        mock_load.return_value.bot.owner_id = 123456789

        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 123456789
        context = MagicMock()
        context.args = []
        context.bot_data = {"_bot_id": "test", "_sessionmaker": None}

        await require_owner(cmd_client)(update, context)

        msg = update.message.reply_text.call_args[0][0]
        assert "Neispravan format." in msg
        assert "Koristite: /klijent" in msg
        assert "Primer: /klijent" in msg
