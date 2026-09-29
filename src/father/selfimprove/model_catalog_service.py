"""Model Catalog Service for SI-6/7-v1-4 Phase 2.

Handles catalog storage, sync reconciliation, and eligibility filtering.
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

import src.database as database
from src.father.observability.alerts import Alert, AlertNotifier
from src.father.selfimprove.openrouter_catalog import OpenRouterModel
from src.models.father import (
    ModelCatalogRow,
    ModelDiscoveryRunRow,
    ModelLifecycleEventRow,
    ModelRegistryRow,
)

__all__ = ["ModelCatalogService", "sync_catalog"]


class ModelCatalogService:
    """Service for managing model catalog operations."""

    def __init__(self, db_cfg) -> None:
        self.db_cfg = db_cfg
        self.sm = database.get_sessionmaker(db_cfg)

    async def upsert_model(self, model: "OpenRouterModel") -> tuple[bool, bool]:
        """Upsert a model into f_model_catalog.

        Returns:
            (added, updated) - whether it was a new insert or an update
        """
        _route_key = model.id  # Use provider_model_id as route_key

        stmt = pg_insert(ModelCatalogRow).values(
            provider="openrouter",
            provider_model_id=model.id,
            route_key=model.id,
            name=model.name,
            description=model.description,
            capabilities={"modalities": model.modalities},
            modalities=model.modalities,
            supported_parameters=model.supported_parameters,
            pricing_prompt=model.pricing_prompt,
            pricing_completion=model.pricing_completion,
            api_expiration_at=None,
            first_seen_at=None,  # Will use server_default
            last_seen_at=None,
            is_eligible=False,  # Will be set by eligibility check
            eligibility_reason=None,
        ).on_conflict_do_update(
            index_elements=["provider", "provider_model_id"],
            set_={
                "name": model.name,
                "description": model.description,
                "capabilities": {"modalities": model.modalities},
                "modalities": model.modalities,
                "supported_parameters": model.supported_parameters,
                "pricing_prompt": model.pricing_prompt,
                "pricing_completion": model.pricing_completion,
                "last_seen_at": None,  # server_default
                "is_eligible": False,  # Will be set by eligibility check
                "eligibility_reason": None,
                "updated_at": None,  # server_default onupdate
            },
        ).returning(ModelCatalogRow.id)

        async with self.sm() as _session:
            _result = await _session.execute(stmt)
            await _session.commit()
            _row = _result.scalar_one()
            # In PostgreSQL, returning on conflict does update returns the row
            # We need to check if it was insert or update
            return True, False  # Simplified - would need more logic

    async def get_model_by_route_key(self, route_key: str):
        """Get catalog model by route_key."""
        _row = await self.sm().get(ModelCatalogRow, route_key)
        return _row

    async def list_eligible_models(self):
        """Get all eligible models from catalog."""
        async with self.sm() as session:
            rows = await session.execute(
                select(ModelCatalogRow).where(ModelCatalogRow.is_eligible.is_(True))
            )
            return rows.scalars().all()

    async def create_discovery_run(
        self,
        trigger_type: str = "scheduled",
        status: str = "running",
        fetched: int = 0,
        parsed: int = 0,
        rejected: int = 0,
        added: int = 0,
        updated: int = 0,
        unchanged: int = 0,
        missing: int = 0,
        error_message: str | None = None,
    ) -> int:
        """Create a discovery run record."""
        run = ModelDiscoveryRunRow(
            trigger_type=trigger_type,
            status=status,
            fetched=fetched,
            parsed=parsed,
            rejected=rejected,
            added=added,
            updated=updated,
            unchanged=unchanged,
            missing=missing,
            error_message=error_message,
        )
        async with self.sm() as session:
            session.add(run)
            await session.commit()
            await session.refresh(run)
            return run.id

    async def update_discovery_run(
        self,
        run_id: int,
        status: str,
        fetched: int = 0,
        parsed: int = 0,
        rejected: int = 0,
        added: int = 0,
        updated: int = 0,
        unchanged: int = 0,
        missing: int = 0,
        error_message: str | None = None,
    ) -> None:
        """Update a discovery run record."""
        async with self.sm() as session:
            await session.execute(
                update(ModelDiscoveryRunRow)
                .where(ModelDiscoveryRunRow.id == run_id)
                .values(
                    status=status,
                    fetched=fetched,
                    parsed=parsed,
                    rejected=rejected,
                    added=added,
                    updated=updated,
                    unchanged=unchanged,
                    missing=missing,
                    error_message=error_message,
                )
            )
            await session.commit()

    async def create_lifecycle_event(
        self,
        catalog_id: int | None,
        registry_id: int | None,
        from_state: str | None,
        to_state: str,
        actor: str | None = None,
        reason: str | None = None,
    ) -> None:
        """Record a lifecycle state transition."""
        event = ModelLifecycleEventRow(
            catalog_id=catalog_id,
            registry_id=registry_id,
            from_state=from_state,
            to_state=to_state,
            actor=actor,
            reason=reason,
        )
        async with self.sm() as session:
            session.add(event)
            await session.commit()

    @staticmethod
    def _add_lifecycle_event(
        session,
        *,
        catalog_id: int | None,
        registry_id: int | None,
        from_state: str | None,
        to_state: str,
        actor: str | None = None,
        reason: str | None = None,
    ) -> None:
        """Stage a lifecycle event on an existing session so the state change
        and its audit record commit atomically (A15, §3.4)."""
        session.add(
            ModelLifecycleEventRow(
                catalog_id=catalog_id,
                registry_id=registry_id,
                from_state=from_state,
                to_state=to_state,
                actor=actor,
                reason=reason,
            )
        )

    async def reconcile(self) -> dict[str, Any]:
        """Reconcile registry routes against catalog freshness.

        Rules (§7.5):
        - a route unseen for longer than the missing window is deprecated
        - a manually overridden route is never overwritten
        - an active route with no valid fallback emits a critical alert

        `lifecycle_state` is a registry column (§3.2); the catalog table stores
        discovery metadata only (§3.1).
        """

        missing_cutoff = datetime.now(timezone.utc) - timedelta(days=2)
        deprecated_count = 0
        alert_count = 0
        alerts: list[Alert] = []

        async with self.sm() as session:
            # 1. Routes not seen by a recent sync, excluding manual overrides
            stmt = select(ModelRegistryRow).where(
                ModelRegistryRow.last_seen_at.is_not(None),
                ModelRegistryRow.last_seen_at < missing_cutoff,
                ModelRegistryRow.lifecycle_state.in_(["active", "canary"]),
                ModelRegistryRow.manual_override.is_(False),
            )
            result = await session.execute(stmt)
            stale_routes = result.scalars().all()

            for route in stale_routes:
                prior_state = route.lifecycle_state
                route.lifecycle_state = "deprecated"
                route.is_active = False
                self._add_lifecycle_event(
                    session,
                    catalog_id=route.catalog_id,
                    registry_id=route.id,
                    from_state=prior_state,
                    to_state="deprecated",
                    actor="system_reconcile",
                    reason="missing_in_2_consecutive_syncs",
                )
                deprecated_count += 1

            # 2. Active routes without a valid permitted fallback
            stmt = select(ModelRegistryRow).where(
                ModelRegistryRow.is_active.is_(True),
                ModelRegistryRow.lifecycle_state.in_(["active", "canary"]),
            )
            result = await session.execute(stmt)
            active_routes = result.scalars().all()

            for route in active_routes:
                if await self._has_fallback_model(route, active_routes):
                    continue
                alerts.append(
                    Alert(
                        name="ActiveRouteWithoutFallback",
                        severity="critical",
                        summary=(
                            f"active route {route.route_key} has no valid permitted fallback"
                        ),
                        labels={
                            "route_key": route.route_key or "",
                            "provider": route.provider or "",
                            "provider_model_id": route.provider_model_id or "",
                        },
                    )
                )
                alert_count += 1

            await session.commit()

        for alert in alerts:
            await AlertNotifier().send(alert)

        return {
            "deprecated_count": deprecated_count,
            "alert_count": alert_count,
            "status": "completed",
        }

    async def _has_fallback_model(
        self, model, candidates: list | None = None
    ) -> bool:
        """Check whether another active/canary route offers overlapping capabilities."""
        if candidates is None:
            async with self.sm() as session:
                stmt = select(ModelRegistryRow).where(
                    ModelRegistryRow.id != model.id,
                    ModelRegistryRow.is_active.is_(True),
                    ModelRegistryRow.lifecycle_state.in_(["active", "canary"]),
                )
                result = await session.execute(stmt)
                others = result.scalars().all()
        else:
            others = [r for r in candidates if r.id != model.id]

        return any(self._capabilities_overlap(model, other) for other in others)

    def _capabilities_overlap(self, model1, model2) -> bool:
        """Check if two models have overlapping capabilities for fallback."""
        caps1 = set(model1.capabilities.get("modalities", [])) if model1.capabilities else set()
        caps2 = set(model2.capabilities.get("modalities", [])) if model2.capabilities else set()
        return bool(caps1 & caps2)


async def sync_catalog(
    db_cfg,
    price_limit: Decimal = Decimal("0.50"),
    dry_run: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """Sync catalog from OpenRouter - main entry point for scheduler."""
    from src.father.selfimprove.openrouter_catalog import OpenRouterCatalogClient

    api_key = os.environ.get("OPENROUTER_API_KEY")
    async with OpenRouterCatalogClient(api_key=api_key) as client:
        result = await client.sync(db_cfg, price_limit, dry_run=dry_run, force=force)
        return result.to_dict()
