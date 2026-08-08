from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Update
from telegram.ext import CommandHandler, MessageHandler

from src.decorators.owner_check import require_owner
from src.handlers.unmet_demand import handle_unmet_demand, unmet_demand_handler
from src.models.child import UnmetDemand


@pytest.fixture
def mock_update() -> MagicMock:
    update = MagicMock(spec=Update)
    update.message = AsyncMock()
    update.message.text = "Zdravo, kako se zakazuje termin?"
    update.effective_user = MagicMock()
    update.effective_user.id = 123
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
    cfg.bot.owner_id = 456
    return cfg


def _mock_sm(owner_mock=None):
    session = AsyncMock()
    session.execute.return_value = MagicMock()
    session.execute.return_value.scalar_one_or_none.return_value = owner_mock
    cm = AsyncMock()
    cm.__aenter__.return_value = session
    sm = MagicMock()
    sm.return_value = cm
    return sm, session


class TestHandleUnmetDemand:
    @patch("src.handlers.unmet_demand.load_config")
    async def test_skips_owner(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_update.effective_user.id = mock_cfg.bot.owner_id
        mock_load.return_value = mock_cfg
        await handle_unmet_demand(mock_update, mock_context)
        mock_update.message.reply_text.assert_not_called()

    @patch("src.handlers.unmet_demand.load_config")
    async def test_skips_no_db(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.bot_data["_sessionmaker"] = None
        mock_load.return_value = mock_cfg
        await handle_unmet_demand(mock_update, mock_context)
        mock_update.message.reply_text.assert_not_called()

    @patch("src.handlers.unmet_demand.load_config")
    async def test_logs_without_reply(self, mock_load, mock_update, mock_context, mock_cfg):
        owner_mock = MagicMock()
        owner_mock.id = 1
        sm, session = _mock_sm(owner_mock)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg
        await handle_unmet_demand(mock_update, mock_context)
        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert isinstance(added, UnmetDemand)
        assert added.client_message == "Zdravo, kako se zakazuje termin?"
        assert added.client_telegram_id == 123
        session.commit.assert_awaited_once()
        mock_update.message.reply_text.assert_not_called()

    @patch("src.handlers.unmet_demand.load_config")
    async def test_detects_group_booking_feature(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_update.message.text = "Zelim da zakazem za troje ljudi"
        owner_mock = MagicMock()
        owner_mock.id = 1
        # First session: UnmetDemand log, second session: log_feature_request
        session1 = AsyncMock()
        session1.execute.return_value = MagicMock()
        session1.execute.return_value.scalar_one_or_none.return_value = owner_mock
        cm1 = AsyncMock()
        cm1.__aenter__.return_value = session1

        owner2 = MagicMock()
        owner2.id = 1
        session2 = AsyncMock()
        session2.execute.return_value = MagicMock()
        session2.execute.return_value.scalar_one_or_none.return_value = owner2
        cm2 = AsyncMock()
        cm2.__aenter__.return_value = session2

        sm = MagicMock()
        sm.side_effect = [cm1, cm2]
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg

        await handle_unmet_demand(mock_update, mock_context)
        session1.add.assert_called_once()
        session1.commit.assert_awaited_once()
        session2.add.assert_called_once()
        added_feature = session2.add.call_args[0][0]
        assert added_feature.request_type == "group_booking"
        mock_update.message.reply_text.assert_not_called()

    @patch("src.handlers.unmet_demand.load_config")
    async def test_detects_online_payment_feature(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_update.message.text = "Mogu li platiti karticom?"
        owner_mock = MagicMock()
        owner_mock.id = 1
        session1 = AsyncMock()
        session1.execute.return_value = MagicMock()
        session1.execute.return_value.scalar_one_or_none.return_value = owner_mock
        cm1 = AsyncMock()
        cm1.__aenter__.return_value = session1

        owner2 = MagicMock()
        owner2.id = 1
        session2 = AsyncMock()
        session2.execute.return_value = MagicMock()
        session2.execute.return_value.scalar_one_or_none.return_value = owner2
        cm2 = AsyncMock()
        cm2.__aenter__.return_value = session2

        sm = MagicMock()
        sm.side_effect = [cm1, cm2]
        mock_context.bot_data["_sessionmaker"] = sm
        mock_load.return_value = mock_cfg

        await handle_unmet_demand(mock_update, mock_context)
        session2.add.assert_called_once()
        added_feature = session2.add.call_args[0][0]
        assert added_feature.request_type == "online_payment"

    def test_handler_type(self):
        assert isinstance(unmet_demand_handler, MessageHandler)


class TestNeostvareniCmd:
    @pytest.fixture
    def mock_update(self) -> MagicMock:
        update = MagicMock(spec=Update)
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 456
        return update

    @pytest.fixture
    def mock_context(self) -> MagicMock:
        ctx = MagicMock()
        ctx.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
        ctx.user_data = {}
        return ctx

    @patch("src.decorators.owner_check.load_config")
    async def test_no_sessionmaker(self, mock_load, mock_update, mock_context, mock_cfg):
        from src.handlers.unmet_demand import _neostvareni_cmd

        mock_load.return_value = mock_cfg
        await _neostvareni_cmd(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: sesija nije dostupna.")

    @patch("src.decorators.owner_check.load_config")
    async def test_no_demands(self, mock_load, mock_update, mock_context, mock_cfg):
        from src.handlers.unmet_demand import _neostvareni_cmd

        mock_load.return_value = mock_cfg
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        await _neostvareni_cmd(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Nema neostvarenih zahteva.")

    @patch("src.decorators.owner_check.load_config")
    async def test_shows_demands(self, mock_load, mock_update, mock_context, mock_cfg):
        from src.handlers.unmet_demand import _neostvareni_cmd

        mock_load.return_value = mock_cfg
        d1 = MagicMock()
        d1.client_message = "Zelim da zakazem za troje"
        d2 = MagicMock()
        d2.client_message = "Da li prihvatate kartice?"
        session = AsyncMock()
        session.__aenter__.return_value = session
        result = MagicMock()
        result.scalars.return_value.all.return_value = [d1, d2]
        session.execute = AsyncMock(return_value=result)
        sm = MagicMock()
        sm.return_value.__aenter__.return_value = session
        mock_context.bot_data["_sessionmaker"] = sm
        await _neostvareni_cmd(mock_update, mock_context)
        txt = mock_update.message.reply_text.call_args[0][0]
        assert "Poslednji neostvareni zahtevi" in txt
        assert "Zelim da zakazem za troje" in txt
        assert "Da li prihvatate kartice" in txt

    def test_rejects_non_owner(self, mock_update, mock_context):
        from src.handlers.unmet_demand import _neostvareni_cmd

        mock_update.effective_user.id = 123
        mock_update.message.reply_text = AsyncMock()
        import asyncio

        asyncio.run(require_owner(_neostvareni_cmd)(mock_update, mock_context))
        mock_update.message.reply_text.assert_awaited_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    def test_handler_type(self):
        from src.handlers.unmet_demand import neostvareni_handler

        assert isinstance(neostvareni_handler, CommandHandler)
        assert neostvareni_handler.commands == frozenset({"neostvareni_zahtevi"})
