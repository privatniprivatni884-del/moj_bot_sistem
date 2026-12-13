"""RPT-4: Service-level analytics report generator."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from src.config import DatabaseConfig

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import async_sessionmaker as AsyncSessionMakerType
    from sqlalchemy.ext.asyncio import AsyncSession as AsyncSessionType


@dataclass
class ServiceReportItem:
    """Jedna stavka u service reportu."""
    service_id: int
    name: str
    price: float
    currency: str
    appointments_count: int
    revenue: float
    cancelled_count: int
    no_show_count: int
    cancellation_rate: float
    no_show_rate: float


@dataclass
class ServiceReportData:
    """Rezultat service reporta."""
    period_days: int
    items: list[ServiceReportItem]
    total_appointments: int
    total_revenue: float
    currency: str


async def generate_service_report(
    sm: "async_sessionmaker[AsyncSession] | DatabaseConfig",
    owner_id: int,
    days: int = 30,
) -> ServiceReportData:
    """Generiše service-level analitiku za zadati period."""
    if days > 365:
        days = 365

    from src.models.child import Appointment, Service
    from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

    if isinstance(sm, DatabaseConfig):
        from src.database import get_sessionmaker
        sm = get_sessionmaker(sm)
    # else: assume it's already an async_sessionmaker

    end_date = date.today()
    start_date = end_date - timedelta(days=days)

    async with sm() as session:
        # Dohvati sve usluge vlasnika
        services_query = select(Service).where(
            Service.owner_id == owner_id,
            Service.is_active,
        )
        services_result = await session.execute(services_query)
        services = services_result.scalars().all()

        if not services:
            return ServiceReportData(
                period_days=days,
                items=[],
                total_appointments=0,
                total_revenue=0.0,
                currency="RSD",
            )

        service_ids = [s.id for s in services]
        service_map = {s.id: s for s in services}

        # Dohvati sve termine za ove usluge u periodu
        appts_query = select(Appointment).where(
            Appointment.owner_id == owner_id,
            Appointment.service_id.in_(service_ids),
            Appointment.appointment_date >= start_date,
            Appointment.appointment_date <= date.today(),
        )
        appts_result = await session.execute(appts_query)
        appointments = appts_result.scalars().all()

        # Grupiraj po usluzi
        service_stats = {}
        for appt in appointments:
            sid = appt.service_id
            if sid not in service_stats:
                service_stats[sid] = {
                    "count": 0,
                    "revenue": 0.0,
                    "cancelled": 0,
                    "no_show": 0,
                }
            stats = service_stats[sid]
            stats["count"] += 1
            if appt.status == "completed":
                stats["revenue"] += service_map[appt.service_id].price if appt.service_id in service_map else 0
                stats["completed"] = stats.get("completed", 0) + 1
            elif appt.status == "cancelled":
                stats["cancelled"] += 1
            elif appt.status == "no_show":
                stats["no_show"] += 1

        # Formiraj rezultate
        items = []
        total_appointments = 0
        total_revenue = 0.0
        currency = "RSD"

        for sid, stats in service_stats.items():
            service = service_map[sid]
            total = int(stats["count"])
            cancelled = int(stats.get("cancelled", 0))
            no_show = int(stats.get("no_show", 0))

            cancellation_rate = (cancelled / total * 100) if total > 0 else 0.0
            attended = int(stats.get("completed", 0)) + int(stats.get("no_show", 0))
            no_show_rate = (stats.get("no_show", 0) / attended * 100) if attended > 0 else 0.0

            items.append(ServiceReportItem(
                service_id=sid,
                name=service.name,
                price=service.price,
                currency=service.currency,
                appointments_count=total,
                revenue=stats["revenue"],
                cancelled_count=cancelled,
                no_show_count=no_show,
                cancellation_rate=round(cancellation_rate, 1),
                no_show_rate=round(no_show_rate, 1),
            ))
            total_appointments += total
            total_revenue += stats["revenue"]
            currency = service.currency

        # Sort by appointment count descending
        items.sort(key=lambda x: x.appointments_count, reverse=True)

        return ServiceReportData(
            period_days=days,
            items=items,
            total_appointments=total_appointments,
            total_revenue=round(total_revenue, 2),
            currency=currency,
        )
