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
        key = tmp_db_path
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
    provider: str = "openrouter",
    provider_model_id: str | None = None,
):
    from src.models.father import ModelRegistryRow
    from sqlalchemy import insert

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
    pid = await _seed_route(sm, route_key="r1", state="active")
    svc = ModelCatalogService(db_cfg, sm)
    await svc.reconcile()
    from src.models.father import ModelCatalogRow
    from sqlalchemy import select

    async with sm() as session:
        cat = (await session.execute(
            select(ModelCatalogRow).where(ModelCatalogRow.route_key == "r1")
        )).scalar_one_or_none()
        assert cat is not None
        assert cat.route_key == "r1"


async def test_reconcile_updates_existing(sm, db_cfg):
    """Existing catalog entry gets updated."""
    from src.models.father import ModelCatalogRow
    from sqlalchemy import insert

    async with sm() as session:
        session.add(ModelCatalogRow(route_key="r1", name="Old", is_eligible=True))
        await session.commit()
    pid = await _seed_route(sm, route_key="r1", state="active")
    svc = ModelCatalogService(db_cfg, sm)
    await svc.reconcile()

    from src.models.father import ModelCatalogRow
    from sqlalchemy import select

    async with sm() as session:
        cat = (await session.execute(
            select(ModelCatalogRow).where(ModelCatalogRow.route_key == "r1")
        )).scalar_one()
        assert cat.name != "Old"  # should be updated from model_name


async def test_reconcile_preserves_manual_override(sm, db_cfg):
    """manual_override=True prevents reconcile from reverting changes."""
    from src.models.father import ModelCatalogRow
    from sqlalchemy import insert

    async with sm() as session:
        session.add(ModelCatalogRow(
            route_key="r1", name="Manual", is_eligible=False, manual_override=True
        ))
        await session.commit()
    pid = await _seed_route(sm, route_key="r1", state="active")
    svc = ModelCatalogService(db_cfg, sm)
    await svc.reconcile()

    from src.models.father import ModelCatalogRow
    from sqlalchemy import select

    async with sm() as session:
        cat = (await session.execute(
            select(ModelCatalogRow).where(ModelCatalogRow.route_key == "r1")
        )).scalar_one()
        assert cat.manual_override is True
        assert cat.is_eligible is False


async def test_reconcile_skips_ineligible(sm, db_cfg):
    """inactive/failure routes don't get catalog entries."""
    pid = await _seed_route(sm, route_key="r1", state="failed")
    svc = ModelCatalogService(db_cfg, sm)
    await svc.reconcile()

    from src.models.father import ModelCatalogRow
    from sqlalchemy import select

    async with sm() as session:
        cat = (await session.execute(
            select(ModelCatalogRow).where(ModelCatalogRow.route_key == "r1")
        )).scalar_one_or_none()
        assert cat is None