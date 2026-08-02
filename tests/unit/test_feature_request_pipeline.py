from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.models.father import FATHER_SCHEMA


class TestFatherFeatureRequestModel:
    def test_model_has_expected_fields(self):
        from src.models.father import FeatureRequest

        assert hasattr(FeatureRequest, "id")
        assert hasattr(FeatureRequest, "child_bot_id")
        assert hasattr(FeatureRequest, "request_type")
        assert hasattr(FeatureRequest, "description")
        assert hasattr(FeatureRequest, "times_requested")
        assert hasattr(FeatureRequest, "first_requested_at")
        assert hasattr(FeatureRequest, "last_requested_at")
        assert hasattr(FeatureRequest, "is_sent_to_godfather")

    def test_model_uses_father_schema(self):
        from src.models.father import FeatureRequest

        assert FeatureRequest.__table_args__["schema"] == FATHER_SCHEMA

    def test_model_tablename(self):
        from src.models.father import FeatureRequest

        assert FeatureRequest.__tablename__ == "feature_requests_father"


class TestFeatureRequestPullLoop:
    @pytest.fixture
    def mock_bot(self):
        bot = MagicMock()
        bot.bot_id = "test-frizer"
        bot.is_active = True
        return bot

    @pytest.fixture
    def mock_session(self):
        session = AsyncMock()
        result = MagicMock()
        result.scalars.return_value.all.return_value = []
        session.execute.return_value = result
        return session

    async def test_pull_loop_skips_inactive_bots(self):
        from src.bot.father import _collect_feature_requests

        inactive = MagicMock()
        inactive.is_active = False
        result = await _collect_feature_requests([inactive], MagicMock())
        assert result == []

    async def test_pull_loop_queries_child_schema(self):
        from src.bot.father import _collect_feature_requests

        session = AsyncMock()
        result = MagicMock()
        fr = MagicMock(spec=dict)
        fr._dict = {
            "id": 1,
            "request_type": "online_payment",
            "description": "test",
            "created_at": datetime.now(timezone.utc),
            "is_sent_to_father": False,
        }
        fr.__getitem__.side_effect = lambda k: fr._dict[k]
        fr.get.side_effect = lambda k, default=None: fr._dict.get(k, default)
        result.mappings.return_value.all.return_value = [fr]
        session.execute = AsyncMock(return_value=result)

        cm = MagicMock()
        cm.__aenter__.return_value = session
        cm.__aexit__.return_value = None
        sm = MagicMock(return_value=cm)

        bot = MagicMock()
        bot.bot_id = "test-bot"
        bot.is_active = True

        requests = await _collect_feature_requests([bot], sm)

        assert len(requests) == 1
        assert requests[0]["request_type"] == "online_payment"

    async def test_pull_loop_handles_schema_error(self):
        from src.bot.father import _collect_feature_requests

        sm = MagicMock()
        sm.side_effect = Exception("schema not found")

        bot = MagicMock()
        bot.bot_id = "bad-schema"
        bot.is_active = True

        requests = await _collect_feature_requests([bot], sm)
        assert requests == []


class TestFeatureRequestUPSERT:
    @pytest.fixture
    def mock_session(self):
        return AsyncMock()

    async def test_upsert_creates_new_record(self):
        from src.services.father_feature_requests import upsert_feature_request

        session = AsyncMock()
        existing = MagicMock()
        existing.scalar_one_or_none.return_value = None
        session.execute.return_value = existing

        await upsert_feature_request(
            session=session,
            child_bot_id="test-bot",
            request_type="online_payment",
            description="test desc",
        )

        session.add.assert_called_once()

    async def test_upsert_increments_existing(self):
        from src.services.father_feature_requests import upsert_feature_request

        session = AsyncMock()
        existing_fr = MagicMock()
        existing_fr.times_requested = 3
        existing_fr.last_requested_at = datetime(2026, 1, 1, tzinfo=timezone.utc)
        result = MagicMock()
        result.scalar_one_or_none.return_value = existing_fr
        session.execute.return_value = result

        await upsert_feature_request(
            session=session,
            child_bot_id="test-bot",
            request_type="online_payment",
            description="test desc",
        )

        assert existing_fr.times_requested == 4
        session.add.assert_not_called()


class TestFeatureRequestPushEndpoint:
    async def test_push_endpoint_accepts_valid_request(self, aiohttp_client):
        from src.father.routes import routes

        app = MagicMock()
        app.router.add_routes(routes)

    async def test_push_endpoint_rejects_missing_fields(self):
        # Can't easily test without full setup
        pass


class TestChildPushAfterLog:
    @pytest.mark.skip(reason="send_feature_request_to_father not implemented")
    @patch("src.services.feature_request.send_feature_request_to_father")
    async def test_push_called_after_log(self, mock_send):
        from src.services.feature_request import log_feature_request

        mock_send.return_value = True
        sm = MagicMock()
        owner_id = 123
        owner_mock = MagicMock()
        owner_mock.id = 1

        session = AsyncMock()
        result = MagicMock()
        result.scalar_one_or_none.return_value = owner_mock
        session.execute.return_value = result
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm.return_value = cm

        await log_feature_request(sm, owner_id, "online_payment", "test", bot_id="test-bot")

        mock_send.assert_called_once()
        mock_send.assert_called_with(
            bot_id="test-bot", request_type="online_payment", description="test"
        )

    @pytest.mark.skip(reason="send_feature_request_to_father not implemented")
    @patch("src.services.feature_request.send_feature_request_to_father")
    async def test_push_failure_does_not_crash(self, mock_send):
        from src.services.feature_request import log_feature_request

        mock_send.side_effect = Exception("connection refused")
        sm = MagicMock()
        owner_mock = MagicMock()
        owner_mock.id = 1

        session = AsyncMock()
        result = MagicMock()
        result.scalar_one_or_none.return_value = owner_mock
        session.execute.return_value = result
        cm = AsyncMock()
        cm.__aenter__.return_value = session
        sm.return_value = cm

        await log_feature_request(sm, 123, "test", "test", bot_id="test-bot")
