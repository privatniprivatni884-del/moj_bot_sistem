from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Update
from telegram.ext import MessageHandler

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
    async def test_logs_and_replies(self, mock_load, mock_update, mock_context, mock_cfg):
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
        mock_update.message.reply_text.assert_awaited_once()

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
        mock_update.message.reply_text.assert_awaited_once()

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
