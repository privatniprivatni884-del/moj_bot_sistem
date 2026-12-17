"""Tests for ModelCatalogService.reconcile() against a real session (T13 regression).

These tests use a real SQLite session rather than mocks so that references to
non-existent columns or non-existent methods surface as runtime errors.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import _engines, _sessionmakers
from src.father.selfimprove.model_catalog_service import ModelCatalogService
from src.models.father import ModelLifecycleEventRow, ModelRegistryRow


@pytest.fixture
async def sm(tmp_db_path):
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from src.models.base import Base

    engine = create_async_engine(tmp_db_path, echo=False)
    original_schemas = {}
    for t in Base.metadata.tables.values():
        if t.schema:
            original_schemas[t.name] = t.schema
            t.schema = None
    try:
        async with engine.begin() as conn:
            # Only the tables this module needs: a shared in-memory SQLite can
            # already hold unrelated tables from earlier tests in the session.
            wanted = {
                "f_model_registry",
                "f_model_catalog",
                "f_model_lifecycle_event",
            }
            await conn.run_sync(
                lambda sync_conn: Base.metadata.create_all(
                    sync_conn,
                    tables=[t for t in Base.metadata.sorted_tables if t.name in wanted],
                )
            )
        _sm = async_sessionmaker(engine, expire_on_commit=False)
        key = "sqlite+aiosqlite://|"
        _engines[key] = engine
        _sessionmakers[key] = _sm
        yield _sm
    finally:
        await engine.dispose()
        _engines.pop(key, None)
        _sessionmakers.pop(key, None)
        for t in Base.metadata.tables.values():
            if t.name in original_schemas:
                t.schema = original_schemas[t.name]


@pytest.fixture
def db_cfg():
    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return "sqlite+aiosqlite://"

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


def _stale(days: int) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days)


async def _seed_route(
    sm,
    *,
    route_key: str,
    state: str = "active",
    is_active: bool = True,
    modalities: list[str] | None = None,
    last_seen_days: int | None = 1,
    manual_override: bool = False,
) -> ModelRegistryRow:
    row = ModelRegistryRow(
        model_name=route_key,
        provider="openrouter",
        provider_model_id=f"openrouter/{route_key}",
        route_key=route_key,
        lifecycle_state=state,
        is_active=is_active,
        manual_override=manual_override,
        capabilities={"modalities": modalities or ["text"]},
        last_seen_at=None if last_seen_days is None else _stale(last_seen_days),
    )
    async with sm() as session:
        session.add(row)
        await session.commit()
        await session.refresh(row)
    return row


class TestReconcileDoesNotCrash:
    """reconcile() must execute against the real schema."""

    async def test_reconcile_runs_against_real_schema(self, sm, db_cfg):
        """Regression: reconcile() referenced ModelCatalogRow.lifecycle_state,
        a column that does not exist, and AlertNotifier.fire, a method that
        does not exist. Both raise at runtime."""
        await _seed_route(sm, route_key="stale-a", state="active", last_seen_days=5)

        service = ModelCatalogService(db_cfg)
        result = await service.reconcile()

        assert result["status"] == "completed"

    async def test_alert_notifier_api_exists(self):
        """Regression: reconcile() called AlertNotifier.fire(...) but the class
        only exposes an async send(Alert)."""
        from src.father.observability.alerts import AlertNotifier

        assert hasattr(AlertNotifier, "send")
        assert not hasattr(AlertNotifier, "fire")


class TestReconcileDeprecation:
    """§7.5: a route missing from consecutive syncs is marked deprecated."""

    async def test_stale_active_route_is_deprecated(self, sm, db_cfg):
        route = await _seed_route(sm, route_key="stale-active", state="active", last_seen_days=5)

        result = await ModelCatalogService(db_cfg).reconcile()

        assert result["deprecated_count"] == 1
        async with sm() as session:
            refreshed = await session.get(ModelRegistryRow, route.id)
            assert refreshed.lifecycle_state == "deprecated"
            assert refreshed.is_active is False

    async def test_stale_canary_route_is_deprecated(self, sm, db_cfg):
        route = await _seed_route(sm, route_key="stale-canary", state="canary", last_seen_days=5)

        result = await ModelCatalogService(db_cfg).reconcile()

        assert result["deprecated_count"] == 1
        async with sm() as session:
            refreshed = await session.get(ModelRegistryRow, route.id)
            assert refreshed.lifecycle_state == "deprecated"

    async def test_recently_seen_route_is_untouched(self, sm, db_cfg):
        route = await _seed_route(sm, route_key="fresh", state="active", last_seen_days=0)

        result = await ModelCatalogService(db_cfg).reconcile()

        assert result["deprecated_count"] == 0
        async with sm() as session:
            refreshed = await session.get(ModelRegistryRow, route.id)
            assert refreshed.lifecycle_state == "active"

    async def test_manual_override_is_never_deprecated(self, sm, db_cfg):
        """§7.5: 'Manual overrides are never overwritten.'"""
        route = await _seed_route(
            sm, route_key="manual-pinned", state="active", last_seen_days=9,
            manual_override=True,
        )

        result = await ModelCatalogService(db_cfg).reconcile()

        assert result["deprecated_count"] == 0
        async with sm() as session:
            refreshed = await session.get(ModelRegistryRow, route.id)
            assert refreshed.lifecycle_state == "active"
            assert refreshed.is_active is True

    async def test_deprecation_writes_lifecycle_event(self, sm, db_cfg):
        """§3.4: append an event for every state transition."""
        route = await _seed_route(sm, route_key="audited", state="active", last_seen_days=5)

        await ModelCatalogService(db_cfg).reconcile()

        async with sm() as session:
            events = (
                await session.execute(
                    select(ModelLifecycleEventRow).where(
                        ModelLifecycleEventRow.registry_id == route.id
                    )
                )
            ).scalars().all()

        assert len(events) == 1
        assert events[0].from_state == "active"
        assert events[0].to_state == "deprecated"
        assert events[0].actor == "system_reconcile"


class TestReconcileFallbackAlert:
    """§7.5: an active route with no valid fallback emits a critical alert."""

    async def test_alert_when_no_fallback_exists(self, sm, db_cfg):
        await _seed_route(
            sm, route_key="lonely", state="active", modalities=["text"], last_seen_days=0
        )

        with patch(
            "src.father.selfimprove.model_catalog_service.AlertNotifier.send",
            new=AsyncMock(),
        ) as mock_send:
            result = await ModelCatalogService(db_cfg).reconcile()

        assert result["alert_count"] == 1
        mock_send.assert_awaited_once()
        alert = mock_send.await_args.args[0]
        assert alert.severity == "critical"

    async def test_no_alert_when_fallback_exists(self, sm, db_cfg):
        """A second active route with overlapping modalities is a valid fallback."""
        await _seed_route(
            sm, route_key="primary", state="active", modalities=["text"], last_seen_days=0
        )
        await _seed_route(
            sm, route_key="backup", state="canary", modalities=["text", "image"],
            last_seen_days=0,
        )

        with patch(
            "src.father.selfimprove.model_catalog_service.AlertNotifier.send",
            new=AsyncMock(),
        ) as mock_send:
            result = await ModelCatalogService(db_cfg).reconcile()

        assert result["alert_count"] == 0
        mock_send.assert_not_awaited()

    async def test_no_alert_for_disjoint_capabilities(self, sm, db_cfg):
        """No capability overlap means no valid fallback, so both alert."""
        await _seed_route(
            sm, route_key="text-only", state="active", modalities=["text"], last_seen_days=0
        )
        await _seed_route(
            sm, route_key="image-only", state="active", modalities=["image"], last_seen_days=0
        )

        with patch(
            "src.father.selfimprove.model_catalog_service.AlertNotifier.send",
            new=AsyncMock(),
        ):
            result = await ModelCatalogService(db_cfg).reconcile()

        assert result["alert_count"] == 2
