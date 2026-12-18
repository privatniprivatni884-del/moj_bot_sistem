"""Tests for ModelCatalogService.reconcile() against a real session (T13 regression).

These tests use a real SQLite session rather than mocks so that references to
non-existent columns or non-existent methods surface as runtime errors.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from src.config import DatabaseConfig
from src.father.selfimprove.model_catalog_service import ModelCatalogService
from src.models.father import ModelRegistryRow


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
    provider: str = "openrouter",
    provider_model_id: str | None = None,
):

    async with sm() as session:
        row = ModelRegistryRow(
            model_name=route_key,
            route_key=route_key,
            provider=provider,
            provider_model_id=provider_model_id or f"openrouter/{route_key}",
            lifecycle_state=state,
            is_active=True,
        )
        session.add(row)
        await session.commit()
        await session.refresh(row)
        return row.id

async def test_reconcile_creates_catalog_entry(sm, db_cfg):
    """New route_key gets a catalog entry."""
    await _seed_route(sm, route_key="r1", state="active")
    svc = ModelCatalogService(db_cfg, sm)
    await svc.reconcile()
    from sqlalchemy import select

    from src.models.father import ModelCatalogRow

    async with sm() as session:
        cat = (await session.execute(
            select(ModelCatalogRow).where(ModelCatalogRow.route_key == "r1")
        )).scalar_one_or_none()
        assert cat is not None
        assert cat.route_key == "r1"

async def test_reconcile_updates_existing(sm, db_cfg):
    """Existing catalog entry gets updated."""
    from src.models.father import ModelCatalogRow

    async with sm() as session:
        session.add(ModelCatalogRow(route_key="r1", name="Old", is_eligible=True))
        await session.commit()
    await _seed_route(sm, route_key="r1", state="active")
    svc = ModelCatalogService(db_cfg, sm)
    await svc.reconcile()

    from sqlalchemy import select

    from src.models.father import ModelCatalogRow

    async with sm() as session:
        cat = (await session.execute(
            select(ModelCatalogRow).where(ModelCatalogRow.route_key == "r1")
        )).scalar_one()
        assert cat.name != "Old"  # should be updated from model_name

async def test_reconcile_preserves_manual_override(sm, db_cfg):
    """manual_override=True prevents reconcile from reverting changes."""
    from src.models.father import ModelCatalogRow

    async with sm() as session:
        session.add(ModelCatalogRow(
            route_key="r1", name="Manual", is_eligible=False, manual_override=True
        ))
        await session.commit()
    await _seed_route(sm, route_key="r1", state="active")
    svc = ModelCatalogService(db_cfg, sm)
    await svc.reconcile()

    from sqlalchemy import select

    from src.models.father import ModelCatalogRow

    async with sm() as session:
        cat = (await session.execute(
            select(ModelCatalogRow).where(ModelCatalogRow.route_key == "r1")
        )).scalar_one()
        assert cat.manual_override is True
        assert cat.is_eligible is False

async def test_reconcile_skips_ineligible(sm, db_cfg):
    """inactive/failure routes don't get catalog entries."""
    await _seed_route(sm, route_key="r1", state="failed")
    svc = ModelCatalogService(db_cfg, sm)
    await svc.reconcile()

    from sqlalchemy import select

    from src.models.father import ModelCatalogRow

    async with sm() as session:
        cat = (await session.execute(
            select(ModelCatalogRow).where(ModelCatalogRow.route_key == "r1")
        )).scalar_one_or_none()
        assert cat is None
