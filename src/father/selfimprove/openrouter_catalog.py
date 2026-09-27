"""OpenRouter catalog client for model discovery (SI-6/7-v1-4 Phase 2).

Fetches and parses model catalog from OpenRouter API with pagination support.
"""
from __future__ import annotations

import os
from decimal import Decimal
from typing import Any, Optional

import aiohttp

from src.father.observability.circuit_breaker import get_circuit

__all__ = ["OpenRouterCatalogClient", "OpenRouterModel", "SyncResult"]

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_PAGE_LIMIT = 100


class OpenRouterModel:
    """Parsed OpenRouter model from catalog response."""

    __slots__ = (
        "id", "name", "description", "provider", "provider_model_id",
        "modalities", "supported_parameters", "pricing_prompt",
        "pricing_completion", "context_length", "architecture",
        "is_free", "top_provider",
    )

    def __init__(self, data: dict[str, Any]) -> None:
        self.id = data.get("id", "")
        self.name = data.get("name", "")
        self.description = data.get("description", "")
        self.provider = data.get("provider", {}).get("name", "") if isinstance(data.get("provider"), dict) else ""
        self.provider_model_id = data.get("id", "")

        # Architecture & capabilities
        arch = data.get("architecture", {})
        self.modalities = arch.get("modality", [])
        self.supported_parameters = arch.get("supported_parameters", [])
        self.context_length = arch.get("context_length", 0)

        # Pricing - parse as Decimal from string
        pricing = data.get("pricing", {})
        self.pricing_prompt = Decimal(str(pricing.get("prompt", "0")))
        self.pricing_completion = Decimal(str(pricing.get("completion", "0")))

        # Top provider info
        self.top_provider = data.get("top_provider", {})
        self.is_free = self.pricing_prompt == 0 and self.pricing_completion == 0


class SyncResult:
    """Result of a catalog sync operation."""

    __slots__ = (
        "status", "fetched", "parsed", "rejected", "added", "updated",
        "unchanged", "missing", "error_message", "eligible", "rejected_models",
    )

    def __init__(self) -> None:
        self.status = "running"
        self.fetched = 0
        self.parsed = 0
        self.rejected = 0
        self.added = 0
        self.updated = 0
        self.unchanged = 0
        self.missing = 0
        self.error_message: Optional[str] = None
        self.eligible = 0
        self.rejected_models: list[dict] = []

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "fetched": self.fetched,
            "parsed": self.parsed,
            "rejected": self.rejected,
            "added": self.added,
            "updated": self.updated,
            "unchanged": self.unchanged,
            "missing": self.missing,
            "error_message": self.error_message,
            "eligible": self.eligible,
            "rejected_models": self.rejected_models,
        }


class OpenRouterCatalogClient:
    """Client for fetching and parsing OpenRouter model catalog."""

    def __init__(
        self,
        api_key: Optional[str] = None,
        base_url: str = OPENROUTER_BASE_URL,
        page_limit: int = DEFAULT_PAGE_LIMIT,
    ) -> None:
        self.api_key = api_key or os.environ.get("OPENROUTER_API_KEY")
        self.base_url = base_url
        self.page_limit = page_limit
        self._session: Optional[aiohttp.ClientSession] = None

    async def __aenter__(self) -> "OpenRouterCatalogClient":
        self._session = aiohttp.ClientSession()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        if self._session:
            await self._session.close()
            self._session = None

    async def _fetch_page(self, url: str) -> dict[str, Any]:
        """Fetch a single page from OpenRouter API."""
        if not self._session:
            raise RuntimeError("Client not initialized. Use async context manager.")

        headers = {
            "Authorization": f"Bearer {self.api_key}" if self.api_key else "",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://moj-bot-sistem.local",
            "X-Title": "Moj Bot Sistem",
        }

        async with self._session.get(url, headers=headers) as resp:
            if resp.status == 401 or resp.status == 403:
                return {"error": "auth_unavailable", "status": resp.status}
            if resp.status == 429:
                raise RuntimeError("OpenRouter rate limited")
            if resp.status >= 500:
                raise RuntimeError(f"OpenRouter server error: {resp.status}")

            return await resp.json()

    def _parse_model(self, data: dict[str, Any]) -> Optional[OpenRouterModel]:
        """Parse a single model from API response."""
        try:
            return OpenRouterModel(data)
        except Exception:
            # Log and skip malformed entries
            return None

    def _is_eligible(self, model: OpenRouterModel, price_limit: Decimal) -> tuple[bool, Optional[str]]:
        """Check if model passes eligibility filters."""
        # Price filter: worst case (prompt + completion) per 1K
        if model.pricing_prompt + model.pricing_completion > price_limit:
            return False, f"price_exceeds_limit: {model.pricing_prompt + model.pricing_completion} > {price_limit}"

        # Capability filter: text-only by default (tools/vision opt-in)
        modalities = set(model.modalities)
        if "image" in modalities or "video" in modalities:
            return False, "multimodal_not_opted_in"

        # Must have text input/output
        if "text" not in modalities:
            return False, "no_text_modality"

        return True, None

    async def sync(
        self,
        db_cfg,
        price_limit: Decimal,
        dry_run: bool = True,
        force: bool = False,
    ) -> "SyncResult":
        """Sync catalog from OpenRouter with pagination, filtering, and optional DB writes."""
        from src.father.selfimprove.model_catalog_service import ModelCatalogService

        result = SyncResult()
        cb = get_circuit("openrouter")

        # Check circuit breaker
        try:
            cb.allow()
        except Exception as e:
            result.status = "auth_unavailable"
            result.error_message = f"circuit_breaker_open: {e}"
            return result

        url = f"{self.base_url}/models?limit={self.page_limit}"
        page = 0

        # Create catalog service for DB operations
        catalog_service = ModelCatalogService(db_cfg)

        while url and page < 100:  # Safety limit
            page += 1
            try:
                cb.allow()
                data = await self._fetch_page(url)
            except Exception as e:
                result.status = "failed"
                result.error_message = f"fetch_error_page_{page}: {e}"
                break

            if isinstance(data, dict) and data.get("error") == "auth_unavailable":
                result.status = "auth_unavailable"
                result.error_message = "OpenRouter authentication unavailable (401/403)"
                break

            if "data" not in data or not isinstance(data.get("data"), list):
                result.status = "partial"
                result.error_message = f"invalid_response_format_page_{page}"
                break

            models_data = data["data"]
            result.fetched += len(models_data)

            for model_data in models_data:
                result.parsed += 1
                model = self._parse_model(model_data)
                if not model:
                    result.rejected += 1
                    result.rejected_models.append({"id": model_data.get("id", "unknown"), "reason": "parse_failed"})
                    continue

                # Check eligibility
                eligible, reason = self._is_eligible(model, result.price_limit if hasattr(result, 'price_limit') else 0.5)
                if not eligible:
                    result.rejected += 1
                    result.rejected_models.append({"id": model.id, "reason": reason})
                    continue

                result.eligible += 1

                if not dry_run:
                    # Upsert to catalog
                    try:
                        await self._upsert_model(catalog_service, model)
                        result.added += 1  # Simplified - would check if new/updated
                    except Exception as e:
                        result.rejected += 1
                        result.rejected_models.append({"id": model.id, "reason": f"db_error: {e}"})

            # Pagination
            links = data.get("links", {})
            url = links.get("next") if isinstance(links, dict) else None
            if url and not url.startswith("http"):
                # Relative URL - resolve against base
                from urllib.parse import urljoin
                url = urljoin(self.base_url, url)

        # If dry run, don't persist anything, but preserve error status
        if dry_run and result.status not in ("auth_unavailable", "partial", "failed"):
            result.status = "dry_run"
        elif result.status not in ("auth_unavailable", "partial", "failed"):
            result.status = "success"

        return result


# Backward compatibility - the sync function used by scheduler
async def sync_catalog(
    db_cfg,
    price_limit: Decimal = Decimal("0.50"),
    dry_run: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """Sync catalog from OpenRouter - main entry point for scheduler."""
    api_key = os.environ.get("OPENROUTER_API_KEY")
    async with OpenRouterCatalogClient(api_key=api_key) as client:
        result = await client.sync(db_cfg, price_limit, dry_run=dry_run, force=force)
        return result.to_dict()
