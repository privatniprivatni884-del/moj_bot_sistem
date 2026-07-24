from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram.ext import CallbackQueryHandler, CommandHandler

from src.handlers.promotion import (
    cmd_promotion,
    handle_promo_callback,
    promotion_callback_handler,
    promotion_handler,
)
from src.models.child import ClientHistory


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


def _make_client(
    cid: int = 1, tg_id: int = 12345, last_notified: datetime | None = None
) -> MagicMock:
    c = MagicMock(spec=ClientHistory)
    c.id = cid
    c.client_telegram_id = tg_id
    c.client_name = "Klijent"
    c.last_notified_at = last_notified
    c.owner_id = 1
    return c


def _mock_session_with_owner(scalar_result=None):
    session = AsyncMock()
    session.__aenter__.return_value = session

    owner_mock = MagicMock()
    owner_mock.scalar_one_or_none.return_value = MagicMock()

    results = [owner_mock]
    if scalar_result is not None:
        m = MagicMock()
        m.scalars.return_value.all.return_value = scalar_result
        results.append(m)

    session.execute = AsyncMock(side_effect=results)
    session.commit = AsyncMock()
    return session


class TestCmdPromotion:
    @patch("src.handlers.promotion.load_config")
    async def test_not_owner_rejected(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.effective_user.id = 999
        await cmd_promotion(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once()
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Samo vlasnik" in args

    @patch("src.handlers.promotion.load_config")
    async def test_no_args(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = []
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        await cmd_promotion(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Koristi" in args

    @patch("src.handlers.promotion.load_config")
    async def test_shows_confirmation(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_context.args = ["Akcija!", "-20%"]
        mock_context.bot_data["_sessionmaker"] = MagicMock()
        await cmd_promotion(mock_update, mock_context)
        args = mock_update.message.reply_text.call_args[0][0]
        assert "Poslati promociju" in args
        assert "Akcija! -20%" in args

    @patch("src.handlers.promotion.load_config")
    async def test_promotion_no_database(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_context.args = ["promo"]
        mock_load.return_value = mock_cfg
        mock_context.bot_data["_sessionmaker"] = None
        await cmd_promotion(mock_update, mock_context)
        mock_update.message.reply_text.assert_awaited_once_with("Greška: baza nije dostupna.")


class TestPromoCallback:
    @patch("src.handlers.promotion.load_config")
    async def test_cancel(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "promo_cancel"
        mock_context.user_data["pending_promo_text"] = "test"
        await handle_promo_callback(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_awaited_once_with("Promocija otkazana.")
        assert "pending_promo_text" not in mock_context.user_data

    @patch("src.handlers.promotion.load_config")
    async def test_confirm_sends_to_clients(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "promo_confirm"
        mock_context.user_data["pending_promo_text"] = "Akcija!"
        client1 = _make_client(1, 111)
        client2 = _make_client(2, 222)
        session = _mock_session_with_owner(scalar_result=[client1, client2])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot.send_message = AsyncMock()
        await handle_promo_callback(mock_update, mock_context)
        assert mock_context.bot.send_message.call_count == 2
        session.commit.assert_awaited_once()
        args = mock_update.callback_query.edit_message_text.call_args[0][0]
        assert "poslata 2" in args

    @patch("src.handlers.promotion.load_config")
    async def test_anti_spam_skips_recently_notified(
        self, mock_load, mock_update, mock_context, mock_cfg
    ):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "promo_confirm"
        mock_context.user_data["pending_promo_text"] = "Akcija!"
        now = datetime.now(timezone.utc)
        client_recent = _make_client(1, 111, last_notified=now - timedelta(hours=1))
        client_old = _make_client(2, 222, last_notified=now - timedelta(days=30))
        session = _mock_session_with_owner(scalar_result=[client_recent, client_old])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot.send_message = AsyncMock()
        await handle_promo_callback(mock_update, mock_context)
        assert mock_context.bot.send_message.call_count == 1
        args = mock_update.callback_query.edit_message_text.call_args[0][0]
        assert "Preskočeno 1" in args

    @patch("src.handlers.promotion.load_config")
    async def test_unknown_callback(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "unknown_data"
        await handle_promo_callback(mock_update, mock_context)
        mock_update.callback_query.answer.assert_awaited_once()
        mock_update.callback_query.edit_message_text.assert_not_called()

    @patch("src.handlers.promotion.load_config")
    async def test_no_pending_text(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "promo_confirm"
        await handle_promo_callback(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_awaited_once_with(
            "Nema pending promocije."
        )

    @patch("src.handlers.promotion.load_config")
    async def test_confirm_no_database(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "promo_confirm"
        mock_context.user_data["pending_promo_text"] = "Akcija!"
        mock_context.bot_data["_sessionmaker"] = None
        await handle_promo_callback(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_awaited_once_with(
            "Greška: baza nije dostupna."
        )

    @patch("src.handlers.promotion.load_config")
    async def test_confirm_owner_not_found(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "promo_confirm"
        mock_context.user_data["pending_promo_text"] = "Akcija!"
        session = AsyncMock()
        session.__aenter__.return_value = session
        owner_mock = MagicMock()
        owner_mock.scalar_one_or_none.return_value = None
        session.execute = AsyncMock(return_value=owner_mock)
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        await handle_promo_callback(mock_update, mock_context)
        mock_update.callback_query.edit_message_text.assert_awaited_once_with(
            "Greška: vlasnik nije pronađen."
        )

    @patch("src.handlers.promotion.load_config")
    async def test_send_exception(self, mock_load, mock_update, mock_context, mock_cfg):
        mock_load.return_value = mock_cfg
        mock_update.callback_query = AsyncMock()
        mock_update.callback_query.data = "promo_confirm"
        mock_context.user_data["pending_promo_text"] = "Akcija!"
        client1 = _make_client(1, 111)
        session = _mock_session_with_owner(scalar_result=[client1])
        sm = MagicMock(return_value=session)
        mock_context.bot_data["_sessionmaker"] = sm
        mock_context.bot.send_message = AsyncMock(side_effect=Exception("API error"))
        await handle_promo_callback(mock_update, mock_context)
        mock_context.bot.send_message.assert_awaited_once()
        args = mock_update.callback_query.edit_message_text.call_args[0][0]
        assert "poslata 0" in args

    def test_handler_types(self):
        assert isinstance(promotion_handler, CommandHandler)
        assert isinstance(promotion_callback_handler, CallbackQueryHandler)
