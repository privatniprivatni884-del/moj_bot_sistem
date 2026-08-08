from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from telegram import Update

from src.decorators.owner_check import require_owner
from src.handlers.online_payment import handle_online_payment_toggle


class TestOnlinePaymentToggle:
    @pytest.fixture
    def mock_update(self):
        update = MagicMock(spec=Update)
        update.message = AsyncMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 123
        return update

    @pytest.fixture
    def mock_context(self):
        ctx = MagicMock()
        mock_sessionmaker = MagicMock()
        mock_session = AsyncMock()
        mock_sessionmaker.return_value.__aenter__.return_value = mock_session
        ctx.bot_data = {
            "_bot_id": "test_bot",
            "_sessionmaker": mock_sessionmaker,
            "_owner_db_id": 1,
        }
        ctx.user_data = {}
        ctx.args = []
        return ctx

    def _setup_owner(self, mock_context, accepted=False):
        mock_session = mock_context.bot_data["_sessionmaker"].return_value.__aenter__.return_value
        mock_owner = MagicMock()
        mock_owner.accepts_online_payment = accepted
        mock_result = MagicMock()
        mock_result.scalar_one_or_none.return_value = mock_owner
        mock_session.execute.return_value = mock_result
        return mock_owner

    @pytest.mark.unit
    async def test_prikazuje_trenutni_status_kad_bez_argumenata(
        self, mock_update, mock_context
    ) -> None:
        self._setup_owner(mock_context, accepted=False)
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        with (
            patch("src.handlers.online_payment.load_config", return_value=mock_cfg),
            patch("src.decorators.owner_check.load_config", return_value=mock_cfg),
        ):
            await handle_online_payment_toggle(mock_update, mock_context)

        mock_update.message.reply_text.assert_called_once()
        args, _ = mock_update.message.reply_text.call_args
        assert "ISKLJU\u010cENO" in args[0]

    @pytest.mark.unit
    async def test_ukljucuje_online_placanje(self, mock_update, mock_context) -> None:
        mock_context.args = ["on"]
        mock_owner = self._setup_owner(mock_context, accepted=False)
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        with (
            patch("src.handlers.online_payment.load_config", return_value=mock_cfg),
            patch("src.decorators.owner_check.load_config", return_value=mock_cfg),
        ):
            await handle_online_payment_toggle(mock_update, mock_context)

        assert mock_owner.accepts_online_payment is True
        mock_session = mock_context.bot_data["_sessionmaker"].return_value.__aenter__.return_value
        mock_session.commit.assert_called_once()

    @pytest.mark.unit
    async def test_iskljucuje_online_placanje(self, mock_update, mock_context) -> None:
        mock_context.args = ["off"]
        mock_owner = self._setup_owner(mock_context, accepted=True)
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        with (
            patch("src.handlers.online_payment.load_config", return_value=mock_cfg),
            patch("src.decorators.owner_check.load_config", return_value=mock_cfg),
        ):
            await handle_online_payment_toggle(mock_update, mock_context)

        assert mock_owner.accepts_online_payment is False
        mock_session = mock_context.bot_data["_sessionmaker"].return_value.__aenter__.return_value
        mock_session.commit.assert_called_once()

    @pytest.mark.unit
    async def test_ne_dozvoljava_neovlascenom_korisniku(self, mock_update, mock_context) -> None:
        mock_update.effective_user.id = 999
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        with (
            patch("src.handlers.online_payment.load_config", return_value=mock_cfg),
            patch("src.decorators.owner_check.load_config", return_value=mock_cfg),
        ):
            await require_owner(handle_online_payment_toggle)(mock_update, mock_context)

        mock_update.message.reply_text.assert_called_once_with(
            "Samo vlasnik mo\u017ee da koristi ovu komandu."
        )


class TestPaymentFlow:
    @pytest.mark.unit
    async def test_payment_step_seamlessly_integrates(self) -> None:
        from src.handlers.online_payment import show_payment_option

        owner = MagicMock()
        owner.accepts_online_payment = False
        context = MagicMock()
        context.user_data = {}

        result = await show_payment_option(MagicMock(), context, owner, 25.0)
        assert result is None

    @pytest.mark.unit
    async def test_confirm_booking_sets_payment_status_pending(self) -> None:
        from src.handlers.online_payment import handle_payment_choice

        update = MagicMock(spec=Update)
        update.callback_query = AsyncMock()
        update.callback_query.data = "pay:yes"
        update.effective_user = MagicMock()
        update.effective_user.id = 123
        update.effective_chat = MagicMock()
        update.effective_chat.id = 123

        context = MagicMock()
        context.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
        context.user_data = {}

        with patch("src.handlers.booking._confirm_booking", AsyncMock()):
            await handle_payment_choice(update, context)

        assert context.user_data.get("_payment_intent") == "pending"

    @pytest.mark.unit
    async def test_pay_no_clears_payment_intent_and_confirms(self) -> None:
        from src.handlers.online_payment import handle_payment_choice

        update = MagicMock(spec=Update)
        update.callback_query = AsyncMock()
        update.callback_query.data = "pay:no"
        update.effective_user = MagicMock()
        update.effective_user.id = 123
        update.effective_chat = MagicMock()
        update.effective_chat.id = 123

        context = MagicMock()
        context.bot_data = {"_bot_id": "test_bot", "_sessionmaker": None}
        context.user_data = {"_payment_intent": "pending"}

        with patch("src.handlers.booking._confirm_booking", AsyncMock()) as mock_confirm:
            await handle_payment_choice(update, context)

        assert context.user_data.get("_payment_intent") is None
        update.callback_query.edit_message_text.assert_not_awaited()
        mock_confirm.assert_awaited_once_with(update, context)
