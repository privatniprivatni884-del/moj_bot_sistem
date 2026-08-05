from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from telegram import Update, User
from telegram.ext import ContextTypes


class TestRequireOwner:
    async def test_allows_owner(self):
        from src.godfather.telegram.auth import require_owner

        update = MagicMock(spec=Update)
        update.effective_user = MagicMock(spec=User)
        update.effective_user.id = 5718409587
        context = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
        context.application.bot_data = {"owner_id": 5718409587}

        try:
            require_owner(update, context)
        except Exception as e:
            pytest.fail(f"Unexpected exception: {e}")

    async def test_rejects_non_owner(self):
        from src.godfather.telegram.auth import require_owner

        update = MagicMock(spec=Update)
        update.effective_user = MagicMock(spec=User)
        update.effective_user.id = 12345
        context = MagicMock(spec=ContextTypes.DEFAULT_TYPE)
        context.application.bot_data = {"owner_id": 5718409587}

        with pytest.raises(Exception) as exc_info:
            require_owner(update, context)
        assert "nisi owner" in str(exc_info.value).lower()

    async def test_rejects_no_user(self):
        from src.godfather.telegram.auth import require_owner

        update = MagicMock(spec=Update)
        update.effective_user = None
        context = MagicMock(spec=ContextTypes.DEFAULT_TYPE)

        with pytest.raises(Exception) as exc_info:
            require_owner(update, context)
        assert "nisi owner" in str(exc_info.value).lower()
