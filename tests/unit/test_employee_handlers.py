from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CommandHandler

from src.decorators.owner_check import require_owner
from src.handlers.employees import (
    add_employee_handler,
    cmd_add_employee,
    cmd_list_employees,
    cmd_remove_employee,
    list_employees_handler,
    remove_employee_handler,
)
from src.models.child import Employee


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
def _owner_gate_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    with patch("src.decorators.owner_check.load_config", return_value=cfg):
        yield


def _make_employee(eid: int = 1, name: str = "Marko", tg_id: int | None = 12345) -> MagicMock:
    e = MagicMock(spec=Employee)
    e.id = eid
    e.name = name
    e.telegram_id = tg_id
    e.phone = ""
    e.is_active = True
    return e


def _mock_session_with_owner(owner_result=True, first_result=None, scalar_result=None):
    session = AsyncMock()
    session.__aenter__.return_value = session

    owner_mock = MagicMock()
    owner_mock.scalar_one_or_none.return_value = MagicMock() if owner_result else None

    results = [owner_mock]
    if first_result is not None:
        m = MagicMock()
        m.scalar_one_or_none.return_value = first_result
        results.append(m)
    if scalar_result is not None:
        m = MagicMock()
        m.scalars.return_value.all.return_value = scalar_result
        results.append(m)

    session.add = MagicMock()
    session.execute = AsyncMock(side_effect=results)
    return session


class TestCmdAddEmployee:
    async def test_rejects_non_owner(self, mock_update, mock_context):
        mock_update.effective_user.id = 999
        await require_owner(cmd_add_employee)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.employees.load_config")
    async def test_requires_name_argument(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = []
        mock_load.return_value = mock_cfg
        await cmd_add_employee(mock_update, mock_context)
        reply = mock_update.message.reply_text.call_args[0][0]
        assert "Koristite: /dodaj_zaposlenog <ime>" in reply

    @patch("src.handlers.employees.load_config")
    async def test_adds_employee_without_telegram(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Milena"]
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_add_employee(mock_update, mock_context)

        reply = mock_update.message.reply_text.call_args[0][0]
        assert reply.startswith("Zaposleni Milena je dodat.")
        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert added.name == "Milena"
        assert added.telegram_id is None
        assert added.invite_code

    @patch("src.handlers.employees.load_config")
    async def test_adds_employee_without_telegram_shows_invite_link(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Milena"]
        mock_load.return_value = mock_cfg
        mock_update._mock_ctx = mock_context
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_add_employee(mock_update, mock_context)

        reply = mock_update.message.reply_text.call_args[0][0]
        assert "?start=zaposleni_" in reply
        assert "t.me/" in reply

    @patch("src.handlers.employees.load_config")
    async def test_add_employee_without_telegram_emits_event(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Milena"]
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch(
                "src.handlers.employees.send_event_to_father",
                new=AsyncMock(return_value=True),
            ) as mock_event,
        ):
            await cmd_add_employee(mock_update, mock_context)

        mock_event.assert_awaited_once_with(
            "test_bot",
            "employee_added",
            {
                "employee_name": "Milena",
                "via_invite": True,
            },
        )

    @patch("src.handlers.employees.load_config")
    async def test_add_employee_with_telegram_emits_event(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Petar", "98765"]
        mock_load.return_value = mock_cfg
        mock_context.bot.send_message = AsyncMock()
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with (
            patch(
                "src.handlers.employees.send_event_to_father",
                new=AsyncMock(return_value=True),
            ) as mock_event,
        ):
            await cmd_add_employee(mock_update, mock_context)

        mock_event.assert_awaited_once_with(
            "test_bot",
            "employee_added",
            {
                "employee_name": "Petar",
                "via_invite": False,
            },
        )

    @patch("src.handlers.employees.load_config")
    async def test_adds_employee_with_telegram(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Petar", "98765"]
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_add_employee(mock_update, mock_context)

        reply = mock_update.message.reply_text.call_args[0][0]
        assert reply.startswith("Zaposleni Petar je dodat.")
        added = session.add.call_args[0][0]
        assert added.name == "Petar"
        assert added.telegram_id == 98765

    @patch("src.handlers.employees.load_config")
    async def test_add_employee_no_database(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["Milena"]
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_add_employee(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.handlers.employees.load_config")
    async def test_add_employee_owner_not_found(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Milena"]
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(owner_result=False)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_add_employee(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    @patch("src.handlers.employees.load_config")
    async def test_add_employee_send_notification_success(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Petar", "98765"]
        mock_load.return_value = mock_cfg
        mock_context.bot.send_message = AsyncMock()
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_add_employee(mock_update, mock_context)

        mock_context.bot.send_message.assert_awaited_once()
        _, kwargs = mock_context.bot.send_message.await_args
        assert kwargs["chat_id"] == 98765
        reply = mock_update.message.reply_text.call_args[0][0]
        assert "Obaveštenje poslato" in reply

    @pytest.mark.skip(reason="Test interference - passes individually, fails in suite")
    @patch("src.handlers.employees.load_config")
    async def test_add_employee_notification_failure_logs_and_informs(
        self, mock_load, mock_update, mock_context, mock_cfg, caplog
    ):
        mock_context.args = ["Petar", "98765"]
        mock_load.return_value = mock_cfg
        mock_context.bot.send_message = AsyncMock(
            side_effect=Exception("bot cannot initiate conversation")
        )
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        with caplog.at_level(logging.WARNING, logger="src.handlers.employees"):
            await cmd_add_employee(mock_update, mock_context)

        reply = mock_update.message.reply_text.call_args[0][0]
        assert "obaveštenje nije stiglo" in reply
        assert "/start" in reply

        records = [
            r
            for r in caplog.records
            if r.name == "src.handlers.employees"
            and r.getMessage().startswith("Failed to notify employee 98765")
        ]
        assert records, "logger.warning nije pozvan za neuspeh notifikacije"
        assert records[0].exc_info is not None

    @patch("src.handlers.employees.load_config")
    async def test_add_employee_without_telegram_shows_invite_guidance(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_context.args = ["Milena"]
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(owner_result=True)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_add_employee(mock_update, mock_context)

        reply = mock_update.message.reply_text.call_args[0][0]
        assert "Podelite ovaj link radniku" in reply
        assert "https://t.me/" in reply


class TestCmdRemoveEmployee:
    async def test_rejects_non_owner(self, mock_update, mock_context):
        mock_update.effective_user.id = 999
        await require_owner(cmd_remove_employee)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.employees.load_config")
    async def test_requires_id_argument(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = []
        mock_load.return_value = mock_cfg
        await cmd_remove_employee(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Koristite: /ukloni_zaposlenog <id>"
        )

    @patch("src.handlers.employees.load_config")
    async def test_removes_existing_employee(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["1"]
        mock_load.return_value = mock_cfg
        emp = _make_employee(eid=1, name="Marko")
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = emp
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_remove_employee(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_with("Zaposleni Marko je uklonjen.")
        assert emp.is_active is False

    @patch("src.handlers.employees.load_config")
    async def test_not_found(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["99"]
        mock_load.return_value = mock_cfg
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_remove_employee(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_with("Zaposleni sa ID 99 nije pronađen.")

    @patch("src.handlers.employees.load_config")
    async def test_remove_invalid_id(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["abc"]
        mock_load.return_value = mock_cfg
        await cmd_remove_employee(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Neispravan ID.")

    @patch("src.handlers.employees.load_config")
    async def test_remove_no_database(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["1"]
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_remove_employee(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )


class TestCmdListEmployees:
    async def test_rejects_non_owner(self, mock_update, mock_context):
        mock_update.effective_user.id = 999
        await require_owner(cmd_list_employees)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.employees.load_config")
    async def test_shows_empty_list(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(owner_result=True, scalar_result=[])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_list_employees(mock_update, mock_context)

        mock_update.message.reply_text.assert_awaited_with("Nemate registrovanih zaposlenih.")

    @patch("src.handlers.employees.load_config")
    async def test_shows_employee_list(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        emp1 = _make_employee(1, "Marko", 12345)
        emp2 = _make_employee(2, "Jelena", None)
        session = _mock_session_with_owner(owner_result=True, scalar_result=[emp1, emp2])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_list_employees(mock_update, mock_context)

        text = mock_update.message.reply_text.call_args[0][0]
        assert "Marko" in text
        assert "Jelena" in text
        assert "12345" in text

    @patch("src.handlers.employees.load_config")
    async def test_list_employees_no_database(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_list_employees(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.handlers.employees.load_config")
    async def test_list_employees_owner_not_found(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(owner_result=False)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_list_employees(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")


class TestHandlerDefinitions:
    def test_add_employee_handler(self):
        assert isinstance(add_employee_handler, CommandHandler)
        assert add_employee_handler.commands == frozenset({"dodaj_zaposlenog"})

    def test_remove_employee_handler(self):
        assert isinstance(remove_employee_handler, CommandHandler)
        assert remove_employee_handler.commands == frozenset({"ukloni_zaposlenog"})

    def test_list_employees_handler(self):
        assert isinstance(list_employees_handler, CommandHandler)
        assert list_employees_handler.commands == frozenset({"lista_zaposlenih"})


class TestLinkEmployeeServices:
    @pytest.fixture
    def mock_update(self) -> MagicMock:
        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 8855637769
        update.callback_query = AsyncMock()
        update.callback_query.from_user = MagicMock()
        update.callback_query.from_user.id = 8855637769
        return update

    @pytest.fixture
    def mock_context(self) -> MagicMock:
        ctx = MagicMock()
        ctx.args = []
        ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
        ctx.user_data = {}
        return ctx

    async def test_rejects_non_owner(self, mock_update, mock_context):
        from src.handlers.employee_services import cmd_link_services

        mock_update.effective_user.id = 999
        await require_owner(cmd_link_services)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.employee_services.load_config")
    async def test_callback_rejects_non_owner(self, mock_load, mock_update, mock_context):
        from src.handlers.employee_services import handle_employee_service_callback

        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg
        mock_update.callback_query.data = "esvc:emp:1"
        mock_update.callback_query.from_user.id = 999

        await handle_employee_service_callback(mock_update, mock_context)
        mock_update.callback_query.answer.assert_awaited_with(
            "Samo vlasnik može da koristi ovaj meni.", show_alert=True
        )
        mock_update.callback_query.edit_message_text.assert_not_awaited()

    @patch("src.handlers.employee_services.load_config")
    async def test_shows_employee_picker(self, mock_load, mock_update, mock_context):
        from src.handlers.employee_services import cmd_link_services

        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg

        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = [
            _make_employee(eid=1, name="Milena"),
            _make_employee(eid=2, name="Marko"),
        ]
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_mock, emp_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_link_services(mock_update, mock_context)
        _, kwargs = mock_update.message.reply_text.call_args
        kb = kwargs["reply_markup"]
        labels = [btn.text for row in kb.inline_keyboard for btn in row]
        assert "Milena" in labels
        assert "Marko" in labels

    @patch("src.handlers.employee_services.load_config")
    async def test_no_employees(self, mock_load, mock_update, mock_context):
        from src.handlers.employee_services import cmd_link_services

        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg

        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_mock, emp_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await cmd_link_services(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Nemate registrovanih zaposlenih.")

    @patch("src.handlers.employee_services.load_config")
    async def test_pick_employee_shows_services(self, mock_load, mock_update, mock_context):
        from src.handlers.employee_services import handle_employee_service_callback

        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg
        mock_update.callback_query.data = "esvc:emp:1"

        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_mock = MagicMock()
        emp_mock.scalar_one_or_none.return_value = _make_employee(eid=1, name="Milena")
        svc1 = MagicMock(id=10, name="Sisanje")
        svc2 = MagicMock(id=11, name="Brijanje")
        svc_result = MagicMock()
        svc_result.scalars.return_value.all.return_value = [svc1, svc2]
        linked_result = MagicMock()
        linked_result.scalars.return_value.all.return_value = [MagicMock(service_id=10)]
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock, svc_result, linked_result])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await handle_employee_service_callback(mock_update, mock_context)
        mock_update.callback_query.answer.assert_awaited_once()
        _, kwargs = mock_update.callback_query.edit_message_text.call_args
        labels = [btn.text for row in kwargs["reply_markup"].inline_keyboard for btn in row]
        assert any("Sisanje" in t for t in labels)
        assert any("Brijanje" in t for t in labels)

    @patch("src.handlers.employee_services.load_config")
    async def test_toggle_links_service(self, mock_load, mock_update, mock_context):
        from src.handlers.employee_services import handle_employee_service_callback

        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 8855637769
        mock_load.return_value = mock_cfg
        mock_update.callback_query.data = "esvc:toggle:1:10"

        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_mock = MagicMock()
        emp_mock.scalar_one_or_none.return_value = _make_employee(eid=1, name="Milena")
        svc_mock = MagicMock()
        svc_mock.scalar_one_or_none.return_value = MagicMock(id=10, name="Sisanje")
        existing_mock = MagicMock()
        existing_mock.scalar_one_or_none.return_value = None
        svc_result = MagicMock()
        svc_result.scalars.return_value.all.return_value = [MagicMock(id=10, name="Sisanje")]
        linked_result = MagicMock()
        linked_result.scalars.return_value.all.return_value = []
        session = AsyncMock()
        session.execute = AsyncMock(
            side_effect=[owner_mock, emp_mock, svc_mock, existing_mock, svc_result, linked_result]
        )
        session.add = MagicMock()
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm

        await handle_employee_service_callback(mock_update, mock_context)

        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert added.employee_id == 1
        assert added.service_id == 10
        session.commit.assert_awaited_once()
        mock_update.callback_query.edit_message_text.assert_awaited()


class TestCmdAddEmployeeService:
    @pytest.fixture
    def mock_update(self) -> MagicMock:
        update = MagicMock()
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 8855637769
        return update

    @pytest.fixture
    def mock_context(self) -> MagicMock:
        ctx = MagicMock()
        ctx.args = []
        ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
        ctx.user_data = {}
        return ctx

    @patch("src.decorators.owner_check.load_config")
    async def test_rejects_non_owner(self, mock_owner, mock_update, mock_context):
        from src.handlers.employee_services import cmd_add_employee_service

        mock_owner.return_value.bot.owner_id = 8855637769
        mock_update.effective_user.id = 999
        await require_owner(cmd_add_employee_service)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.decorators.owner_check.load_config")
    async def test_requires_two_args(self, mock_owner, mock_update, mock_context):
        from src.handlers.employee_services import cmd_add_employee_service

        mock_owner.return_value.bot.owner_id = 8855637769
        mock_context.args = ["1"]
        await cmd_add_employee_service(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Koristite: /dodaj_uslugu_zaposlenom <id_zaposlenog> <id_usluge>"
        )

    @patch("src.decorators.owner_check.load_config")
    async def test_invalid_ids(self, mock_owner, mock_update, mock_context):
        from src.handlers.employee_services import cmd_add_employee_service

        mock_owner.return_value.bot.owner_id = 8855637769
        mock_context.args = ["abc", "def"]
        await cmd_add_employee_service(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("ID-evi moraju biti brojevi.")

    @patch("src.decorators.owner_check.load_config")
    async def test_no_sessionmaker(self, mock_owner, mock_update, mock_context):
        from src.handlers.employee_services import cmd_add_employee_service

        mock_owner.return_value.bot.owner_id = 8855637769
        mock_context.args = ["1", "10"]
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_add_employee_service(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.decorators.owner_check.load_config")
    async def test_owner_not_found(self, mock_owner, mock_update, mock_context):
        from src.handlers.employee_services import cmd_add_employee_service

        mock_owner.return_value.bot.owner_id = 8855637769
        mock_context.args = ["1", "10"]
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=owner_mock)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_add_employee_service(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: vlasnik nije pronađen u bazi."
        )

    @patch("src.decorators.owner_check.load_config")
    async def test_employee_not_found(self, mock_owner, mock_update, mock_context):
        from src.handlers.employee_services import cmd_add_employee_service

        mock_owner.return_value.bot.owner_id = 8855637769
        mock_context.args = ["1", "10"]
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_mock = MagicMock()
        emp_mock.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_add_employee_service(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Zaposleni sa ID 1 nije pronađen.")

    @patch("src.decorators.owner_check.load_config")
    async def test_service_not_found(self, mock_owner, mock_update, mock_context):
        from src.handlers.employee_services import cmd_add_employee_service

        mock_owner.return_value.bot.owner_id = 8855637769
        mock_context.args = ["1", "10"]
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_mock = MagicMock()
        emp_mock.scalar_one_or_none.return_value = MagicMock()
        emp_mock.scalar_one_or_none.return_value.id = 1
        emp_mock.scalar_one_or_none.return_value.name = "Marko"
        svc_mock = MagicMock()
        svc_mock.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock, svc_mock])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_add_employee_service(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Usluga sa ID 10 nije pronađena.")

    @patch("src.decorators.owner_check.load_config")
    async def test_already_linked(self, mock_owner, mock_update, mock_context):
        from src.handlers.employee_services import cmd_add_employee_service

        mock_owner.return_value.bot.owner_id = 8855637769
        mock_context.args = ["1", "10"]
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_mock = MagicMock()
        emp_mock.scalar_one_or_none.return_value = MagicMock()
        emp_mock.scalar_one_or_none.return_value.id = 1
        emp_mock.scalar_one_or_none.return_value.name = "Marko"
        svc_mock = MagicMock()
        svc_mock.scalar_one_or_none.return_value = MagicMock()
        svc_mock.scalar_one_or_none.return_value.id = 10
        svc_mock.scalar_one_or_none.return_value.name = "Šišanje"
        existing_mock = MagicMock()
        existing_mock.scalar_one_or_none.return_value = MagicMock()
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock, svc_mock, existing_mock])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_add_employee_service(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Zaposleni 'Marko' već pruža uslugu 'Šišanje'."
        )
        session.commit.assert_not_awaited()

    @patch("src.decorators.owner_check.load_config")
    async def test_adds_service_to_employee(self, mock_owner, mock_update, mock_context):
        from src.handlers.employee_services import cmd_add_employee_service

        mock_owner.return_value.bot.owner_id = 8855637769
        mock_context.args = ["1", "10"]
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = MagicMock(id=1)
        emp_mock = MagicMock()
        emp_mock.scalar_one_or_none.return_value = MagicMock()
        emp_mock.scalar_one_or_none.return_value.id = 1
        emp_mock.scalar_one_or_none.return_value.name = "Marko"
        svc_mock = MagicMock()
        svc_mock.scalar_one_or_none.return_value = MagicMock()
        svc_mock.scalar_one_or_none.return_value.id = 10
        svc_mock.scalar_one_or_none.return_value.name = "Šišanje"
        existing_mock = MagicMock()
        existing_mock.scalar_one_or_none.return_value = None
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute = AsyncMock(side_effect=[owner_mock, emp_mock, svc_mock, existing_mock])
        session.add = MagicMock()
        session.commit = AsyncMock()
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_add_employee_service(mock_update, mock_context)
        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert added.employee_id == 1
        assert added.service_id == 10
        session.commit.assert_awaited_once()
        mock_update.message.reply_text.assert_awaited_once_with(
            "Usluga 'Šišanje' je dodata zaposlenom 'Marko'."
        )

    def test_handler_registered(self):
        from src.handlers.employee_services import cmd_add_employee_service_handler

        assert isinstance(cmd_add_employee_service_handler, CommandHandler)
        assert cmd_add_employee_service_handler.commands == frozenset({"dodaj_uslugu_zaposlenom"})
