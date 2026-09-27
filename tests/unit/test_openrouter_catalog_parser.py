"""Tests for OpenRouter catalog client (T9 - SY1)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.father.selfimprove.openrouter_catalog import (
    OpenRouterCatalogClient,
    OpenRouterModel,
    SyncResult,
)


class TestOpenRouterModel:
    """Test OpenRouterModel parsing."""

    def test_parse_basic_model(self):
        """Parse a basic model with all fields."""
        data = {
            "id": "openai/gpt-4o-mini",
            "name": "GPT-4o mini",
            "description": "Cost-efficient small model",
            "provider": {"name": "OpenAI"},
            "architecture": {
                "modality": ["text", "image"],
                "supported_parameters": ["temperature", "max_tokens"],
                "context_length": 128000,
            },
            "pricing": {
                "prompt": "0.00015",
                "completion": "0.0006",
            },
            "top_provider": {"context_length": 128000, "max_completion_tokens": 16384},
        }
        model = OpenRouterModel(data)
        assert model.id == "openai/gpt-4o-mini"
        assert model.name == "GPT-4o mini"
        assert model.provider == "OpenAI"
        assert model.modalities == ["text", "image"]
        assert model.supported_parameters == ["temperature", "max_tokens"]
        assert model.context_length == 128000
        assert model.pricing_prompt == Decimal("0.00015")
        assert model.pricing_completion == Decimal("0.0006")
        assert model.modalities == ["text", "image"]

    def test_parse_free_model(self):
        """Parse a free model with zero pricing."""
        data = {
            "id": "meta-llama/llama-3.1-8b-instruct:free",
            "name": "Llama 3.1 8B Instruct (free)",
            "provider": {"name": "Meta"},
            "architecture": {
                "modality": ["text"],
                "supported_parameters": ["temperature", "top_p"],
                "context_length": 131072,
            },
            "pricing": {
                "prompt": "0",
                "completion": "0",
            },
            "top_provider": {"context_length": 131072, "max_completion_tokens": 8192},
        }
        model = OpenRouterModel(data)
        assert model.pricing_prompt == 0
        assert model.pricing_completion == 0
        assert model.is_free is True

    def test_multimodal_model(self):
        """Multimodal model has image/video modality."""
        data = {
            "id": "google/gemini-pro-1.5",
            "name": "Gemini 1.5 Pro",
            "provider": {"name": "Google"},
            "architecture": {
                "modality": ["text", "image", "video", "audio"],
                "supported_parameters": [],
                "context_length": 1000000,
            },
            "pricing": {"prompt": "0.0035", "completion": "0.0105"},
        }
        model = OpenRouterModel(data)
        assert "image" in model.modalities
        assert "video" in model.modalities
        assert "audio" in model.modalities


class TestSyncResult:
    """Test SyncResult data structure."""

    def test_default_values(self):
        """SyncResult initializes with correct defaults."""
        result = SyncResult()
        assert result.status == "running"
        assert result.fetched == 0
        assert result.parsed == 0
        assert result.rejected == 0
        assert result.added == 0
        assert result.updated == 0
        assert result.unchanged == 0
        assert result.missing == 0
        assert result.error_message is None
        assert result.eligible == 0
        assert result.rejected_models == []

    def test_to_dict(self):
        """to_dict returns all fields."""
        result = SyncResult()
        result.status = "success"
        result.fetched = 10
        result.parsed = 8
        d = result.to_dict()
        assert d["status"] == "success"
        assert d["fetched"] == 10
        assert d["parsed"] == 8


class TestOpenRouterCatalogClient:
    """Test OpenRouterCatalogClient behavior."""

    @pytest.fixture
    def client(self):
        """Create a client with mocked session."""
        client = OpenRouterCatalogClient(api_key="test-key")
        return client

    @pytest.mark.asyncio
    async def test_parse_model(self, client):
        """Test _parse_model method."""
        data = {
            "id": "openai/gpt-4o-mini",
            "name": "GPT-4o mini",
            "provider": {"name": "OpenAI"},
            "architecture": {
                "modality": ["text"],
                "supported_parameters": ["temperature"],
                "context_length": 128000,
            },
            "pricing": {"prompt": "0.00015", "completion": "0.0006"},
        }
        model = client._parse_model(data)
        assert model is not None
        assert model.id == "openai/gpt-4o-mini"
        assert model.provider == "OpenAI"

    @pytest.mark.asyncio
    async def test_is_eligible_price_pass(self, client):
        """Model under price limit passes."""
        model = OpenRouterModel({
            "id": "test/model",
            "name": "Test",
            "provider": {"name": "Test"},
            "architecture": {"modality": ["text"], "supported_parameters": [], "context_length": 4096},
            "pricing": {"prompt": "0.0001", "completion": "0.0001"},
        })
        eligible, reason = client._is_eligible(model, Decimal("0.50"))
        assert eligible is True
        assert reason is None

    @pytest.mark.asyncio
    async def test_is_eligible_price_fail(self, client):
        """Model over price limit is rejected."""
        model = OpenRouterModel({
            "id": "test/model",
            "name": "Test",
            "provider": {"name": "Test"},
            "architecture": {"modality": ["text"], "supported_parameters": [], "context_length": 4096},
            "pricing": {"prompt": "1.0", "completion": "1.0"},
        })
        eligible, reason = client._is_eligible(model, Decimal("0.50"))
        assert eligible is False
        assert "price_exceeds_limit" in reason

    @pytest.mark.asyncio
    async def test_is_eligible_multimodal_reject(self, client):
        """Multimodal model is rejected (not opted in)."""
        model = OpenRouterModel({
            "id": "test/model",
            "name": "Test",
            "provider": {"name": "Test"},
            "architecture": {"modality": ["text", "image"], "supported_parameters": [], "context_length": 4096},
            "pricing": {"prompt": "0.01", "completion": "0.01"},
        })
        eligible, reason = client._is_eligible(model, Decimal("0.50"))
        assert eligible is False
        assert reason == "multimodal_not_opted_in"

    @pytest.mark.asyncio
    async def test_is_eligible_no_text_modality(self, client):
        """Model without text modality is rejected."""
        model = OpenRouterModel({
            "id": "test/model",
            "name": "Test",
            "provider": {"name": "Test"},
            "architecture": {"modality": ["image"], "supported_parameters": [], "context_length": 4096},
            "pricing": {"prompt": "0.01", "completion": "0.01"},
        })
        eligible, reason = client._is_eligible(model, Decimal("0.50"))
        assert eligible is False
        # Image modality triggers multimodal check first
        assert reason == "multimodal_not_opted_in"


class TestOpenRouterCatalogClientSync:
    """Integration-style tests for sync method (mocked HTTP)."""

    @pytest.fixture
    def mock_db_cfg(self):
        from unittest.mock import MagicMock
        cfg = MagicMock()
        cfg.url = "sqlite+aiosqlite:///:memory:"
        cfg.db_schema = "father"
        return cfg

    @pytest.fixture
    def mock_client(self):
        client = OpenRouterCatalogClient(api_key="test-key")
        client._session = AsyncMock()
        return client

    @pytest.mark.asyncio
    async def test_sync_success_single_page(self, mock_client, mock_db_cfg):
        """Sync single page returns correct counts."""
        mock_response = {
            "data": [
                {
                    "id": "test/model1",
                    "name": "Model 1",
                    "provider": {"name": "Test"},
                    "architecture": {"modality": ["text"], "supported_parameters": [], "context_length": 4096},
                    "pricing": {"prompt": "0.01", "completion": "0.01"},
                },
                {
                    "id": "test/model2",
                    "name": "Model 2",
                    "provider": {"name": "Test"},
                    "architecture": {"modality": ["text"], "supported_parameters": [], "context_length": 4096},
                    "pricing": {"prompt": "0.01", "completion": "0.01"},
                },
            ],
            "links": {"next": None},
        }
        mock_client._fetch_page = AsyncMock(return_value=mock_response)

        with patch("src.father.selfimprove.model_catalog_service.ModelCatalogService", create=True) as mock_catalog_class:
            mock_catalog = MagicMock()
            mock_catalog_class.return_value = MagicMock()
            mock_catalog.upsert_model = AsyncMock(return_value=(True, False))

            result = await mock_client.sync(db_cfg=mock_db_cfg, price_limit=Decimal("0.50"), dry_run=True)

        assert result.status == "dry_run"
        assert mock_client._fetch_page.called
        assert result.fetched == 2
        assert result.parsed == 2
        assert result.eligible == 2

    @pytest.mark.asyncio
    async def test_sync_multipage(self, mock_client, mock_db_cfg):
        """Multi-page sync follows pagination."""
        page1 = {
            "data": [{"id": "m1", "name": "M1", "provider": {"name": "P"}, "architecture": {"modality": ["text"], "supported_parameters": [], "context_length": 4096}, "pricing": {"prompt": "0.01", "completion": "0.01"}}],
            "links": {"next": "/api/v1/models?cursor=abc"},
        }
        page2 = {
            "data": [{"id": "m2", "name": "M2", "provider": {"name": "P"}, "architecture": {"modality": ["text"], "supported_parameters": [], "context_length": 4096}, "pricing": {"prompt": "0.01", "completion": "0.01"}}],
            "links": {"next": None},
        }
        mock_client._fetch_page = AsyncMock(side_effect=[page1, page2])

        with patch("src.father.selfimprove.model_catalog_service.ModelCatalogService", create=True) as mock_catalog_class:
            mock_catalog_class.return_value = MagicMock()

            result = await mock_client.sync(db_cfg=mock_db_cfg, price_limit=Decimal("0.50"), dry_run=True)

        assert mock_client._fetch_page.call_count == 2
        assert result.fetched == 2
        assert result.eligible == 2

    @pytest.mark.asyncio
    async def test_sync_auth_unavailable(self, mock_client, mock_db_cfg):
        """401/403 results in auth_unavailable status."""
        mock_client._fetch_page = AsyncMock(return_value={"error": "auth_unavailable", "status": 401})

        with patch("src.database.get_sessionmaker", create=True) as mock_get_sessionmaker:
            mock_session = AsyncMock()
            mock_get_sessionmaker.return_value = lambda: mock_session
            mock_session.__aenter__ = AsyncMock(return_value=mock_session)
            mock_session.__aexit__ = AsyncMock(return_value=None)
            mock_session.execute = AsyncMock()
            mock_session.commit = AsyncMock()
            mock_session.scalar_one = AsyncMock()
            mock_session.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
            result = await mock_client.sync(db_cfg=mock_db_cfg, price_limit=Decimal("0.50"), dry_run=True)

        assert result.status == "auth_unavailable"
        assert result.error_message == "OpenRouter authentication unavailable (401/403)"

    @pytest.mark.asyncio
    async def test_sync_invalid_response(self, mock_client, mock_db_cfg):
        """Invalid response format gives partial status."""
        mock_client._fetch_page = AsyncMock(return_value={"invalid": "format"})

        with patch("src.database.get_sessionmaker", create=True) as mock_get_sessionmaker:
            mock_session = AsyncMock()
            mock_get_sessionmaker.return_value = lambda: mock_session
            mock_session.__aenter__ = AsyncMock(return_value=mock_session)
            mock_session.__aexit__ = AsyncMock(return_value=None)
            mock_session.execute = AsyncMock()
            mock_session.commit = AsyncMock()
            mock_session.scalar_one = AsyncMock()
            mock_session.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
            result = await mock_client.sync(db_cfg=mock_db_cfg, price_limit=Decimal("0.50"), dry_run=True)

        assert result.status == "partial"
        assert "invalid_response_format" in result.error_message

    @pytest.mark.asyncio
    async def test_sync_rejects_multimodal(self, mock_client, mock_db_cfg):
        """Multimodal models are rejected."""
        mock_response = {
            "data": [
                {
                    "id": "test/multimodal",
                    "name": "Multimodal",
                    "provider": {"name": "Test"},
                    "architecture": {"modality": ["text", "image"], "supported_parameters": [], "context_length": 4096},
                    "pricing": {"prompt": "0.01", "completion": "0.01"},
                },
            ],
            "links": {"next": None},
        }
        mock_client._fetch_page = AsyncMock(return_value=mock_response)

        with patch("src.database.get_sessionmaker", create=True) as mock_get_sessionmaker:
            mock_session = AsyncMock()
            mock_get_sessionmaker.return_value = lambda: mock_session
            mock_session.__aenter__ = AsyncMock(return_value=mock_session)
            mock_session.__aexit__ = AsyncMock(return_value=None)
            mock_session.execute = AsyncMock()
            mock_session.commit = AsyncMock()
            mock_session.scalar_one = AsyncMock()
            mock_session.scalars = MagicMock(return_value=MagicMock(all=MagicMock(return_value=[])))
            result = await mock_client.sync(db_cfg=mock_db_cfg, price_limit=Decimal("0.50"), dry_run=True)

        assert result.fetched == 1
        assert result.parsed == 1
        assert result.eligible == 0
        assert result.rejected == 1
        assert result.rejected_models[0]["reason"] == "multimodal_not_opted_in"
