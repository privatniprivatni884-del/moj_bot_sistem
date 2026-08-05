"""Tests for owner_check decorator."""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.decorators.owner_check import require_owner


class TestRequireOwnerDecorator:
    @pytest.fixture
    def mock_update(self):
        update = MagicMock()
        update.effective_user = MagicMock()
        update.effective_user.id = 123
        update.message = AsyncMock()
        return update

    @pytest.fixture
    def mock_context(self):
        context = MagicMock()
        context.bot_data = {"_bot_id": "test_bot"}
        return context

    @patch("src.decorators.owner_check.load_config")
    async def test_allows_owner(self, mock_load_config, mock_update, mock_context):
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        mock_load_config.return_value = mock_cfg

        @require_owner
        async def test_handler(update, context):
            return "success"

        result = await test_handler(mock_update, mock_context)
        assert result == "success"
        mock_update.message.reply_text.assert_not_called()

    @patch("src.decorators.owner_check.load_config")
    async def test_rejects_non_owner(self, mock_load_config, mock_update, mock_context):
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 456  # Different owner ID
        mock_load_config.return_value = mock_cfg

        @require_owner
        async def test_handler(update, context):
            return "success"

        result = await test_handler(mock_update, mock_context)
        assert result is None
        mock_update.message.reply_text.assert_called_once_with(
            "Samo vlasnik može da koristi ovu komandu."
        )

    @patch("src.decorators.owner_check.load_config")
    async def test_handles_no_user(self, mock_load_config, mock_update, mock_context):
        mock_update.effective_user = None
        mock_cfg = MagicMock()
        mock_cfg.bot.owner_id = 123
        mock_load_config.return_value = mock_cfg

        @require_owner
        async def test_handler(update, context):
            return "success"

        result = await test_handler(mock_update, mock_context)
        assert result is None
        mock_update.message.reply_text.assert_called_once_with(
            "Nije moguće identifikovati korisnika."
        )
