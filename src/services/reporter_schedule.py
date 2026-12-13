"""RPT-5: Peak hours / day-of-week schedule report generator."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

from src.config import DatabaseConfig

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import async_sessionmaker as AsyncSessionMakerType
    from sqlalchemy.ext.asyncio import AsyncSession as AsyncSessionType


@dataclass
class ScheduleHourStat:
    """Statistika po satu."""
    hour: int
    count: int
    percentage: float


@dataclass
class ScheduleDayStat:
    """Statistika po danu nedelje."""
    day_name: str
    day_index: int
    count: int
    percentage: float


@dataclass
class ScheduleReportData:
    """Rezultat schedule reporta."""
    period_days: int
    hourly_stats: list[ScheduleHourStat]
    daily_stats: list[ScheduleDayStat]
    peak_hour: str | None
    peak_day: str | None
    recommendation: str


async def generate_schedule_report(
    sm: "async_sessionmaker[AsyncSession] | DatabaseConfig",
    owner_id: int,
    days: int = 30,
) -> ScheduleReportData:
    """Generiše peak hours / day-of-week analitiku."""
    if days > 365:
        days = 365

    from src.models.child import Appointment
    from sqlalchemy.ext.asyncio import async_sessionmaker, AsyncSession

    if isinstance(sm, DatabaseConfig):
        from src.database import get_sessionmaker
        sm = get_sessionmaker(sm)
    # else: assume it's already an async_sessionmaker

    end_date = date.today()
    start_date = end_date - timedelta(days=days)

    async with sm() as session:
        # Termini po satima
        hourly_query = select(
            func.extract('hour', Appointment.start_time).label('hour'),
            func.count(Appointment.id).label('count')
        ).where(
            Appointment.owner_id == owner_id,
            Appointment.appointment_date >= start_date,
            Appointment.appointment_date <= date.today(),
            Appointment.status.in_(["confirmed", "completed", "no_show"]),
        ).group_by(func.extract('hour', Appointment.start_time))

        hourly_result = await session.execute(hourly_query)
        hourly_data = hourly_result.all()

        # Termini po danima nedelje
        daily_query = select(
            func.extract('dow', Appointment.appointment_date).label('dow'),
            func.count(Appointment.id).label('count')
        ).where(
            Appointment.owner_id == owner_id,
            Appointment.appointment_date >= start_date,
            Appointment.appointment_date <= date.today(),
            Appointment.status.in_(["confirmed", "completed", "no_show"]),
        ).group_by(func.extract('dow', Appointment.appointment_date))

        daily_result = await session.execute(daily_query)
        daily_data = daily_result.all()

        # Formiraj statistike
        total_appointments = sum(int(row.count) for row in hourly_data)  # type: ignore[call-overload]

        day_names = ["Pon", "Uto", "Sre", "Čet", "Pet", "Sub", "Ned"]

        hourly_stats = []
        for row in hourly_data:
            hour = int(row.hour)
            count = int(row.count)  # type: ignore[call-overload]
            percentage = (count / total_appointments * 100) if total_appointments > 0 else 0
            hourly_stats.append(ScheduleHourStat(
                hour=hour,
                count=count,
                percentage=round(percentage, 1),
            ))

        daily_stats = []
        for row in daily_data:
            dow = int(row.dow)
            # SQLAlchemy: nedelja=0, ponedeljak=1, ... subota=6
            # Python: nedelja=6, ponedeljak=0...subota=5
            day_index = (dow + 6) % 7  # Konvertuj u 0=Pon, 6=Ned
            day_name = day_names[day_index]
            count = int(row.count)  # type: ignore[call-overload]
            percentage = (count / total_appointments * 100) if total_appointments > 0 else 0
            daily_stats.append(ScheduleDayStat(
                day_name=day_name,
                day_index=day_index,
                count=count,
                percentage=round(percentage, 1),
            ))

        # Peak hour
        peak_hour = max(hourly_stats, key=lambda x: x.count) if hourly_stats else None
        peak_day = max(daily_stats, key=lambda x: x.count) if daily_stats else None

        peak_hour_str = f"{peak_hour.hour:02d}:00-{peak_hour.hour+1:02d}:00" if peak_hour else None
        peak_day_str = peak_day.day_name if peak_day else None

        # Preporuka
        recommendation = ""
        if peak_hour and peak_day:
            recommendation = f"Najzauzetiji period {peak_hour_str} u {peak_day_str}"
        elif peak_hour:
            recommendation = f"Najzauzetiji sat: {peak_hour_str}"
        elif peak_day:
            recommendation = f"Najzauzetiji dan: {peak_day_str}"

        return ScheduleReportData(
            period_days=days,
            hourly_stats=hourly_stats,
            daily_stats=daily_stats,
            peak_hour=peak_hour_str,
            peak_day=peak_day_str,
            recommendation=recommendation,
        )
