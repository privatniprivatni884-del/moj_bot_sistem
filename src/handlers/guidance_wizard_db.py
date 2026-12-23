"""DB helperi za owner guidance wizard — inkrementalni commit (B1/B2, fix 23.12).

Kućno pravilo: wizard upisuje svaku uslugu/satnik u DB ODMAHA (ne batch do
"gotovo") — in-memory sesije se gube na restartu bota ili network grešci.
Inkident 23.12: usluge staged-ovane uz "Dodato:" potvrdu nestale su bez traga
jer je "gotovo" korak nikad nije committ-ovan (ConnectError u 11:03).
"""
from __future__ import annotations

import logging
from datetime import time as dtime

from sqlalchemy import select

from src.models.child import Owner, Schedule, Service

logger = logging.getLogger(__name__)

STATUS_OK = "ok"
STATUS_DUPLICATE = "duplicate"
STATUS_ERROR = "error"

_DAY_NAMES = {0: "pon", 1: "uto", 2: "sre", 3: "čet", 4: "pet", 5: "sub", 6: "ned"}


async def _owner_db_id(sm, owner_telegram_id: int) -> int | None:
    async with sm() as session:
        row = await session.execute(
            select(Owner.id).where(Owner.telegram_id == owner_telegram_id)
        )
        return row.scalar_one_or_none()


async def insert_service(
    sm, owner_telegram_id: int, name: str, duration_min: int, price: float
) -> tuple[str, str]:
    """Upisuje uslugu za owner-a → (status, message).

    status: ok | duplicate | error (owner nije nađen / DB greška).
    Duplikat = isto ime kod istog owner-a (bilo kog is_active).
    """
    try:
        oid = await _owner_db_id(sm, owner_telegram_id)
        if oid is None:
            return (
                STATUS_ERROR,
                f"Vlasnik nije pronađen (telegram_id={owner_telegram_id}) — "
                "usluga NIJE dodata.",
            )
        async with sm() as session:
            dup_id = (
                await session.execute(
                    select(Service.id).where(
                        Service.owner_id == oid, Service.name == name
                    )
                )
            ).scalar_one_or_none()
            if dup_id is not None:
                return (
                    STATUS_DUPLICATE,
                    f"Usluga '{name}' već postoji (ID: {dup_id}) — preskočeno.",
                )
            svc = Service(
                owner_id=oid,
                name=name,
                duration_minutes=duration_min,
                price=price,
                is_active=True,
            )
            session.add(svc)
            await session.commit()
            return STATUS_OK, f"Dodato: {name} ({duration_min} min, ID: {svc.id})"
    except Exception as exc:
        logger.exception("insert_service failed")
        return STATUS_ERROR, f"Greška pri upisu usluge ({type(exc).__name__})."


async def insert_schedule(
    sm, owner_telegram_id: int, day_of_week: int, start: dtime, end: dtime
) -> tuple[str, str]:
    """Upisuje radno vreme → (status, message).

    Duplikat = isti dan+start+end kod istog owner-a.
    """
    try:
        oid = await _owner_db_id(sm, owner_telegram_id)
        if oid is None:
            return (
                STATUS_ERROR,
                f"Vlasnik nije pronađen (telegram_id={owner_telegram_id}) — "
                "radno vreme NIJE dodato.",
            )
        async with sm() as session:
            dup_id = (
                await session.execute(
                    select(Schedule.id).where(
                        Schedule.owner_id == oid,
                        Schedule.day_of_week == day_of_week,
                        Schedule.start_time == start,
                        Schedule.end_time == end,
                    )
                )
            ).scalar_one_or_none()
            if dup_id is not None:
                return (
                    STATUS_DUPLICATE,
                    f"Termin '{_DAY_NAMES.get(day_of_week, day_of_week)} "
                    f"{start}-{end}' već postoji — preskočeno.",
                )
            sched = Schedule(
                owner_id=oid, day_of_week=day_of_week, start_time=start, end_time=end
            )
            session.add(sched)
            await session.commit()
            return (
                STATUS_OK,
                f"Dodato: {_DAY_NAMES.get(day_of_week, day_of_week)} {start}-{end} "
                f"(ID: {sched.id})",
            )
    except Exception as exc:
        logger.exception("insert_schedule failed")
        return STATUS_ERROR, f"Greška pri upisu radnog vremena ({type(exc).__name__})."
