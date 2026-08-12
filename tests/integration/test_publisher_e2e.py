from __future__ import annotations

from unittest.mock import patch

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.config import DatabaseConfig
from src.database import child_session, get_sessionmaker
from src.models.base import Base
from src.models.child import Employee, Owner, Service
from src.services.bot_publisher import publish_profile


class SqliteDbCfg(DatabaseConfig):
    url_override: str = "sqlite+aiosqlite:///:memory:"

    @property
    def url(self) -> str:
        return self.url_override


def _child_tables():
    names = {
        "owners",
        "services",
        "schedules",
        "locations",
        "employees",
        "employee_schedules",
    }
    return [t for n, t in Base.metadata.tables.items() if n in names]


@pytest_asyncio.fixture
async def engine():
    from src.database import get_engine

    cfg = SqliteDbCfg(db_schema="father", url_override="sqlite+aiosqlite://")
    eng = get_engine(cfg)
    async with eng.begin() as conn:
        for table in _child_tables():
            await conn.run_sync(table.create)
    yield eng
    await eng.dispose()
    from src.database import _engines, _sessionmakers

    _engines.clear()
    _sessionmakers.clear()


async def _count(session: AsyncSession, model) -> int:
    result = await session.execute(select(model))
    return len(result.scalars().all())


class TestPublishProfileE2E:
    async def test_propagates_profile_to_child_schema(self, engine):
        db_cfg = SqliteDbCfg(db_schema="father", url_override="sqlite+aiosqlite://")
        await publish_profile(
            bot_id="e2e-bot",
            owner_telegram_id=5001,
            template="frizer",
            employees=[{"name": "Marko", "telegram_id": 1001}],
            db_cfg=db_cfg,
        )

        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            owner = (
                await session.execute(select(Owner).where(Owner.telegram_id == 5001))
            ).scalar_one()
            services = (
                await session.execute(select(Service).where(Service.owner_id == owner.id))
            ).scalars().all()
            employee = (
                await session.execute(
                    select(Employee).where(Employee.owner_id == owner.id)
                )
            ).scalar_one()

            assert owner.telegram_id == 5001
            assert {s.name for s in services} == {"Šišanje", "Brada", "Šišanje + Brada"}
            assert employee.name == "Marko"
            assert employee.telegram_id == 1001

    async def test_rolls_back_on_failure(self, engine):
        db_cfg = SqliteDbCfg(db_schema="father", url_override="sqlite+aiosqlite://")

        async def _boom(session, owner_id, emp):
            raise RuntimeError("employee upsert failed")

        with patch("src.services.bot_publisher._upsert_employee", new=_boom):
            with pytest.raises(RuntimeError):
                await publish_profile(
                    bot_id="e2e-fail",
                    owner_telegram_id=5002,
                    template="frizer",
                    employees=[{"name": "Marko"}],
                    db_cfg=db_cfg,
                )

        sm = get_sessionmaker(db_cfg)
        async with sm() as session:
            owners = (
                await session.execute(select(Owner).where(Owner.telegram_id == 5002))
            ).scalars().all()
            services = (await session.execute(select(Service))).scalars().all()
            assert owners == []
            assert services == []

    async def test_child_session_sqlite_yields_usable_session(self, engine):
        db_cfg = SqliteDbCfg(db_schema="father", url_override="sqlite+aiosqlite://")
        async with child_session(db_cfg, "e2e-bot") as session:
            owner = (
                await session.execute(select(Owner).where(Owner.telegram_id == 5001))
            ).scalar_one_or_none()
            assert owner is None
