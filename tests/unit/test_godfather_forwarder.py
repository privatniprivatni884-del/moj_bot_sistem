from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.services.godfather_forwarder import (
    _aggregate_system_report,
    forward_pending_feature_requests,
    forward_system_report,
)


class TestAggregateSystemReport:
    @pytest.mark.unit
    async def test_aggregate_counts_bots_and_appointments(self) -> None:
        sm = MagicMock()
        mock_session = AsyncMock()
        cm = AsyncMock()
        cm.__aenter__.return_value = mock_session
        sm.return_value = cm

        bot_result = MagicMock()
        bot_result.scalars.return_value.all.return_value = [
            MagicMock(bot_id="b1", is_active=True),
            MagicMock(bot_id="b2", is_active=True),
            MagicMock(bot_id="b3", is_active=False),
        ]
        report_result = MagicMock()
        report_result.scalars.return_value.all.return_value = [
            MagicMock(total_appointments=10, revenue=100.0),
            MagicMock(total_appointments=5, revenue=50.0),
        ]

        def execute_side_effect(*args, **kwargs):
            sql = str(args[0])
            if "bot_registry" in sql:
                return bot_result
            return report_result

        mock_session.execute = AsyncMock(side_effect=execute_side_effect)

        result = await _aggregate_system_report(sm)

        assert result["total_bots"] == 3
        assert result["active_bots"] == 2
        assert result["total_appointments"] == 15
        assert result["total_revenue"] == 150.0

    @pytest.mark.unit
    async def test_aggregate_empty_db(self) -> None:
        sm = MagicMock()
        mock_session = AsyncMock()
        cm = AsyncMock()
        cm.__aenter__.return_value = mock_session
        sm.return_value = cm

        empty_result = MagicMock()
        empty_result.scalars.return_value.all.return_value = []

        def execute_side_effect(*args, **kwargs):
            sql = str(args[0])
            if "bot_registry" in sql:
                return empty_result
            return empty_result

        mock_session.execute = AsyncMock(side_effect=execute_side_effect)

        result = await _aggregate_system_report(sm)

        assert result["total_bots"] == 0
        assert result["active_bots"] == 0
        assert result["total_appointments"] == 0
        assert result["total_revenue"] == 0.0


class TestForwardSystemReport:
    @pytest.mark.unit
    async def test_forward_via_api_success(self) -> None:
        app = MagicMock()
        app["db_cfg"] = MagicMock()
        app["db_cfg"].url = "sqlite://"

        sm = MagicMock()
        with (
            patch(
                "src.services.godfather_forwarder.get_sessionmaker",
                return_value=sm,
            ),
            patch(
                "src.services.godfather_forwarder.get_godfather_sessionmaker",
            ),
            patch(
                "src.services.godfather_forwarder.post_system_report",
                AsyncMock(return_value=True),
            ) as mock_post,
            patch(
                "src.services.godfather_forwarder._aggregate_system_report",
                AsyncMock(
                    return_value={
                        "father_id": "f1",
                        "total_bots": 3,
                        "active_bots": 2,
                        "total_appointments": 15,
                        "total_revenue": 150.0,
                        "total_clients": 8,
                        "trends": "",
                    }
                ),
            ),
            patch(
                "src.services.godfather_forwarder._load_config",
            ),
        ):
            result = await forward_system_report(app)

        assert result["method"] == "api"
        assert result["success"] is True
        mock_post.assert_called_once()

    @pytest.mark.unit
    async def test_forward_falls_back_to_db(self) -> None:
        app = MagicMock()
        app["db_cfg"] = MagicMock()

        sm = MagicMock()
        mock_gf_session = AsyncMock()
        mock_gf_sm = MagicMock()
        mock_gf_sm.return_value.__aenter__.return_value = mock_gf_session

        with (
            patch(
                "src.services.godfather_forwarder.get_sessionmaker",
                return_value=sm,
            ),
            patch(
                "src.services.godfather_forwarder.get_godfather_sessionmaker",
                return_value=mock_gf_sm,
            ),
            patch(
                "src.services.godfather_forwarder.post_system_report",
                AsyncMock(return_value=False),
            ) as mock_post,
            patch(
                "src.services.godfather_forwarder._aggregate_system_report",
                AsyncMock(
                    return_value={
                        "father_id": "f1",
                        "total_bots": 3,
                        "active_bots": 2,
                        "total_appointments": 15,
                        "total_revenue": 150.0,
                        "total_clients": 8,
                        "trends": "",
                    }
                ),
            ),
            patch(
                "src.services.godfather_forwarder._insert_system_report_db",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.services.godfather_forwarder._load_config",
            ),
        ):
            result = await forward_system_report(app)

        assert result["method"] == "db"
        assert result["success"] is True
        mock_post.assert_called_once()

    @pytest.mark.unit
    async def test_forward_no_db_config(self) -> None:
        app = MagicMock()
        app.get.return_value = None

        with patch(
            "src.services.godfather_forwarder._load_config",
        ):
            result = await forward_system_report(app)

        assert result["success"] is False
        assert result["error"] == "no db config"


class TestForwardFeatureRequests:
    @pytest.mark.unit
    async def test_forwards_only_unsent(self) -> None:
        app = MagicMock()
        app["db_cfg"] = MagicMock()
        app["_bot_id"] = "father1"

        sm = MagicMock()
        mock_session = AsyncMock()
        cm = AsyncMock()
        cm.__aenter__.return_value = mock_session
        sm.return_value = cm

        mock_fr_result = MagicMock()
        mock_fr_result.scalars.return_value.all.return_value = [
            MagicMock(
                id=1,
                child_bot_id="child1",
                request_type="online_payment",
                description="test",
                is_sent_to_godfather=False,
            ),
            MagicMock(
                id=2,
                child_bot_id="child2",
                request_type="group_booking",
                description="test2",
                is_sent_to_godfather=False,
            ),
        ]

        mock_session.execute = AsyncMock(return_value=mock_fr_result)

        with (
            patch(
                "src.services.godfather_forwarder.get_sessionmaker",
                return_value=sm,
            ),
            patch(
                "src.services.godfather_forwarder.post_feature_request",
                AsyncMock(return_value=True),
            ),
            patch(
                "src.services.godfather_forwarder._load_config",
            ),
        ):
            results = await forward_pending_feature_requests(app)

        assert len(results) == 2
        assert results[0]["success"] is True

    @pytest.mark.unit
    async def test_no_pending_feature_requests(self) -> None:
        app = MagicMock()
        app["db_cfg"] = MagicMock()
        app["_bot_id"] = "father1"

        sm = MagicMock()
        mock_session = AsyncMock()
        cm = AsyncMock()
        cm.__aenter__.return_value = mock_session
        sm.return_value = cm

        empty_result = MagicMock()
        empty_result.scalars.return_value.all.return_value = []

        mock_session.execute = AsyncMock(return_value=empty_result)

        with (
            patch(
                "src.services.godfather_forwarder.get_sessionmaker",
                return_value=sm,
            ),
            patch(
                "src.services.godfather_forwarder._load_config",
            ),
        ):
            results = await forward_pending_feature_requests(app)

        assert len(results) == 0


class TestLoadConfig:
    @pytest.mark.unit
    def test_load_config_reads_godfather_settings(self):
        import src.services.godfather_forwarder as fwd

        app = MagicMock()
        app.get.return_value = "config"
        fake_cfg = MagicMock()
        fake_cfg.godfather.api_url = "http://10.0.0.5:8002"
        fake_cfg.godfather.api_key = "abc123"

        with patch("src.config.load_config", return_value=fake_cfg):
            fwd._load_config(app)

        assert fwd._godfather_api_url == "http://10.0.0.5:8002"
        assert fwd._godfather_api_key == "abc123"

        fwd._godfather_api_url = "http://127.0.0.1:8002"
        fwd._godfather_api_key = ""
