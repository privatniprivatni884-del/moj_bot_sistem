from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.decorators.owner_check import require_owner
from src.handlers.schedule_overrides import (
    _handle_override_detail,
    _handle_override_text_list,
    cmd_delete_override,
    cmd_list_overrides,
    cmd_modify_day,
)


def _make_session(execute_result_rows: list | None = None):
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = execute_result_rows or []
    mock_result.scalar_one_or_none.return_value = (
        execute_result_rows[0] if execute_result_rows else None
    )
    mock_execute = AsyncMock(return_value=mock_result)
    mock_session = MagicMock(spec=AsyncSession)
    mock_session.execute = mock_execute
    return mock_session


def _make_sessionmaker(mock_session):
    sm = MagicMock()
    sm.return_value.__aenter__.return_value = mock_session
    return sm


def _make_context(mock_session):
    cfg = MagicMock()
    cfg.bot.owner_id = 123
    ctx = MagicMock()
    ctx.bot_data = {
        "_bot_id": "config",
        "_sessionmaker": _make_sessionmaker(mock_session),
        "_owner_db_id": 1,
    }
    ctx.bot = MagicMock()
    ctx.bot.send_message = AsyncMock()
    return cfg, ctx


def _make_update(owner_id: int = 123):
    update = MagicMock()
    update.effective_user.id = owner_id
    update.message.text = ""
    update.message.reply_text = AsyncMock()
    return update


class TestModifyDay:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)
        self.ctx.args = ["2026-08-15", "08:00", "13:00"]

    async def test_modifies_day(self):
        update = _make_update()
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_modify_day(update, self.ctx)
        self.session.add.assert_called_once()
        text = update.message.reply_text.call_args[0][0]
        assert "izmenjeno" in text.lower()


class TestListOverrides:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.cfg_no_ov, self.ctx_no_ov = _make_context(_make_session([]))
        mock_ov = MagicMock()
        mock_ov.override_date = date(2026, 8, 15)
        mock_ov.is_closed = True
        mock_ov.reason = "praznik"
        self.cfg_ov, self.ctx_ov = _make_context(_make_session([mock_ov]))

    async def test_shows_no_overrides(self):
        update = _make_update()
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg_no_ov), patch("src.decorators.owner_check.load_config", return_value=self.cfg_no_ov):
            await cmd_list_overrides(update, self.ctx_no_ov)
        update.message.reply_text.assert_awaited_once_with("Nema definisanih izuzetaka rasporeda.")

    async def test_shows_overrides_calendar(self):
        update = _make_update()
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg_ov), patch("src.decorators.owner_check.load_config", return_value=self.cfg_ov):
            await cmd_list_overrides(update, self.ctx_ov)
        args, kwargs = update.message.reply_text.call_args
        assert "izaberite dan" in args[0]
        kb = kwargs["reply_markup"]
        flat = [b for row in kb.inline_keyboard for b in row]
        assert any("🔴" in b.text and "15" in b.text for b in flat)
        assert any("📋 Tekst lista" in b.text for b in flat)


class TestDeleteOverride:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)
        self.ctx.args = ["2026-08-15"]

    async def test_deletes_override(self):
        update = _make_update()
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_delete_override(update, self.ctx)
        self.session.execute.assert_awaited_once()
        text = update.message.reply_text.call_args[0][0]
        assert "obrisan" in text.lower()

    async def test_rejects_non_owner(self):
        update = _make_update(owner_id=999)
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await require_owner(cmd_delete_override)(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_rejects_no_args(self):
        update = _make_update()
        self.ctx.args = []
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_delete_override(update, self.ctx)
        text = update.message.reply_text.call_args[0][0]
        assert "Koristite" in text

    async def test_rejects_invalid_date(self):
        update = _make_update()
        self.ctx.args = ["not-a-date"]
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_delete_override(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Neispravan format datuma.")

    async def test_rejects_no_db(self):
        update = _make_update()
        self.ctx.args = ["2026-08-15"]
        self.ctx.bot_data.pop("_sessionmaker", None)
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_delete_override(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")

    async def test_fetches_owner_when_not_cached(self):
        update = _make_update()
        self.ctx.args = ["2026-08-15"]
        self.ctx.bot_data["_owner_db_id"] = None
        owner_result = MagicMock()
        owner_result.scalar_one_or_none.return_value = None
        self.session.execute = AsyncMock(return_value=owner_result)
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_delete_override(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")


class TestModifyDayBranching:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)

    async def test_rejects_non_owner(self):
        update = _make_update(owner_id=999)
        self.ctx.args = ["2030-08-15", "08:00", "13:00"]
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await require_owner(cmd_modify_day)(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_rejects_too_few_args(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15"]
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_modify_day(update, self.ctx)
        text = update.message.reply_text.call_args[0][0]
        assert "Koristite" in text

    async def test_rejects_invalid_format(self):
        update = _make_update()
        self.ctx.args = ["bad", "args", "here"]
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_modify_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Neispravan format. Koristite: /izmeni_dan YYYY-MM-DD HH:MM HH:MM"
        )

    async def test_rejects_past_date(self):
        update = _make_update()
        self.ctx.args = ["2020-08-15", "08:00", "13:00"]
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_modify_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Ne možete dodati izuzetak u prošlost.")

    async def test_rejects_start_after_end(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15", "15:00", "08:00"]
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_modify_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Početak mora biti pre kraja.")

    async def test_no_db(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15", "08:00", "13:00"]
        self.ctx.bot_data.pop("_sessionmaker", None)
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_modify_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")

    async def test_owner_not_found(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15", "08:00", "13:00"]
        self.ctx.bot_data["_owner_db_id"] = None
        self.session.__aenter__.return_value = self.session
        owner_result = MagicMock()
        owner_result.scalar_one_or_none.return_value = None
        self.session.execute = AsyncMock(return_value=owner_result)
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_modify_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    async def test_updates_existing_override(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15", "08:00", "13:00"]
        mock_existing = MagicMock()
        session = _make_session([mock_existing])
        _, ctx = _make_context(session)
        ctx.args = ["2030-08-15", "08:00", "13:00"]
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_modify_day(update, ctx)
        session.add.assert_not_called()
        assert mock_existing.is_closed is False


class TestListOverridesBranching:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session([])
        self.cfg, self.ctx = _make_context(self.session)

    async def test_rejects_non_owner(self):
        update = _make_update(owner_id=999)
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await require_owner(cmd_list_overrides)(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_no_db(self):
        update = _make_update()
        self.ctx.bot_data.pop("_sessionmaker", None)
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_list_overrides(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")

    async def test_owner_not_found(self):
        update = _make_update()
        self.ctx.bot_data["_owner_db_id"] = None
        self.session.__aenter__.return_value = self.session
        owner_result = MagicMock()
        owner_result.scalar_one_or_none.return_value = None
        self.session.execute = AsyncMock(return_value=owner_result)
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_list_overrides(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    async def test_shows_working_day_with_time(self):
        update = _make_update()
        mock_ov = MagicMock()
        mock_ov.override_date = date(2026, 8, 15)
        mock_ov.is_closed = False
        mock_ov.start_time = MagicMock()
        mock_ov.start_time.strftime.return_value = "08:00"
        mock_ov.end_time = MagicMock()
        mock_ov.end_time.strftime.return_value = "13:00"
        session = _make_session([mock_ov])
        _, ctx = _make_context(session)
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_list_overrides(update, ctx)
        args, kwargs = update.message.reply_text.call_args
        kb = kwargs["reply_markup"]
        flat = [b for row in kb.inline_keyboard for b in row]
        assert any("🟢" in b.text and "15" in b.text for b in flat)


class TestListOverridesViewActions:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.cfg, self.ctx = _make_context(_make_session(None))
        self.ctx.user_data = {"calview_token": "tok"}

    def _make_update(self):
        update = MagicMock()
        update.callback_query.edit_message_text = AsyncMock()
        update.callback_query.answer = AsyncMock()
        update.effective_user.id = 123
        return update

    async def test_detail_closed_day(self):
        mock_ov = MagicMock()
        mock_ov.override_date = date(2026, 8, 15)
        mock_ov.is_closed = True
        mock_ov.reason = "praznik"
        session = _make_session([mock_ov])
        _, ctx = _make_context(session)
        ctx.user_data = {"calview_token": "tok"}
        update = self._make_update()
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg):
            await _handle_override_detail(update, ctx, "2026-08-15")
        text = update.callback_query.edit_message_text.call_args[0][0]
        assert "NE RADI" in text
        assert "praznik" in text
        flat = [
            b for row in update.callback_query.edit_message_text.call_args[1]["reply_markup"].inline_keyboard for b in row
        ]
        assert any("Nazad" in b.text for b in flat)

    async def test_detail_open_day(self):
        mock_ov = MagicMock()
        mock_ov.override_date = date(2026, 8, 15)
        mock_ov.is_closed = False
        mock_ov.start_time = MagicMock()
        mock_ov.start_time.strftime.return_value = "08:00"
        mock_ov.end_time = MagicMock()
        mock_ov.end_time.strftime.return_value = "13:00"
        session = _make_session([mock_ov])
        _, ctx = _make_context(session)
        ctx.user_data = {"calview_token": "tok"}
        update = self._make_update()
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg):
            await _handle_override_detail(update, ctx, "2026-08-15")
        text = update.callback_query.edit_message_text.call_args[0][0]
        assert "08:00" in text
        assert "13:00" in text

    async def test_detail_no_override(self):
        update = self._make_update()
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg):
            await _handle_override_detail(update, self.ctx, "2026-08-20")
        text = update.callback_query.edit_message_text.call_args[0][0]
        assert "Nema izuzetka" in text

    async def test_text_list_shows_overrides(self):
        mock_ov = MagicMock()
        mock_ov.override_date = date(2026, 8, 15)
        mock_ov.is_closed = True
        mock_ov.reason = "praznik"
        session = _make_session([mock_ov])
        _, ctx = _make_context(session)
        ctx.user_data = {"calview_token": "tok"}
        update = self._make_update()
        with patch("src.handlers.schedule_overrides.load_config", return_value=self.cfg):
            await _handle_override_text_list(update, ctx)
        text = update.callback_query.edit_message_text.call_args[0][0]
        assert "15.08.2026" in text
        assert "NE RADI" in text
        assert "praznik" in text


TODAY = date(2026, 8, 1)


class _FrozenDate(date):
    @classmethod
    def today(cls):
        return TODAY


@pytest.fixture
def frozen_date(monkeypatch):
    from src.handlers import schedule_overrides

    monkeypatch.setattr(schedule_overrides, "date", _FrozenDate)

