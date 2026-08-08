from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CommandHandler

from src.decorators.owner_check import require_owner
from src.handlers.profile_completeness import (
    _build_employee_section,
    _build_owner_section,
    cmd_profile_completeness,
    profile_completeness_handler,
)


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
    cfg.bot.location = ""
    cfg.bot.schedule = []
    return cfg


@pytest.fixture(autouse=True)
def _owner_gate_cfg():
    cfg = MagicMock()
    cfg.bot.owner_id = 8855637769
    with patch("src.decorators.owner_check.load_config", return_value=cfg):
        yield


def _make_owner(**kwargs):
    owner = MagicMock()
    owner.telegram_id = 8855637769
    owner.business_name = kwargs.get("business_name", "")
    owner.phone = kwargs.get("phone", "")
    owner.email = kwargs.get("email", "")
    owner.id = 1
    return owner


def _make_employee(**kwargs):
    e = MagicMock()
    e.id = kwargs.get("id", 1)
    e.name = kwargs.get("name", "Marko")
    e.telegram_id = kwargs.get("telegram_id", 12345)
    e.phone = kwargs.get("phone", "")
    return e


def _mock_session(*results):
    session = AsyncMock()
    session.execute = AsyncMock(side_effect=results)
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    sm = MagicMock()
    sm.return_value = cm
    return sm, session


class TestCmdProfileCompleteness:
    async def test_rejects_non_owner(self, mock_update, mock_context):
        mock_update.effective_user.id = 999
        await require_owner(cmd_profile_completeness)(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.handlers.profile_completeness.load_config")
    async def test_no_db_shows_error(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        await cmd_profile_completeness(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    @patch("src.handlers.profile_completeness.load_config")
    async def test_owner_not_found(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        owner_result = MagicMock()
        owner_result.scalar_one_or_none.return_value = None
        sm, _ = _mock_session(owner_result)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_profile_completeness(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with(
            "Greška: vlasnik nije pronađen."
        )

    @patch("src.handlers.profile_completeness._build_employee_section")
    @patch("src.handlers.profile_completeness._build_owner_section")
    @patch("src.handlers.profile_completeness.load_config")
    async def test_success_path(
        self, mock_load, mock_owner, mock_emp, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_owner.return_value = ["🏢 Vlasnikov profil (biznis):", "✅ Telefon", ""]
        mock_emp.return_value = ["👥 Zaposleni (1):", "  • Marko:", "✅ Telegram"]
        owner_result = MagicMock()
        owner_result.scalar_one_or_none.return_value = _make_owner()
        sm, _ = _mock_session(owner_result)
        mock_context.bot_data["_sessionmaker"] = sm
        await cmd_profile_completeness(mock_update, mock_context)
        text = mock_update.message.reply_text.call_args[0][0]
        assert "Popunjenost profila" in text
        assert "🏢 Vlasnikov profil (biznis):" in text
        assert "👥 Zaposleni (1):" in text


class TestBuildOwnerSection:
    async def test_all_done(self):
        owner = _make_owner(business_name="Salon", phone="061123", email="a@b.c")
        cfg = MagicMock()
        cfg.bot.location = "Knez Mihailova 5"
        cfg.bot.schedule = [MagicMock()]
        session = AsyncMock()
        count_result = MagicMock()
        count_result.scalar_one.return_value = 1
        session.execute = AsyncMock(return_value=count_result)
        lines = await _build_owner_section(session, owner, cfg)
        text = "\n".join(lines)
        assert "✅ Naziv firme/biznisa" in text
        assert "✅ Telefon" in text
        assert "✅ Email" in text
        assert "✅ Lokacija" in text
        assert "✅ Usluge (1)" in text
        assert "✅ Radno vreme / raspored" in text

    async def test_all_missing(self):
        owner = _make_owner()
        cfg = MagicMock()
        cfg.bot.location = ""
        cfg.bot.schedule = []
        session = AsyncMock()
        count_result = MagicMock()
        count_result.scalar_one.return_value = 0
        session.execute = AsyncMock(return_value=count_result)
        lines = await _build_owner_section(session, owner, cfg)
        text = "\n".join(lines)
        assert "❌ Naziv firme/biznisa" in text
        assert "❌ Telefon" in text
        assert "❌ Email" in text
        assert "❌ Lokacija" in text
        assert "❌ Usluge (0)" in text
        assert "❌ Radno vreme / raspored" in text


class TestBuildEmployeeSection:
    async def test_no_employees(self):
        session = AsyncMock()
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=emp_result)
        owner = _make_owner()
        lines = await _build_employee_section(session, owner)
        text = "\n".join(lines)
        assert "nema registrovanih zaposlenih" in text

    async def test_employee_complete(self):
        emp = _make_employee(telegram_id=12345, phone="061123")
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = [emp]
        count_result = MagicMock()
        count_result.scalar_one.return_value = 1
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[emp_result, count_result, count_result, count_result])
        owner = _make_owner()
        lines = await _build_employee_section(session, owner)
        text = "\n".join(lines)
        assert "✅ Povezan Telegram nalog" in text
        assert "✅ Telefon" in text
        assert "✅ Raspored (1 dan)" in text
        assert "✅ Usluge (1)" in text

    async def test_employee_incomplete(self):
        emp = _make_employee(telegram_id=None, phone="")
        emp_result = MagicMock()
        emp_result.scalars.return_value.all.return_value = [emp]
        count_result = MagicMock()
        count_result.scalar_one.return_value = 0
        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[emp_result, count_result, count_result, count_result])
        owner = _make_owner()
        lines = await _build_employee_section(session, owner)
        text = "\n".join(lines)
        assert "❌ Povezan Telegram nalog" in text
        assert "❌ Telefon" in text
        assert "❌ Raspored (0 dana)" in text
        assert "❌ Usluge (0)" in text


def test_handler_type():
    assert isinstance(profile_completeness_handler, CommandHandler)
    assert profile_completeness_handler.commands == {"popunjenost"}
