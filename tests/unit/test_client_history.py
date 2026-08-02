from __future__ import annotations

import asyncio
from datetime import date, datetime, time, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from zoneinfo import ZoneInfo

from src.models.child import Appointment, ClientHistory
from src.services.client_history import (
    check_no_shows,
    no_show_loop,
    update_client_history,
)

FIXED_NOW = datetime(2026, 7, 21, 10, 0)
FIXED_NOW_AWARE = datetime(2026, 7, 21, 10, 0, tzinfo=ZoneInfo("Europe/Belgrade"))

_mock_cfg = MagicMock()
_mock_cfg.bot.timezone = "Europe/Belgrade"


class TestUpdateClientHistory:
    async def test_creates_new_entry(self):
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = None

        with patch("src.services.client_history.now_aware", return_value=FIXED_NOW):
            await update_client_history(
                session,
                owner_id=1,
                client_telegram_id=12345,
                client_name="Marko",
                client_phone="+38161123456",
                service_price=15.0,
            )

        session.add.assert_called_once()
        ch = session.add.call_args[0][0]
        assert isinstance(ch, ClientHistory)
        assert ch.client_name == "Marko"
        assert ch.total_visits == 1
        assert ch.total_spent == 15.0
        assert ch.first_visit == FIXED_NOW
        assert ch.last_visit == FIXED_NOW

    async def test_updates_existing_by_telegram_id(self):
        existing = ClientHistory(
            owner_id=1,
            client_telegram_id=12345,
            client_name="Marko",
            total_visits=3,
            total_spent=30.0,
        )
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = existing

        with patch("src.services.client_history.now_aware", return_value=FIXED_NOW):
            await update_client_history(
                session,
                owner_id=1,
                client_telegram_id=12345,
                client_name="Marko",
                client_phone="",
                service_price=15.0,
            )

        session.add.assert_not_called()
        assert existing.total_visits == 4
        assert existing.total_spent == 45.0
        assert existing.last_visit == FIXED_NOW

    async def test_creates_new_when_no_telegram_id(self):
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = None

        await update_client_history(
            session,
            owner_id=1,
            client_telegram_id=None,
            client_name="Pera",
            client_phone="+38161111111",
            service_price=10.0,
        )

        session.add.assert_called_once()
        ch = session.add.call_args[0][0]
        assert ch.client_name == "Pera"
        assert ch.total_visits == 1

    async def test_updates_existing_by_name_and_phone(self):
        existing = ClientHistory(
            owner_id=1,
            client_telegram_id=None,
            client_name="Pera",
            client_phone="+38161111111",
            total_visits=2,
            total_spent=20.0,
        )
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = existing

        await update_client_history(
            session,
            owner_id=1,
            client_telegram_id=None,
            client_name="Pera",
            client_phone="+38161111111",
            service_price=10.0,
        )

        session.add.assert_not_called()
        assert existing.total_visits == 3
        assert existing.total_spent == 30.0


class TestCheckNoShows:
    def _make_apt(self, **kw) -> MagicMock:
        apt = MagicMock(spec=Appointment)
        apt.id = kw.get("id", 1)
        apt.owner_id = 1
        apt.client_telegram_id = kw.get("client_telegram_id", 12345)
        apt.client_name = kw.get("client_name", "Marko")
        apt.appointment_date = kw.get("appointment_date", date.today())
        apt.start_time = kw.get("start_time", time(9, 0))
        apt.end_time = kw.get("end_time", time(9, 30))
        apt.status = "confirmed"
        return apt

    async def test_marks_old_apt_as_no_show(self):
        yesterday = date.today() - timedelta(days=1)
        apt = self._make_apt(
            appointment_date=yesterday, start_time=time(9, 0), end_time=time(9, 30)
        )

        db_apt = MagicMock()
        db_apt.client_telegram_id = 12345
        db_apt.client_name = "Marko"
        inner_result = MagicMock()
        inner_result.scalar_one_or_none.return_value = db_apt

        ch_result = MagicMock()
        ch_result.scalar_one_or_none.return_value = None

        query_result = MagicMock()
        query_result.scalars.return_value.all.return_value = [apt]

        session = AsyncMock()
        session.execute = AsyncMock(
            side_effect=[query_result, ch_result, inner_result, inner_result]
        )
        session.__aenter__.return_value = session

        sm = MagicMock()
        sm.return_value = session

        app = MagicMock()
        app.bot_data = {"_sessionmaker": sm, "_bot_id": "test_bot"}

        fake_now = datetime.combine(yesterday, time(14, 0), tzinfo=ZoneInfo("Europe/Belgrade"))
        with (
            patch("src.services.client_history.now_aware", return_value=fake_now),
            patch("src.services.client_history.load_config", return_value=_mock_cfg),
        ):
            await check_no_shows(app)

        assert db_apt.status == "no_show"

    async def test_skips_recent_apt_still_in_grace(self):
        today = date.today()
        apt = self._make_apt(appointment_date=today, start_time=time(9, 0), end_time=time(9, 30))

        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalars.return_value.all.return_value = [apt]
        session.__aenter__.return_value = session

        sm = MagicMock()
        sm.return_value = session

        app = MagicMock()
        app.bot_data = {"_sessionmaker": sm, "_bot_id": "test_bot"}

        fake_now = datetime.combine(today, time(10, 0), tzinfo=ZoneInfo("Europe/Belgrade"))
        with (
            patch("src.services.client_history.now_aware", return_value=fake_now),
            patch("src.services.client_history.load_config", return_value=_mock_cfg),
        ):
            await check_no_shows(app)

        assert apt.status == "confirmed"


class TestNoShowLoop:
    async def test_calls_check_no_shows(self):
        app = MagicMock()

        with (
            patch("src.services.client_history.check_no_shows", AsyncMock()) as mock_check,
            patch(
                "src.services.client_history.asyncio.sleep",
                side_effect=[asyncio.sleep(0), asyncio.CancelledError()],
            ),
        ):
            task = asyncio.create_task(no_show_loop(app))
            await asyncio.sleep(0)
            try:
                await task
            except asyncio.CancelledError:
                pass

        mock_check.assert_awaited_once_with(app)

    async def test_continues_on_exception(self):
        app = MagicMock()

        async def check_side_effect(app):
            raise ValueError("check error")

        with (
            patch("src.services.client_history.check_no_shows", check_side_effect),
            patch(
                "src.services.client_history.asyncio.sleep",
                side_effect=[asyncio.sleep(0), asyncio.CancelledError()],
            ),
        ):
            task = asyncio.create_task(no_show_loop(app))
            await asyncio.sleep(0)
            try:
                await task
            except asyncio.CancelledError:
                pass


class TestCheckNoShowsExtended:
    async def test_returns_early_without_sessionmaker(self):
        app = MagicMock()
        app.bot_data = {}
        await check_no_shows(app)

    async def test_increment_no_show_by_name(self):
        yesterday = date.today() - timedelta(days=1)
        apt = MagicMock(spec=Appointment)
        apt.id = 1
        apt.owner_id = 1
        apt.client_telegram_id = None
        apt.client_name = "Pera"
        apt.appointment_date = yesterday
        apt.start_time = time(9, 0)
        apt.end_time = time(9, 30)
        apt.status = "confirmed"

        db_apt = MagicMock()
        db_apt.client_telegram_id = None
        db_apt.client_name = "Pera"

        ch_result = MagicMock()
        ch_result.scalar_one_or_none.return_value = None

        inner_result = MagicMock()
        inner_result.scalar_one_or_none.return_value = db_apt

        query_result = MagicMock()
        query_result.scalars.return_value.all.return_value = [apt]

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[query_result, ch_result, inner_result])
        session.__aenter__.return_value = session

        sm = MagicMock()
        sm.return_value = session

        app = MagicMock()
        app.bot_data = {"_sessionmaker": sm, "_bot_id": "test_bot"}

        fake_now = datetime.combine(yesterday, time(14, 0), tzinfo=ZoneInfo("Europe/Belgrade"))
        with (
            patch("src.services.client_history.now_aware", return_value=fake_now),
            patch("src.services.client_history.load_config", return_value=_mock_cfg),
        ):
            await check_no_shows(app)

        assert db_apt.status == "no_show"

    async def test_increment_no_show_existing_entry(self):
        yesterday = date.today() - timedelta(days=1)
        apt = MagicMock(spec=Appointment)
        apt.id = 1
        apt.owner_id = 1
        apt.client_telegram_id = 12345
        apt.client_name = "Marko"
        apt.appointment_date = yesterday
        apt.start_time = time(9, 0)
        apt.end_time = time(9, 30)
        apt.status = "confirmed"

        db_apt = MagicMock()
        db_apt.client_telegram_id = 12345
        db_apt.client_name = "Marko"

        existing_ch = MagicMock(spec=ClientHistory)
        existing_ch.total_no_shows = 2

        query_result = MagicMock()
        query_result.scalars.return_value.all.return_value = [apt]

        ch_result = MagicMock()
        ch_result.scalar_one_or_none.return_value = existing_ch

        inner_result = MagicMock()
        inner_result.scalar_one_or_none.return_value = db_apt

        session = AsyncMock()
        session.execute = AsyncMock(side_effect=[query_result, ch_result, inner_result])
        session.__aenter__.return_value = session

        sm = MagicMock()
        sm.return_value = session

        app = MagicMock()
        app.bot_data = {"_sessionmaker": sm, "_bot_id": "test_bot"}

        fake_now = datetime.combine(yesterday, time(14, 0), tzinfo=ZoneInfo("Europe/Belgrade"))
        with (
            patch("src.services.client_history.now_aware", return_value=fake_now),
            patch("src.services.client_history.load_config", return_value=_mock_cfg),
        ):
            await check_no_shows(app)

        assert existing_ch.total_no_shows == 3
        assert db_apt.status == "no_show"
