from __future__ import annotations

from datetime import date
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from src.decorators.owner_check import require_owner
from src.handlers.schedule_override import (
    _handle_period_pick,
    _handle_working_day_pick,
    cmd_non_working_day,
    cmd_non_working_period,
    cmd_working_day,
    handle_schedule_time_input,
)
from src.handlers.schedule_period import (
    _handle_period_reason,
    _notify_clients_about_period,
    handle_period_confirm_callback,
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


class TestNonWorkingDay:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)

    async def test_rejects_non_owner(self):
        update = _make_update(owner_id=999)
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await require_owner(cmd_non_working_day)(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_cmd_non_working_day_without_args_opens_calendar(self):
        update = _make_update()
        self.ctx.args = []
        self.ctx.user_data = {}
        with patch(
            "src.handlers.schedule_override.start_calendar",
            new_callable=AsyncMock,
            create=True,
        ) as start_mock, patch(
            "src.handlers.schedule_override.load_config", return_value=self.cfg
        ), patch(
            "src.decorators.owner_check.load_config", return_value=self.cfg
        ):
            await cmd_non_working_day(update, self.ctx)
        start_mock.assert_awaited_once()
        assert self.ctx.user_data["calendar_action"] == "non_working_day"

    async def test_handle_calendar_pick_creates_override(self):
        from src.handlers.schedule_override import _handle_calendar_pick

        update = MagicMock()
        update.callback_query.data = "cal:tok:done"
        update.callback_query.answer = AsyncMock()
        update.callback_query.edit_message_text = AsyncMock()
        update.effective_user.id = 1
        self.ctx.user_data = {
            "calendar": {
                "tok": {
                    "mode": "single",
                    "min_days": 1,
                    "max_days": 31,
                    "year": 2026,
                    "month": 8,
                    "selected": [date(2026, 8, 15)],
                    "user_id": 1,
                }
            },
            "calendar_action": "non_working_day",
            "calendar_result": [date(2026, 8, 15)],
        }
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            await _handle_calendar_pick(update, self.ctx)
        self.session.add.assert_called_once()
        text = update.callback_query.edit_message_text.call_args[0][0]
        assert "15.08.2026" in text

    async def test_rejects_past_date(self):
        update = _make_update()
        self.ctx.args = ["2020-01-01"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_day(update, self.ctx)
        text = update.message.reply_text.call_args[0][0]
        assert "prošlost" in text

    async def test_creates_override(self):
        update = _make_update()
        self.ctx.args = ["2026-08-15"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_day(update, self.ctx)
        self.session.add.assert_called_once()
        text = update.message.reply_text.call_args[0][0]
        assert "neradni dan" in text

    async def test_updates_existing_override(self):
        update = _make_update()
        self.ctx.args = ["2026-08-15"]
        mock_existing = MagicMock()
        session = _make_session([mock_existing])
        _, ctx = _make_context(session)
        ctx.args = ["2026-08-15"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_day(update, ctx)
        session.add.assert_not_called()
        assert mock_existing.is_closed is True


class TestNonWorkingPeriod:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session([MagicMock()])
        self.cfg, self.ctx = _make_context(self.session)
        self.ctx.args = ["2026-08-15", "2026-08-17"]

    async def test_creates_multiple_overrides(self):
        update = _make_update()
        session = _make_session(None)
        self.session = session
        _, ctx = _make_context(session)
        ctx.args = ["2026-08-15", "2026-08-17"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_period(update, ctx)
        assert session.add.call_count >= 3
        text = update.message.reply_text.call_args[0][0]
        assert "dana" in text


class TestWorkingDay:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)
        self.ctx.args = ["2026-08-15", "10:00", "15:00"]

    async def test_creates_working_day(self):
        update = _make_update()
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_working_day(update, self.ctx)
        self.session.add.assert_called_once()
        text = update.message.reply_text.call_args[0][0]
        assert "radni dan" in text


class TestNonWorkingDayBranching:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)

    async def test_rejects_invalid_date(self):
        update = _make_update()
        self.ctx.args = ["not-a-date"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Neispravan format datuma. Koristite YYYY-MM-DD ili DD.MM.YYYY."
        )

    async def test_no_db(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15"]
        self.ctx.bot_data.pop("_sessionmaker", None)
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")

    async def test_owner_not_found_fetches_and_fails(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15"]
        self.ctx.bot_data["_owner_db_id"] = None
        self.session.__aenter__.return_value = self.session
        owner_result = MagicMock()
        owner_result.scalar_one_or_none.return_value = None
        self.session.execute = AsyncMock(return_value=owner_result)
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")


class TestNonWorkingPeriodBranching:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)

    async def test_rejects_non_owner(self):
        update = _make_update(owner_id=999)
        self.ctx.args = ["2030-08-15", "2030-08-17"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await require_owner(cmd_non_working_period)(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_rejects_too_few_args(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_period(update, self.ctx)
        text = update.message.reply_text.call_args[0][0]
        assert "Koristite" in text

    async def test_rejects_invalid_date(self):
        update = _make_update()
        self.ctx.args = ["bad", "dates"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_period(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Neispravan format datuma.\nKoristite YYYY-MM-DD ili DD.MM.YYYY."
        )

    async def test_rejects_end_before_start(self):
        update = _make_update()
        self.ctx.args = ["2030-08-17", "2030-08-15"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_period(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Krajnji datum mora biti posle početnog."
        )

    async def test_rejects_past_date(self):
        update = _make_update()
        self.ctx.args = ["2020-08-15", "2020-08-17"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_period(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Ne možete dodati izuzetak u prošlost.")

    async def test_no_db(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15", "2030-08-17"]
        self.ctx.bot_data.pop("_sessionmaker", None)
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_period(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")

    async def test_owner_not_found(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15", "2030-08-17"]
        self.ctx.bot_data["_owner_db_id"] = None
        self.session.__aenter__.return_value = self.session
        owner_result = MagicMock()
        owner_result.scalar_one_or_none.return_value = None
        self.session.execute = AsyncMock(return_value=owner_result)
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_period(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    async def test_updates_existing_override(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15", "2030-08-17"]
        mock_existing = MagicMock()
        session = _make_session([mock_existing])
        _, ctx = _make_context(session)
        ctx.args = ["2030-08-15", "2030-08-17"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_non_working_period(update, ctx)
        assert mock_existing.is_closed is True


class TestWorkingDayBranching:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)

    async def test_rejects_non_owner(self):
        update = _make_update(owner_id=999)
        self.ctx.args = ["2030-08-15", "10:00", "15:00"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await require_owner(cmd_working_day)(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    async def test_rejects_too_few_args(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_working_day(update, self.ctx)
        text = update.message.reply_text.call_args[0][0]
        assert "Koristite" in text

    async def test_rejects_invalid_format(self):
        update = _make_update()
        self.ctx.args = ["bad", "args", "here"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_working_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with(
            "Neispravan format. Koristite: /radni_dan YYYY-MM-DD HH:MM HH:MM"
        )

    async def test_rejects_past_date(self):
        update = _make_update()
        self.ctx.args = ["2020-08-15", "10:00", "15:00"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_working_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Ne možete dodati izuzetak u prošlost.")

    async def test_rejects_start_after_end(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15", "15:00", "10:00"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_working_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Početak mora biti pre kraja.")

    async def test_no_db(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15", "10:00", "15:00"]
        self.ctx.bot_data.pop("_sessionmaker", None)
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_working_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")

    async def test_owner_not_found(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15", "10:00", "15:00"]
        self.ctx.bot_data["_owner_db_id"] = None
        self.session.__aenter__.return_value = self.session
        owner_result = MagicMock()
        owner_result.scalar_one_or_none.return_value = None
        self.session.execute = AsyncMock(return_value=owner_result)
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_working_day(update, self.ctx)
        update.message.reply_text.assert_awaited_once_with("Greška: vlasnik nije pronađen.")

    async def test_updates_existing_override(self):
        update = _make_update()
        self.ctx.args = ["2030-08-15", "10:00", "15:00"]
        mock_existing = MagicMock()
        session = _make_session([mock_existing])
        _, ctx = _make_context(session)
        ctx.args = ["2030-08-15", "10:00", "15:00"]
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg), patch("src.decorators.owner_check.load_config", return_value=self.cfg):
            await cmd_working_day(update, ctx)
        session.add.assert_not_called()
        assert mock_existing.is_closed is False
        assert mock_existing.start_time is not None


class TestParseDate:
    def test_ddmmyyyy_format(self):
        from src.handlers.schedule_override import _parse_date

        result = _parse_date("15.08.2026")
        assert result == date(2026, 8, 15)

    def test_returns_none_for_invalid(self):
        from src.handlers.schedule_override import _parse_date

        result = _parse_date("not-a-date")
        assert result is None


class TestParseTime:
    def test_returns_none_for_invalid_format(self):
        from src.handlers.schedule_override import _parse_time

        result = _parse_time("not-a-time")
        assert result is None

    def test_returns_none_for_invalid_value(self):
        from src.handlers.schedule_override import _parse_time

        result = _parse_time("ab:cd")
        assert result is None


class TestGetOwnerDbId:
    async def test_returns_none_when_not_found(self):
        from src.handlers.schedule_override import _get_owner_db_id

        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        owner_id = await _get_owner_db_id(sm, 123)
        assert owner_id is None


class TestNonWorkingPeriodCalendarFlow:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)
        self.ctx.user_data = {}

    async def test_opens_range_calendar_without_args(self):
        update = _make_update()
        self.ctx.args = []
        with patch(
            "src.handlers.schedule_override.start_calendar",
            new_callable=AsyncMock,
            create=True,
        ) as start_mock, patch(
            "src.handlers.schedule_override.load_config", return_value=self.cfg
        ), patch(
            "src.decorators.owner_check.load_config", return_value=self.cfg
        ):
            await cmd_non_working_period(update, self.ctx)
        start_mock.assert_awaited_once()
        kwargs = start_mock.call_args.kwargs
        assert kwargs["mode"] == "range"
        assert kwargs["min_days"] == 2
        assert kwargs["max_days"] == 2
        assert self.ctx.user_data["calendar_action"] == "non_working_period"

    async def test_handle_period_pick_sets_reason_prompt(self):
        update = MagicMock()
        update.callback_query.edit_message_text = AsyncMock()
        update.effective_user.id = 1
        self.ctx.user_data = {
            "calendar_action": "non_working_period",
            "calendar_result": [date(2026, 8, 15), date(2026, 8, 17)],
        }
        await _handle_period_pick(update, self.ctx)
        text = update.callback_query.edit_message_text.call_args[0][0]
        assert "15.08.2026" in text
        assert "17.08.2026" in text
        assert self.ctx.user_data["_await_schedule_input"] == "non_working_period_reason"
        assert self.ctx.user_data["_np_pending"] == {
            "start": date(2026, 8, 15),
            "end": date(2026, 8, 17),
        }

    async def test_handle_period_pick_cancelled(self):
        update = MagicMock()
        update.callback_query.edit_message_text = AsyncMock()
        update.effective_user.id = 1
        self.ctx.user_data = {"calendar_result": None}
        await _handle_period_pick(update, self.ctx)
        update.callback_query.edit_message_text.assert_awaited_once_with("Otkazano.")


class TestNonWorkingPeriodReason:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)
        self.ctx.user_data = {}

    def _pending(self):
        return {
            "_np_pending": {"start": date(2026, 8, 15), "end": date(2026, 8, 17)},
            "_await_schedule_input": "non_working_period_reason",
        }

    async def test_creates_period_and_notifies_clients(self):
        update = MagicMock()
        update.message.text = "kolektivni odmor"
        update.message.reply_text = AsyncMock()
        client = MagicMock()
        client.client_telegram_id = 111
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [client]
        mock_result.scalar_one_or_none.return_value = None
        self.session.execute = AsyncMock(return_value=mock_result)
        self.ctx.user_data = self._pending()
        result = await _handle_period_reason(update, self.ctx)
        assert result is True
        text = update.message.reply_text.call_args[0][0]
        assert "15.08.2026" in text
        assert "17.08.2026" in text
        assert "kolektivni odmor" in text
        assert "Potvrdi" in text
        assert self.ctx.user_data["_np_pending"]["reason"] == "kolektivni odmor"
        assert self.ctx.bot.send_message.await_count == 0


        q = MagicMock()
        q.answer = AsyncMock()
        q.edit_message_text = AsyncMock()
        q.data = "np_confirm"
        cu = MagicMock()
        cu.callback_query = q
        cu.effective_user = MagicMock()
        cu.effective_user.id = 1
        self.session.add.call_count = 0
        self.ctx.bot.send_message.await_count = 0
        await handle_period_confirm_callback(cu, self.ctx)
        assert self.session.add.call_count >= 3
        assert self.ctx.bot.send_message.await_count == 1
        ctext = q.edit_message_text.call_args[0][0]
        assert "označeno kao neradno" in ctext
        assert "_await_schedule_input" not in self.ctx.user_data
        assert "_np_pending" not in self.ctx.user_data

    async def test_dash_means_no_reason(self):
        update = MagicMock()
        update.message.text = "-"
        update.message.reply_text = AsyncMock()
        self.ctx.user_data = self._pending()
        result = await _handle_period_reason(update, self.ctx)
        assert result is True
        text = update.message.reply_text.call_args[0][0]
        assert "Razlog:" not in text
        assert self.ctx.user_data["_np_pending"]["reason"] == ""

    async def test_no_db(self):
        update = MagicMock()
        update.message.text = "odmor"
        update.message.reply_text = AsyncMock()
        self.ctx.user_data = self._pending()
        self.ctx.bot_data.pop("_sessionmaker", None)
        result = await _handle_period_reason(update, self.ctx)
        assert result is True
        assert "Period" in update.message.reply_text.call_args[0][0]


        q = MagicMock()
        q.answer = AsyncMock()
        q.edit_message_text = AsyncMock()
        q.data = "np_confirm"
        cu = MagicMock()
        cu.callback_query = q
        cu.effective_user = MagicMock()
        cu.effective_user.id = 1
        self.ctx.bot_data.pop("_sessionmaker", None)
        await handle_period_confirm_callback(cu, self.ctx)
        assert "baza nije dostupna" in q.edit_message_text.call_args[0][0]

    async def test_inactive_returns_false(self):
        update = MagicMock()
        update.message.text = "odmor"
        update.message.reply_text = AsyncMock()
        self.ctx.user_data = {}
        result = await _handle_period_reason(update, self.ctx)
        assert result is False

    async def test_confirm_cancel_aborts(self):

        q = MagicMock()
        q.answer = AsyncMock()
        q.edit_message_text = AsyncMock()
        q.data = "np_cancel"
        cu = MagicMock()
        cu.callback_query = q
        cu.effective_user = MagicMock()
        cu.effective_user.id = 1
        self.ctx.user_data = self._pending()
        await handle_period_confirm_callback(cu, self.ctx)
        assert "Otkazano." in q.edit_message_text.call_args[0][0]
        assert self.session.add.call_count == 0
        assert "_np_pending" not in self.ctx.user_data

    async def test_dispatcher_forwards_reason_mode(self):
        update = MagicMock()
        update.message.text = "odmor"
        update.message.reply_text = AsyncMock()
        self.ctx.user_data = self._pending()
        result = await handle_schedule_time_input(update, self.ctx)
        assert result is True
        text = update.message.reply_text.call_args[0][0]
        assert "Potvrdi" in text


class TestNotifyClientsAboutPeriod:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)

    async def test_collects_clients_and_sends(self):
        client = MagicMock()
        client.client_telegram_id = 111
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [client]
        self.session.execute = AsyncMock(return_value=mock_result)
        result = await _notify_clients_about_period(
            _make_sessionmaker(self.session),
            1,
            date(2026, 8, 15),
            date(2026, 8, 17),
            "odmor",
            self.ctx,
        )
        assert result == 1
        assert self.ctx.bot.send_message.await_count == 1
        sent_text = self.ctx.bot.send_message.call_args.kwargs["text"]
        assert "15.08.2026" in sent_text
        assert "17.08.2026" in sent_text
        assert "odmor" in sent_text

    async def test_send_error_does_not_break(self):
        client = MagicMock()
        client.client_telegram_id = 111
        mock_result = MagicMock()
        mock_result.scalars.return_value.all.return_value = [client]
        self.session.execute = AsyncMock(return_value=mock_result)
        self.ctx.bot.send_message = AsyncMock(side_effect=Exception("boom"))
        result = await _notify_clients_about_period(
            _make_sessionmaker(self.session),
            1,
            date(2026, 8, 15),
            date(2026, 8, 17),
            "",
            self.ctx,
        )
        assert result == 0


class TestWorkingDayCalendarFlow:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)
        self.ctx.user_data = {}

    async def test_opens_calendar_without_args(self):
        update = _make_update()
        self.ctx.args = []
        with patch(
            "src.handlers.schedule_override.start_calendar",
            new_callable=AsyncMock,
            create=True,
        ) as start_mock, patch(
            "src.handlers.schedule_override.load_config", return_value=self.cfg
        ), patch(
            "src.decorators.owner_check.load_config", return_value=self.cfg
        ):
            await cmd_working_day(update, self.ctx)
        start_mock.assert_awaited_once()
        kwargs = start_mock.call_args.kwargs
        assert kwargs["mode"] == "single"
        assert kwargs["min_days"] == 1
        assert self.ctx.user_data["calendar_action"] == "working_day"

    async def test_handle_working_day_pick_sets_time_prompt(self):
        update = MagicMock()
        update.callback_query.edit_message_text = AsyncMock()
        update.effective_user.id = 1
        self.ctx.user_data = {
            "calendar_action": "working_day",
            "calendar_result": [date(2026, 8, 15)],
        }
        await _handle_working_day_pick(update, self.ctx)
        text = update.callback_query.edit_message_text.call_args[0][0]
        assert "15.08.2026" in text
        assert "10:00 15:00" in text
        assert self.ctx.user_data["_wd_pending_date"] == date(2026, 8, 15)
        assert self.ctx.user_data["_await_schedule_input"] == "working_day_time"

    async def test_handle_working_day_pick_cancelled(self):
        update = MagicMock()
        update.callback_query.edit_message_text = AsyncMock()
        update.effective_user.id = 1
        self.ctx.user_data = {"calendar_result": None}
        await _handle_working_day_pick(update, self.ctx)
        update.callback_query.edit_message_text.assert_awaited_once_with("Otkazano.")

    async def test_schedule_time_input_creates_working_day(self):
        update = _make_update()
        update.message.text = "10:00 15:00"
        self.ctx.user_data = {
            "_await_schedule_input": "working_day_time",
            "_wd_pending_date": date(2026, 8, 15),
        }
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            result = await handle_schedule_time_input(update, self.ctx)
        assert result is True
        self.session.add.assert_called_once()
        text = update.message.reply_text.call_args[0][0]
        assert "radni dan" in text
        assert "_await_schedule_input" not in self.ctx.user_data

    async def test_schedule_time_input_invalid_format(self):
        update = _make_update()
        update.message.text = "10:00"
        self.ctx.user_data = {
            "_await_schedule_input": "working_day_time",
            "_wd_pending_date": date(2026, 8, 15),
        }
        result = await handle_schedule_time_input(update, self.ctx)
        assert result is True
        text = update.message.reply_text.call_args[0][0]
        assert "Neispravan format vremena" in text

    async def test_schedule_time_input_start_after_end(self):
        update = _make_update()
        update.message.text = "15:00 10:00"
        self.ctx.user_data = {
            "_await_schedule_input": "working_day_time",
            "_wd_pending_date": date(2026, 8, 15),
        }
        result = await handle_schedule_time_input(update, self.ctx)
        assert result is True
        update.message.reply_text.assert_awaited_once_with("Početak mora biti pre kraja.")

    async def test_schedule_time_input_inactive_returns_false(self):
        update = _make_update()
        update.message.text = "10:00 15:00"
        self.ctx.user_data = {}
        result = await handle_schedule_time_input(update, self.ctx)
        assert result is False

    async def test_schedule_time_input_no_db(self):
        update = _make_update()
        update.message.text = "10:00 15:00"
        self.ctx.user_data = {
            "_await_schedule_input": "working_day_time",
            "_wd_pending_date": date(2026, 8, 15),
        }
        self.ctx.bot_data.pop("_sessionmaker", None)
        with patch("src.handlers.schedule_override.load_config", return_value=self.cfg):
            result = await handle_schedule_time_input(update, self.ctx)
        assert result is True
        update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")


TODAY = date(2026, 8, 1)


class _FrozenDate(date):
    @classmethod
    def today(cls):
        return TODAY


class TestHelpSuffixSchedule:
    @pytest.fixture(autouse=True)
    def setup(self, frozen_date):
        self.session = _make_session(None)
        self.cfg, self.ctx = _make_context(self.session)

    async def test_invalid_format_on_shows_help(self):
        update = _make_update()
        update.message.text = "10:00"
        self.ctx.user_data = {
            "_await_schedule_input": "working_day_time",
            "_wd_pending_date": date(2026, 8, 15),
        }
        result = await handle_schedule_time_input(update, self.ctx)
        assert result is True
        text = update.message.reply_text.call_args[0][0]
        assert "HH:MM" in text

    async def test_invalid_format_off_short(self):
        update = _make_update()
        update.message.text = "10:00"
        self.ctx.user_data = {
            "help_enabled": False,
            "_await_schedule_input": "working_day_time",
            "_wd_pending_date": date(2026, 8, 15),
        }
        result = await handle_schedule_time_input(update, self.ctx)
        assert result is True
        text = update.message.reply_text.call_args[0][0]
        assert "HH:MM" not in text


@pytest.fixture
def frozen_date(monkeypatch):
    from src.handlers import schedule_override

    monkeypatch.setattr(schedule_override, "date", _FrozenDate)


