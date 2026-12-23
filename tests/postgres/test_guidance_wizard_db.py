"""guidance_wizard_db — inkrementalni DB commit u owner wizardu (B1/B2).

Root cause incidenta 23.12: wizard je staged-ovao usluge SAMO u memoriji
(context.user_data["guidance"]) i pisao u DB tek na "gotovo" — network greška
je razorila sesiju i usluga je nestala bez traga ("Dodato:" poruka je bila
potvrda staginga, ne upisa). Fiks: svaka usluga/satnik ide u DB ODMAHA, sa
duplikat-proverom i glasan greškom ako owner nije nađen (B2).

Napomena: tests/unit/conftest.py `sm` fixture je pokvaren na sqlite (JSONB
rendering + "father" schema — poznati dug), pa testovi žive u tests/postgres.
"""

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.models.base import Base
from src.models.child import Owner, Schedule, Service

pytestmark = pytest.mark.postgres

CHILD_TABLES = [Owner.__table__, Service.__table__, Schedule.__table__]


@pytest_asyncio.fixture
async def wiz_sm(pg_url):
    """Svež child-set (owners/services/schedules) u test bazi, po testu čist."""
    engine = create_async_engine(pg_url)
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all, tables=CHILD_TABLES, checkfirst=True
        )
        for tbl in reversed(CHILD_TABLES):
            await conn.execute(tbl.delete())
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _seed_owner(sm, tg_id: int) -> int:
    async with sm() as session:
        owner = Owner(telegram_id=tg_id, name=f"Owner {tg_id}")
        session.add(owner)
        await session.commit()
        await session.refresh(owner)
        return owner.id


async def test_insert_service_ok(wiz_sm):
    from src.handlers.guidance_wizard_db import insert_service

    await _seed_owner(wiz_sm, 111_001)
    status, msg = await insert_service(wiz_sm, 111_001, "Wizard Usluga", 30, 100.0)

    assert status == "ok"
    assert "Wizard Usluga" in msg
    async with wiz_sm() as session:
        row = (
            await session.execute(
                select(Service).where(Service.name == "Wizard Usluga")
            )
        ).scalar_one()
        assert row.is_active is True
        assert row.duration_minutes == 30
        assert row.price == 100.0


async def test_insert_service_duplicate(wiz_sm):
    from src.handlers.guidance_wizard_db import insert_service

    await _seed_owner(wiz_sm, 111_002)
    await insert_service(wiz_sm, 111_002, "Dup Usluga", 15, 50.0)
    status, msg = await insert_service(wiz_sm, 111_002, "Dup Usluga", 15, 50.0)

    assert status == "duplicate"
    assert "već postoji" in msg


async def test_insert_service_no_owner_loud_error(wiz_sm):
    """B2: owner nije nađen → glasan error (NE tiho gubitak podataka)."""
    from src.handlers.guidance_wizard_db import insert_service

    status, msg = await insert_service(wiz_sm, 999_999, "Usirotli", 10, 5.0)

    assert status == "error"
    assert "Vlasnik nije pronađen" in msg


async def test_insert_schedule_ok_and_duplicate(wiz_sm):
    from datetime import time as dtime

    from src.handlers.guidance_wizard_db import insert_schedule

    await _seed_owner(wiz_sm, 111_003)
    status, msg = await insert_schedule(wiz_sm, 111_003, 0, dtime(9, 0), dtime(17, 0))
    assert status == "ok", msg

    status2, msg2 = await insert_schedule(wiz_sm, 111_003, 0, dtime(9, 0), dtime(17, 0))
    assert status2 == "duplicate", msg2

    async with wiz_sm() as session:
        oid = (
            await session.execute(
                select(Owner.id).where(Owner.telegram_id == 111_003)
            )
        ).scalar_one()
        rows = (
            await session.execute(select(Schedule).where(Schedule.owner_id == oid))
        ).scalars().all()
        assert len(rows) == 1


async def test_insert_schedule_no_owner_loud_error(wiz_sm):
    from datetime import time as dtime

    from src.handlers.guidance_wizard_db import insert_schedule

    status, msg = await insert_schedule(wiz_sm, 888_888, 0, dtime(9, 0), dtime(17, 0))
    assert status == "error"
    assert "Vlasnik nije pronađen" in msg
