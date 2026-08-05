from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest

from src.services.godfather_client import post_feature_request, post_system_report


class TestGodfatherClient:
    GODFATHER_URL = "http://127.0.0.1:8002"
    API_KEY = "test-key"

    @pytest.mark.unit
    async def test_post_system_report_success(self) -> None:
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 200
            mock_post.return_value.__aenter__.return_value = mock_response

            result = await post_system_report(
                self.GODFATHER_URL,
                self.API_KEY,
                {"father_id": "f1", "total_bots": 5},
            )

        assert result is True
        mock_post.assert_called_once()
        call_kwargs = mock_post.call_args[1]
        assert call_kwargs["headers"]["X-API-Key"] == self.API_KEY
        assert call_kwargs["json"]["father_id"] == "f1"

    @pytest.mark.unit
    async def test_post_system_report_failure_returns_false(self) -> None:
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 500
            mock_post.return_value.__aenter__.return_value = mock_response

            result = await post_system_report(self.GODFATHER_URL, self.API_KEY, {"father_id": "f1"})

        assert result is False

    @pytest.mark.unit
    async def test_post_system_report_timeout_returns_false(self) -> None:
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_post.side_effect = TimeoutError()

            result = await post_system_report(self.GODFATHER_URL, self.API_KEY, {"father_id": "f1"})

        assert result is False

    @pytest.mark.unit
    async def test_post_feature_request_success(self) -> None:
        with patch("aiohttp.ClientSession.post") as mock_post:
            mock_response = AsyncMock()
            mock_response.status = 200
            mock_post.return_value.__aenter__.return_value = mock_response

            result = await post_feature_request(
                self.GODFATHER_URL,
                self.API_KEY,
                {"father_id": "f1", "request_type": "online_payment"},
            )

        assert result is True
