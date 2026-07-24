from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CommandHandler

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

    session.execute = AsyncMock(side_effect=results)
    return session


class TestCmdAddEmployee:
    async def test_rejects_non_owner(self, mock_update, mock_context):
        mock_update.effective_user.id = 999
        await cmd_add_employee(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.employees.load_config")
    async def test_requires_name_argument(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = []
        mock_load.return_value = mock_cfg
        await cmd_add_employee(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Koristite: /dodaj_zaposlenog <ime> [@telegram_id]"
        )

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

        mock_update.message.reply_text.assert_awaited_with("Zaposleni Milena je dodat.")
        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert added.name == "Milena"
        assert added.telegram_id is None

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

        mock_update.message.reply_text.assert_awaited_with("Zaposleni Petar je dodat.")
        added = session.add.call_args[0][0]
        assert added.name == "Petar"
        assert added.telegram_id == 98765

    @patch("src.handlers.employees.load_config")
    async def test_add_employee_no_database(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["Milena"]
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_add_employee(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")

    @patch("src.handlers.employees.load_config")
    async def test_add_employee_owner_not_found(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["Milena"]
        mock_load.return_value = mock_cfg
        session = _mock_session_with_owner(owner_result=False)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_add_employee(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")


class TestCmdRemoveEmployee:
    async def test_rejects_non_owner(self, mock_update, mock_context):
        mock_update.effective_user.id = 999
        await cmd_remove_employee(mock_update, mock_context)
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
        mock_update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")


class TestCmdListEmployees:
    async def test_rejects_non_owner(self, mock_update, mock_context):
        mock_update.effective_user.id = 999
        await cmd_list_employees(mock_update, mock_context)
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
        mock_update.message.reply_text.assert_awaited_once_with("Greška: baza podataka nije dostupna.")

    @patch("src.handlers.employees.load_config")
    async def test_list_employees_owner_not_found(self, mock_load, mock_update, mock_context, mock_cfg):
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
