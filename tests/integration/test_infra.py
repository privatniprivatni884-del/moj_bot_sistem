from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select, text

from src.models.child import Appointment
from src.models.father import BotRegistry
from src.models.godfather import SystemReport


async def test_all_schemas_created_on_shared_sqlite(app_db):
    async with app_db.engine.connect() as conn:
        child = await conn.execute(
            text("SELECT name FROM sqlite_master WHERE type='table' AND name='appointments'")
        )
        father = await conn.execute(
            text("SELECT name FROM father.sqlite_master WHERE type='table' AND name='bot_registry'")
        )
        gf = await conn.execute(
            text(
                "SELECT name FROM godfather.sqlite_master "
                "WHERE type='table' AND name='system_reports'"
            )
        )
    assert child.scalar() == "appointments"
    assert father.scalar() == "bot_registry"
    assert gf.scalar() == "system_reports"


async def test_models_query_through_attached_schemas(app_db):
    async with app_db.sm() as session:
        session.add(SystemReport(father_id="f1", report_date=datetime.now(timezone.utc)))
        await session.commit()
        reports = (await session.execute(select(SystemReport))).scalars().all()
        bots = (await session.execute(select(BotRegistry))).scalars().all()
        appts = (await session.execute(select(Appointment))).scalars().all()
    assert len(reports) == 1
    assert bots == []
    assert appts == []
