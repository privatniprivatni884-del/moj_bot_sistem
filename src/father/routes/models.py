"""Model catalog API routes (SI-6/7-v1-4 §8.2)."""
from __future__ import annotations

from decimal import Decimal

from aiohttp import web

from src.father.selfimprove.model_catalog_service import sync_catalog
from src.father.selfimprove.model_eligibility import DEFAULT_PRICE_LIMIT

__all__ = [
    "optimizer_models_list_handler", "optimizer_models_sync_handler",
]


def _cfg(request):
    return request.app.get("db_cfg")


async def optimizer_models_list_handler(request: web.Request) -> web.Response:
    """List models from catalog (read-only).

    Query params:
    - eligible_only: bool (default true) — filter to eligible models only
    - provider: str (optional) — filter by provider
    - limit: int (default 100, max 1000) — max results
    """
    try:
        from src.father.selfimprove.model_catalog_service import ModelCatalogService

        db_cfg = request.app.get("db_cfg")
        if not db_cfg:
            return web.json_response({"status": "error", "error": "db_cfg not available"}, status=500)

        catalog_service = ModelCatalogService(db_cfg)

        eligible_only = request.query.get("eligible_only", "true").lower() == "true"
        provider_filter = request.query.get("provider")
        limit = min(int(request.query.get("limit", "100")), 1000)

        async with catalog_service.sm() as session:
            from sqlalchemy import and_, select

            from src.models.father.model_discovery_models import ModelCatalogRow

            stmt = select(ModelCatalogRow)
            if eligible_only:
                stmt = stmt.where(and_(
                    ModelCatalogRow.is_eligible.is_(True),
                    ModelCatalogRow.lifecycle_state.in_(["active", "canary"])
                ))
            if provider_filter:
                stmt = stmt.where(ModelCatalogRow.provider == provider_filter)
            stmt = stmt.limit(limit)

            rows = (await session.execute(stmt)).scalars().all()

        models = []
        for row in rows:
            models.append({
                "id": row.id,
                "provider": row.provider,
                "provider_model_id": row.provider_model_id,
                "route_key": row.route_key,
                "name": row.name,
                "description": row.description,
                "capabilities": row.capabilities,
                "modalities": row.modalities,
                "supported_parameters": row.supported_parameters,
                "pricing_prompt": str(row.pricing_prompt) if row.pricing_prompt else None,
                "pricing_completion": str(row.pricing_completion) if row.pricing_completion else None,
                "api_expiration_at": row.api_expiration_at.isoformat() if row.api_expiration_at else None,
                "first_seen_at": row.first_seen_at.isoformat() if row.first_seen_at else None,
                "last_seen_at": row.last_seen_at.isoformat() if row.last_seen_at else None,
                "is_eligible": row.is_eligible,
                "eligibility_reason": row.eligibility_reason,
                "lifecycle_state": row.lifecycle_state,
            })

        return web.json_response({
            "status": "ok",
            "models": models,
            "count": len(models),
        })

    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)


async def optimizer_models_sync_handler(request: web.Request) -> web.Response:
    """Trigger manual catalog sync from OpenRouter.

    Request body (JSON):
    - dry_run: bool (default true) — if true, only simulate sync
    - force: bool (default false) — force sync even if recently run
    - price_limit: string (optional) — override default price limit per 1K tokens
    """
    try:
        data = await request.json() if request.can_read_body else {}
    except Exception:
        data = {}

    dry_run = data.get("dry_run", True)
    force = data.get("force", False)
    price_limit_str = data.get("price_limit")

    price_limit = DEFAULT_PRICE_LIMIT
    if price_limit_str:
        try:
            price_limit = Decimal(str(price_limit_str))
        except Exception:
            return web.json_response({"status": "error", "error": "invalid price_limit"}, status=400)

    try:
        result = await sync_catalog(
            db_cfg=request.app.get("db_cfg"),
            price_limit=price_limit,
            dry_run=dry_run,
            force=force,
        )
        return web.json_response({"status": "ok", "result": result})
    except Exception as e:
        return web.json_response({"status": "error", "error": str(e)}, status=500)
