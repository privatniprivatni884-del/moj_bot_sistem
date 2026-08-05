from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from src.models.child import FeatureRequest
from src.services.feature_request import log_feature_request


class TestLogFeatureRequest:
    async def test_logs_successfully(self):
        owner_mock = MagicMock()
        owner_mock.id = 1
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = owner_mock
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.return_value = cm

        await log_feature_request(sm, 123, "booking_overflow", "Nema termina za 2026-07-21")

        session.add.assert_called_once()
        added = session.add.call_args[0][0]
        assert isinstance(added, FeatureRequest)
        assert added.request_type == "booking_overflow"
        assert added.description == "Nema termina za 2026-07-21"
        session.commit.assert_awaited_once()

    async def test_skips_if_owner_not_found(self):
        session = AsyncMock()
        session.execute.return_value = MagicMock()
        session.execute.return_value.scalar_one_or_none.return_value = None
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm = MagicMock()
        sm.return_value = cm

        await log_feature_request(sm, 999, "booking_overflow", "test")
        session.add.assert_not_called()
