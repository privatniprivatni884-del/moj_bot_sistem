from __future__ import annotations

from datetime import date, time, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from src.bot.child.client_views import (
    show_client_info,
    show_my_appointments_view,
    show_services,
)


def _reply_kwargs(update):
    return update.message.reply_text.call_args[1]


def _button_data(kb):
    return [btn.callback_data for row in kb.inline_keyboard for btn in row]


class TestShowClientInfo:
    def _ctx(self):
        update = MagicMock()
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.bot_data = {"_bot_id": "config"}
        return update, context

    async def test_shows_location_phone_and_hours(self):
        update, context = self._ctx()
        cfg = MagicMock()
        cfg.bot.location = "Knez Mihailova 5, Beograd"
        cfg.bot.owner_id = 8855637769
        sch = MagicMock()
        sch.day_of_week = 1
        sch.start_time = "09:00"
        sch.end_time = "17:00"
        cfg.bot.schedule = [sch]
        owner = MagicMock()
        owner.phone = "+38160123456"
        result = MagicMock()
        result.scalar_one_or_none.return_value = owner
        session = MagicMock()
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context.bot_data["_sessionmaker"] = sm
        with patch("src.bot.child.load_config", return_value=cfg):
            await show_client_info(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Knez Mihailova" in text
        assert "+38160123456" in text
        assert "uto" in text
        assert "09:00 — 17:00" in text
        assert "sub:close" in str(_reply_kwargs(update)["reply_markup"])

    async def test_omits_phone_line_when_owner_missing(self):
        update, context = self._ctx()
        cfg = MagicMock()
        cfg.bot.location = "Knez Mihailova 5, Beograd"
        cfg.bot.owner_id = 8855637769
        cfg.bot.schedule = []
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session = MagicMock()
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context.bot_data["_sessionmaker"] = sm
        with patch("src.bot.child.load_config", return_value=cfg):
            await show_client_info(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "po dogovoru" in text
        assert "📞" not in text
        assert "sub:close" in str(_reply_kwargs(update)["reply_markup"])

    async def test_falls_back_to_by_arrangement_without_schedule(self):
        update, context = self._ctx()
        cfg = MagicMock()
        cfg.bot.location = ""
        cfg.bot.schedule = []
        with patch("src.bot.child.load_config", return_value=cfg):
            await show_client_info(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "po dogovoru" in text
        assert "sub:close" in str(_reply_kwargs(update)["reply_markup"])


class TestShowMyAppointmentsView:
    def _ctx(self):
        update = MagicMock()
        update.effective_user.id = 123
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.bot_data = {"_bot_id": "config"}
        return update, context

    def _sm_with(self, apts):
        result = MagicMock()
        result.scalars.return_value.all.return_value = apts
        session = MagicMock()
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        return sm

    async def test_no_user_returns(self):
        update, context = self._ctx()
        update.effective_user = None
        await show_my_appointments_view(update, context)
        update.message.reply_text.assert_not_awaited()

    async def test_no_sessionmaker_replies_error(self):
        update, context = self._ctx()
        await show_my_appointments_view(update, context)
        update.message.reply_text.assert_awaited_once_with(
            "Greška: baza podataka nije dostupna."
        )

    async def test_no_appointments_replies_empty(self):
        update, context = self._ctx()
        context.bot_data["_sessionmaker"] = self._sm_with([])
        await show_my_appointments_view(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Nemate zakazanih termina." in text
        assert "sub:close" in str(_reply_kwargs(update)["reply_markup"])

    async def test_groups_by_day_with_buttons(self):
        update, context = self._ctx()
        today = date.today()
        apt1 = MagicMock()
        apt1.id = 11
        apt1.appointment_date = today
        apt1.start_time = time(10, 0)
        apt1.client_name = "Milena"
        apt2 = MagicMock()
        apt2.id = 22
        apt2.appointment_date = today
        apt2.start_time = time(12, 30)
        apt2.client_name = None
        apt3 = MagicMock()
        apt3.id = 33
        apt3.appointment_date = today + timedelta(days=2)
        apt3.start_time = time(9, 0)
        apt3.client_name = "Marko"
        context.bot_data["_sessionmaker"] = self._sm_with([apt1, apt2, apt3])
        await show_my_appointments_view(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Danas" in text
        assert "10:00" in text
        assert "Milena" in text
        assert "12:30" in text
        assert "Vi" in text
        assert "🗓" in text
        buttons = _button_data(_reply_kwargs(update)["reply_markup"])
        assert "client_edit:11" in buttons
        assert "rebook:11" in buttons
        assert "client_edit:22" in buttons
        assert "client_edit:33" in buttons
        assert "sub:close" in buttons

    async def test_tomorrow_label(self):
        update, context = self._ctx()
        tomorrow = date.today() + timedelta(days=1)
        apt = MagicMock()
        apt.id = 1
        apt.appointment_date = tomorrow
        apt.start_time = time(8, 0)
        apt.client_name = "Ana"
        context.bot_data["_sessionmaker"] = self._sm_with([apt])
        await show_my_appointments_view(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Sutra" in text


class TestShowServices:
    def _ctx(self):
        update = MagicMock()
        update.message.reply_text = AsyncMock()
        context = MagicMock()
        context.bot_data = {"_bot_id": "config"}
        return update, context

    async def test_no_services(self):
        update, context = self._ctx()
        cfg = MagicMock()
        cfg.bot.services = []
        with patch("src.bot.child.load_config", return_value=cfg):
            await show_services(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "nema dostupnih usluga" in text
        assert "sub:close" in str(_reply_kwargs(update)["reply_markup"])

    async def test_with_services_and_promotions(self):
        update, context = self._ctx()
        cfg = MagicMock()
        svc1 = MagicMock()
        svc1.name = "Šišanje"
        svc1.duration_minutes = 30
        svc1.price = 15.0
        svc2 = MagicMock()
        svc2.name = "Brijanje"
        svc2.duration_minutes = 20
        svc2.price = 0.0
        cfg.bot.services = [svc1, svc2]
        cfg.bot.base_currency = "RSD"
        cfg.bot.display_currency = "RSD"
        cfg.bot.currency_rate = None
        cfg.bot.language = "sr"
        cfg.bot.owner_id = 123
        owner = MagicMock()
        owner.id = 42
        result = MagicMock()
        result.scalar_one_or_none.return_value = owner
        session = MagicMock()
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context.bot_data["_sessionmaker"] = sm
        promo1 = MagicMock()
        promo1.title = "Letnja akcija"
        promo1.description = ""
        promo2 = MagicMock()
        promo2.title = ""
        promo2.description = "Popust na sve"
        with (
            patch("src.bot.child.load_config", return_value=cfg),
            patch(
                "src.handlers.promotion._get_active_promotions",
                new=AsyncMock(return_value=[promo1, promo2]),
            ),
        ):
            await show_services(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Šišanje" in text
        assert "30min" in text
        assert "15 RSD" in text
        assert "Brijanje" in text
        assert "Letnja akcija" in text
        assert "Popust na sve" in text
        assert "sub:close" in str(_reply_kwargs(update)["reply_markup"])

    async def test_without_sessionmaker_skips_promotions(self):
        update, context = self._ctx()
        cfg = MagicMock()
        svc1 = MagicMock()
        svc1.name = "Šišanje"
        svc1.duration_minutes = 30
        svc1.price = 15.0
        cfg.bot.services = [svc1]
        cfg.bot.base_currency = "RSD"
        cfg.bot.display_currency = "RSD"
        cfg.bot.currency_rate = None
        cfg.bot.language = "sr"
        with patch("src.bot.child.load_config", return_value=cfg):
            await show_services(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Aktuelne akcije" not in text
        assert "sub:close" in str(_reply_kwargs(update)["reply_markup"])

    async def test_promotions_skipped_when_owner_missing(self):
        update, context = self._ctx()
        cfg = MagicMock()
        svc1 = MagicMock()
        svc1.name = "Šišanje"
        svc1.duration_minutes = 30
        svc1.price = 0.0
        cfg.bot.services = [svc1]
        cfg.bot.owner_id = 123
        result = MagicMock()
        result.scalar_one_or_none.return_value = None
        session = MagicMock()
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        context.bot_data["_sessionmaker"] = sm
        with patch("src.bot.child.load_config", return_value=cfg):
            await show_services(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Aktuelne akcije" not in text
        assert "Šišanje" in text

    async def test_promotions_survive_database_error(self):
        update, context = self._ctx()
        cfg = MagicMock()
        svc1 = MagicMock()
        svc1.name = "Šišanje"
        svc1.duration_minutes = 30
        svc1.price = 0.0
        cfg.bot.services = [svc1]
        cfg.bot.owner_id = 123
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = MagicMock()
        sm.return_value.__aenter__.side_effect = RuntimeError("db down")
        context.bot_data["_sessionmaker"] = sm
        with patch("src.bot.child.load_config", return_value=cfg):
            await show_services(update, context)
        text = update.message.reply_text.call_args[0][0]
        assert "Aktuelne akcije" not in text
        assert "Šišanje" in text
        assert "sub:close" in str(_reply_kwargs(update)["reply_markup"])
