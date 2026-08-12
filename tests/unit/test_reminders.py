from __future__ import annotations

from datetime import date, datetime, time, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

import pytest

from src.services.reminders import check_and_send_reminders, reminder_loop

_mock_cfg = MagicMock()
_mock_cfg.bot.timezone = "Europe/Belgrade"


@pytest.fixture
def make_apt():
    def _make(**kw):
        apt = MagicMock()
        apt.id = kw.get("id", 1)
        apt.client_telegram_id = kw.get("client_telegram_id", 12345)
        apt.appointment_date = kw.get("appointment_date", date.today() + timedelta(days=1))
        apt.start_time = kw.get("start_time", time(10, 0))
        apt.cancellation_code = kw.get("cancellation_code", "ABC123")
        apt.status = kw.get("status", "confirmed")
        apt.reminder_sent_24h = kw.get("reminder_sent_24h", False)
        apt.reminder_sent_2h = kw.get("reminder_sent_2h", False)
        service = MagicMock()
        service.name = kw.get("service_name", "Šišanje")
        apt.service = service
        return apt

    return _make


def _make_app(bot, sm):
    app = MagicMock()
    app.bot = bot
    app.bot_data = {"_sessionmaker": sm, "_bot_id": "test_bot"}
    return app


class TestCheckAndSendReminders:
    async def test_skips_if_no_sessionmaker(self):
        app = MagicMock()
        app.bot_data = {}
        await check_and_send_reminders(app)

    async def test_sends_24h_reminder(self, make_apt):
        future = date.today() + timedelta(days=1)
        apt = make_apt(appointment_date=future, start_time=time(10, 0))

        bot = AsyncMock()
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [apt]

        sm = MagicMock(return_value=session)

        fake_now = datetime.combine(
            future, time(10, 0), tzinfo=ZoneInfo("Europe/Belgrade")
        ) - timedelta(hours=23, minutes=55)
        with (
            patch("src.services.reminders.now_aware", return_value=fake_now),
            patch("src.services.reminders.load_config", return_value=_mock_cfg),
        ):
            await check_and_send_reminders(_make_app(bot, sm))

        bot.send_message.assert_awaited_once()
        text = bot.send_message.await_args[1]["text"]
        assert "Podsetnik" in text
        assert "sutra" in text
        assert apt.cancellation_code in text

    async def test_sends_2h_reminder(self, make_apt):
        today = date.today()
        apt = make_apt(appointment_date=today, start_time=time(10, 0))

        bot = AsyncMock()
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [apt]
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        fake_now = datetime.combine(
            today, time(10, 0), tzinfo=ZoneInfo("Europe/Belgrade")
        ) - timedelta(hours=1, minutes=55)
        with (
            patch("src.services.reminders.now_aware", return_value=fake_now),
            patch("src.services.reminders.load_config", return_value=_mock_cfg),
        ):
            await check_and_send_reminders(_make_app(bot, sm))

        bot.send_message.assert_awaited_once()
        text = bot.send_message.await_args[1]["text"]
        assert "Podsetnik" in text
        assert "danas" in text

    async def test_skips_if_reminder_already_sent(self, make_apt):
        today = date.today()
        apt = make_apt(
            appointment_date=today,
            start_time=time(10, 0),
            reminder_sent_24h=True,
            reminder_sent_2h=True,
        )

        bot = AsyncMock()
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [apt]
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        fake_now = datetime.combine(
            today, time(10, 0), tzinfo=ZoneInfo("Europe/Belgrade")
        ) - timedelta(hours=1, minutes=55)
        with (
            patch("src.services.reminders.now_aware", return_value=fake_now),
            patch("src.services.reminders.load_config", return_value=_mock_cfg),
        ):
            await check_and_send_reminders(_make_app(bot, sm))

        bot.send_message.assert_not_awaited()

    async def test_skips_if_no_client_id(self, make_apt):
        today = date.today()
        apt = make_apt(appointment_date=today, client_telegram_id=None)

        bot = AsyncMock()
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [apt]
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        fake_now = datetime.combine(
            today, time(10, 0), tzinfo=ZoneInfo("Europe/Belgrade")
        ) - timedelta(hours=1, minutes=55)
        with (
            patch("src.services.reminders.now_aware", return_value=fake_now),
            patch("src.services.reminders.load_config", return_value=_mock_cfg),
        ):
            await check_and_send_reminders(_make_app(bot, sm))

        bot.send_message.assert_not_awaited()

    async def test_flushes_undelivered_owner_messages(self):
        bot = AsyncMock()
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = []
        sm = MagicMock(return_value=session)

        app = _make_app(bot, sm)
        app.bot_data["_owner_db_id"] = 42

        with (
            patch("src.services.reminders.now_aware", return_value=datetime.now(ZoneInfo("Europe/Belgrade"))),
            patch("src.services.reminders.load_config", return_value=_mock_cfg),
            patch(
                "src.services.reminders.flush_undelivered",
                new_callable=AsyncMock,
            ) as mock_flush,
        ):
            await check_and_send_reminders(app)

        mock_flush.assert_awaited_once_with(sm, 42, bot, _mock_cfg)

    async def test_does_not_flush_without_owner_db_id(self):
        bot = AsyncMock()
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = []
        sm = MagicMock(return_value=session)

        with (
            patch("src.services.reminders.now_aware", return_value=datetime.now(ZoneInfo("Europe/Belgrade"))),
            patch("src.services.reminders.load_config", return_value=_mock_cfg),
            patch(
                "src.services.reminders.flush_undelivered",
                new_callable=AsyncMock,
            ) as mock_flush,
        ):
            await check_and_send_reminders(_make_app(bot, sm))

        mock_flush.assert_not_awaited()

    async def test_flush_failure_does_not_break_reminders(self, make_apt):
        future = date.today() + timedelta(days=1)
        apt = make_apt(appointment_date=future, start_time=time(10, 0))

        bot = AsyncMock()
        session = AsyncMock()
        session.__aenter__.return_value = session
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [apt]
        sm = MagicMock(return_value=session)

        app = _make_app(bot, sm)
        app.bot_data["_owner_db_id"] = 42

        fake_now = datetime.combine(
            future, time(10, 0), tzinfo=ZoneInfo("Europe/Belgrade")
        ) - timedelta(hours=23, minutes=55)
        with (
            patch("src.services.reminders.now_aware", return_value=fake_now),
            patch("src.services.reminders.load_config", return_value=_mock_cfg),
            patch(
                "src.services.reminders.flush_undelivered",
                new_callable=AsyncMock,
                side_effect=RuntimeError("flush boom"),
            ),
        ):
            await check_and_send_reminders(app)

        bot.send_message.assert_awaited_once()
        text = bot.send_message.await_args[1]["text"]
        assert "Podsetnik" in text

    async def test_handles_send_failure_gracefully(self, make_apt):
        today = date.today()
        apt = make_apt(appointment_date=today, start_time=time(10, 0))

        bot = AsyncMock()
        bot.send_message.side_effect = Exception("Telegram API error")

        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [apt]
        session.__aenter__.return_value = session

        sm = MagicMock(return_value=session)

        fake_now = datetime.combine(
            today, time(10, 0), tzinfo=ZoneInfo("Europe/Belgrade")
        ) - timedelta(hours=1, minutes=55)
        with (
            patch("src.services.reminders.now_aware", return_value=fake_now),
            patch("src.services.reminders.load_config", return_value=_mock_cfg),
        ):
            await check_and_send_reminders(_make_app(bot, sm))

        bot.send_message.assert_awaited_once()

    async def test_reminder_loop_waits_and_continues(self):
        app = MagicMock()
        app.bot_data = {}

        with (
            patch(
                "src.services.reminders.check_and_send_reminders", return_value=None
            ) as mock_check,
            patch("src.services.reminders.asyncio.sleep", side_effect=[None, KeyboardInterrupt]),
        ):
            with pytest.raises(KeyboardInterrupt):
                await reminder_loop(app)

        assert mock_check.await_count == 2
