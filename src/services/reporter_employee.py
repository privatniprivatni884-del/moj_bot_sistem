"""RPT-6: Employee performance report generator."""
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
class EmployeeReportItem:
    """Jedna stavka u employee reportu."""
    employee_id: int
    name: str
    appointments_count: int
    revenue: float
    no_show_rate: float
    cancellation_rate: float
    # avg_rating: float | None = None  # TODO/FUTURE: kada bude feedback sistem


@dataclass
class EmployeeReportData:
    """Rezultat employee reporta."""
    period_days: int
    items: list[EmployeeReportItem]
    total_appointments: int
    total_revenue: float
    currency: str


async def generate_employee_report(
    sm: "async_sessionmaker[AsyncSession] | DatabaseConfig",
    owner_id: int,
    days: int = 30,
) -> EmployeeReportData:
    """Generiše employee performance report."""
    if days > 365:
        days = 365

    from src.models.child import Appointment, Employee
    from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

    if isinstance(sm, DatabaseConfig):
        from src.database import get_sessionmaker
        sm = get_sessionmaker(sm)
    # else: assume it's already an async_sessionmaker

    end_date = date.today()
    start_date = end_date - timedelta(days=days)

    async with sm() as session:
        # Dohvati sve zaposlene vlasnika
        emps_query = select(Employee).where(
            Employee.owner_id == owner_id,
            Employee.is_active,
        )
        emps_result = await session.execute(emps_query)
        employees = emps_result.scalars().all()

        if not employees:
            return EmployeeReportData(
                period_days=days,
                items=[],
                total_appointments=0,
                total_revenue=0.0,
                currency="RSD",
            )

        emp_ids = [e.id for e in employees]
        emp_map = {e.id: e for e in employees}

        # Dohvati sve termine za ove zaposlene u periodu
        appts_query = select(Appointment).where(
            Appointment.owner_id == owner_id,
            Appointment.employee_id.in_(emp_ids),
            Appointment.appointment_date >= start_date,
            Appointment.appointment_date <= date.today(),
        )
        appts_result = await session.execute(appts_query)
        appointments = appts_result.scalars().all()

        # Grupiraj po zaposlenom
        emp_stats = {}
        for appt in appointments:
            eid = appt.employee_id
            if eid is None:
                continue
            if eid not in emp_stats:
                emp_stats[eid] = {"count": 0, "revenue": 0.0, "cancelled": 0, "no_show": 0, "completed": 0}
            stats = emp_stats[eid]
            stats["count"] += 1
            if appt.status == "completed":
                stats["revenue"] += appt.service.price if appt.service else 0
                stats["completed"] = stats.get("completed", 0) + 1
            elif appt.status == "cancelled":
                stats["cancelled"] += 1
            elif appt.status == "no_show":
                stats["no_show"] += 1

        # Formiraj rezultate
        items = []
        total_appointments = 0
        total_revenue = 0.0

        for eid, stats in emp_stats.items():
            emp = emp_map[eid]
            total = int(stats["count"])
            revenue = float(stats.get("revenue", 0.0))

            cancellation_rate = (int(stats.get("cancelled", 0)) / total * 100) if total > 0 else 0.0
            attended = int(stats.get("completed", 0)) + int(stats.get("no_show", 0))
            no_show_rate = (int(stats.get("no_show", 0)) / attended * 100) if attended > 0 else 0.0

            items.append(EmployeeReportItem(
                employee_id=eid,
                name=emp.name,
                appointments_count=total,
                revenue=round(revenue, 2),
                no_show_rate=round(no_show_rate, 1),
                cancellation_rate=round(cancellation_rate, 1),
            ))
            total_appointments += total
            total_revenue += revenue

        # Sort by appointments count descending
        items.sort(key=lambda x: x.appointments_count, reverse=True)

        return EmployeeReportData(
            period_days=days,
            items=items,
            total_appointments=total_appointments,
            total_revenue=round(total_revenue, 2),
            currency="RSD",
        )
