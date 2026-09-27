"""Tests for model catalog sync service (T9 - SY1)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.selfimprove.model_catalog_service import ModelCatalogService
from src.father.selfimprove.openrouter_catalog import (
    SyncResult,
)


class TestModelCatalogService:
    """Test ModelCatalogService methods."""

    def test_init(self):
        """Test initialization without triggering database connection."""
        from unittest.mock import patch
        mock_db_cfg = MagicMock()
        mock_db_cfg.url = "sqlite:///:memory:"
        with patch("src.database.get_sessionmaker"):
            service = ModelCatalogService(mock_db_cfg)
            assert service.db_cfg == mock_db_cfg


class TestSyncCatalogFunction:
    """Test sync_catalog entry point."""

    @pytest.mark.asyncio
    async def test_sync_catalog_calls_client(self):
        """sync_catalog creates client and calls sync."""
        with patch("src.father.selfimprove.openrouter_catalog.OpenRouterCatalogClient") as mock_client_class:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.sync = AsyncMock(return_value=SyncResult())
            mock_client_class.return_value = mock_client

            from src.father.selfimprove.model_catalog_service import sync_catalog

            mock_result = SyncResult()
            mock_client.sync = AsyncMock(return_value=mock_result)

            _ = await sync_catalog(db_cfg=None, price_limit=Decimal("0.50"), dry_run=True)

            assert mock_client_class.called
            mock_client.sync.assert_called_once()
            args, kwargs = mock_client.sync.call_args
            # The function is called with: sync(db_cfg, price_limit, dry_run=dry_run, force=force)
            assert args[0] is None  # db_cfg (positional)
            assert args[1] == Decimal("0.50")  # price_limit (positional)
            assert kwargs.get("dry_run") is True  # dry_run (keyword)
            assert kwargs.get("force") is False  # force (keyword)
