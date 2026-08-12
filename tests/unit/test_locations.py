from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from telegram import Update
from telegram.ext import CallbackQueryHandler

from src.handlers.booking import booking_callback_handler, handle_booking_callback
from src.models.base import Base
from src.models.child import Location


def _location_tables():
    names = {"owners", "locations", "services", "appointments"}
    return [t for n, t in Base.metadata.tables.items() if n in names]


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://", echo=False)
    for table in _location_tables():
        table.create(engine)
    with Session(engine) as s:
        yield s


@pytest.fixture
def mock_update_cb() -> MagicMock:
    update = MagicMock(spec=Update)
    update.callback_query = AsyncMock()
    update.callback_query.data = "svc:0"
    update.effective_user = MagicMock()
    update.effective_user.id = 123
    update.effective_user.full_name = "Test User"
    update.effective_chat = MagicMock()
    update.effective_chat.id = 123
    return update


@pytest.fixture
def mock_context() -> MagicMock:
    ctx = MagicMock()
    ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
    ctx.user_data = {}
    return ctx


@pytest.fixture
def mock_cfg():
    cfg = MagicMock()
    from types import SimpleNamespace

    svc = SimpleNamespace(name="Šišanje", duration_minutes=30, price=15.0, buffer_minutes=0)
    cfg.bot.services = [svc]
    cfg.bot.schedule = []
    cfg.bot.booking_horizon_days = 14
    cfg.bot.owner_id = 8855637769
    cfg.bot.location = "Knez Mihailova 5, Beograd"
    cfg.bot.base_currency = "RSD"
    cfg.bot.display_currency = "RSD"
    cfg.bot.currency_rate = None
    cfg.bot.language = "sr"
    return cfg


class TestLocationModel:
    def test_create(self, db_session):
        from src.models.child import Owner

        owner = Owner(telegram_id=1, name="V")
        db_session.add(owner)
        db_session.flush()
        loc = Location(owner_id=owner.id, name="Centar", address="Adresa 1")
        db_session.add(loc)
        db_session.commit()
        assert loc.id is not None
        assert loc.name == "Centar"

    def test_relationship(self, db_session):
        from src.models.child import Owner

        owner = Owner(telegram_id=1, name="V")
        db_session.add(owner)
        db_session.flush()
        loc1 = Location(owner_id=owner.id, name="Centar", address="Adresa 1")
        loc2 = Location(owner_id=owner.id, name="NBG", address="Adresa 2")
        db_session.add_all([loc1, loc2])
        db_session.commit()
        from sqlalchemy import select

        result = db_session.execute(select(Location).where(Location.owner_id == owner.id))
        assert len(result.scalars().all()) == 2


@pytest.mark.usefixtures("mock_cfg")
class TestLocationPicker:
    @patch("src.handlers.booking.load_config")
    async def test_picker_shown_when_multiple(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "svc:0"
        mock_load.return_value = mock_cfg
        loc1 = MagicMock(spec=Location)
        loc1.name = "Centar"
        loc1.address = "Adresa 1"
        loc2 = MagicMock(spec=Location)
        loc2.name = "NBG"
        loc2.address = "Adresa 2"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = [loc1, loc2]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite" in args
        kb = mock_update_cb.callback_query.edit_message_text.call_args[1]["reply_markup"]
        texts = [b[0].text for b in kb.inline_keyboard if b]
        assert "Centar" in texts
        assert "NBG" in texts

    @patch("src.handlers.booking.load_config")
    async def test_picker_skipped_when_one(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "svc:0"
        mock_load.return_value = mock_cfg
        loc = MagicMock(spec=Location)
        loc.name = "Centar"
        loc.address = "Adresa 1"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = [loc]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izabrali ste:" in args

    @patch("src.handlers.booking.load_config")
    async def test_picker_skipped_when_zero(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "svc:0"
        mock_load.return_value = mock_cfg
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await handle_booking_callback(mock_update_cb, mock_context)
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izabrali ste:" in args

    @patch("src.handlers.booking.load_config")
    async def test_selection_goes_to_dates(self, mock_load, mock_update_cb, mock_context, mock_cfg):
        mock_update_cb.callback_query.data = "loc:Centar"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_load.return_value = mock_cfg
        await handle_booking_callback(mock_update_cb, mock_context)
        assert mock_context.user_data["selected_location"] == "Centar"
        args = mock_update_cb.callback_query.edit_message_text.call_args[0][0]
        assert "Izaberite datum" in args

    @patch("src.handlers.booking.load_config")
    async def test_location_stored_on_confirm(
        self, mock_load, mock_update_cb, mock_context, mock_cfg
    ):
        mock_update_cb.callback_query.data = "book_confirm"
        mock_context.user_data["selected_service"] = mock_cfg.bot.services[0]
        mock_context.user_data["selected_location"] = "Centar"
        from datetime import date, time

        from src.services.scheduler import Slot

        mock_context.user_data["selected_slot"] = Slot(date.today(), time(10), time(10, 30))
        mock_context.user_data["selected_employee_id"] = 1
        mock_load.return_value = mock_cfg
        session = AsyncMock()
        session.__aenter__.return_value = session
        mock_owner = MagicMock()
        mock_owner.accepts_online_payment = False
        owner_result = MagicMock()
        owner_result.scalar_one_or_none.return_value = mock_owner
        svc_result = MagicMock()
        svc_result.scalar_one_or_none.return_value = MagicMock()
        none_result = MagicMock()
        none_result.scalar_one_or_none.return_value = None

        def _execute(stmt):
            sql = str(stmt)
            if "FROM owners" in sql:
                return owner_result
            if "FROM services" in sql:
                return svc_result
            return none_result

        session.execute = AsyncMock(side_effect=_execute)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot.send_message = AsyncMock()
        mock_context.bot.send_document = AsyncMock()
        with (
            patch("src.handlers.booking._generate_ics", return_value=""),
            patch("src.handlers.booking.update_client_history", AsyncMock()),
        ):
            await handle_booking_callback(mock_update_cb, mock_context)
        added = session.add.call_args[0][0]
        assert added.location == "Centar"

    def test_handler_pattern(self):
        assert isinstance(booking_callback_handler, CallbackQueryHandler)
