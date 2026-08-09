from __future__ import annotations

from sqlalchemy import select


async def _owner_appointments_text(sm, owner_id, cfg) -> str | None:
    from datetime import date

    from src.models.child import Appointment

    async with sm() as session:
        result = await session.execute(
            select(Appointment)
            .where(Appointment.owner_id == owner_id)
            .where(Appointment.appointment_date >= date.today())
            .where(Appointment.status == "confirmed")
            .order_by(Appointment.appointment_date, Appointment.start_time)
        )
        apts = result.scalars().all()
    if not apts:
        return None
    lines = ["📋 Predstojeći termini:", ""]
    for a in apts:
        d = a.appointment_date.strftime("%d.%m.%Y")
        t = a.start_time.strftime("%H:%M")
        lines.append(f"• {d} {t} — {a.client_name}")
    return "\n".join(lines)
