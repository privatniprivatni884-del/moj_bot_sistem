from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import case, func, select

from src.config import DatabaseConfig, load_config
from src.father.visit_metrics import compute_visit_metrics
from src.models.child import Appointment, BotQuestion, ClientHistory, FeatureRequest, UnmetDemand
from src.services.timezone import now_aware

if TYPE_CHECKING:
    from telegram.ext import Application


@dataclass
class ReportData:
    text: str
    total_appointments: int = 0
    cancellations: int = 0
    completed: int = 0
    no_shows: int = 0
    new_clients: int = 0
    revenue: float = 0.0
    # RPT-1: Visit + Conversion metrics
    visited_clients: int = 0
    booked_clients: int = 0
    visited_not_booked: int = 0
    conversion_rate: float = 0.0
    # RPT-2: Three appointment counters
    scheduled_today_confirmed: int = 0
    total_appointments_for_today: int = 0
    # RPT-8: Quick wins - derived rates
    no_show_rate: float = 0.0
    cancellation_rate: float = 0.0


logger = logging.getLogger(__name__)

REPORT_HOUR = 22  # 22:00


async def _send_owner_message(bot, chat_id: int, text: str) -> None:
    try:
        await bot.send_message(chat_id=chat_id, text=text)
    except Exception:
        logger.exception("Failed to send daily report to owner")


async def daily_report_loop(app: Application) -> None:
    while True:
        now = now_aware()
        target = now.replace(hour=REPORT_HOUR, minute=0, second=0, microsecond=0)
        if now > target:
            target += timedelta(days=1)
        wait = (target - now).total_seconds()
        logger.info("Next daily report at %s (in %d seconds)", target.isoformat(), wait)
        await asyncio.sleep(wait)

        owner_id = app.bot_data.get("_owner_id")
        if not owner_id:
            logger.warning("No owner_id set, skipping daily report")
            continue

        try:
            cfg = load_config(app.bot_data.get("_bot_id", "config"))
            result = await generate_daily_report(
                app.bot_data["_sessionmaker"],
                app.bot_data.get("_owner_db_id"),
                cfg=cfg,
            )
        except Exception:
            logger.exception("Daily report failed")
            continue

        if isinstance(result, str):
            await _send_owner_message(app.bot, owner_id, result)
            continue

        await _send_owner_message(app.bot, owner_id, result.text)
        try:
            review = await generate_daily_questions_review(
                app.bot_data["_sessionmaker"],
                app.bot_data.get("_owner_db_id"),
            )
            if review:
                await _send_owner_message(app.bot, owner_id, review)
        except Exception:
            logger.exception("Daily questions review failed")
        try:
            from src.services.registry_client import send_report_to_father

            await send_report_to_father(
                app.bot_data.get("_bot_id", "config"),
                result.total_appointments,
                result.new_clients,
                result.revenue,
                result.no_shows,
                father_api_url=cfg.father.api_url,
            )
        except Exception:
            logger.exception("Failed to send report to father")


async def generate_daily_report(
    sm,
    owner_id: int | None,
    cfg=None,
) -> ReportData | str:
    if not sm:
        return "Dnevni izveštaj: baza nije dostupna."

    if cfg is None:
        from src.config import load_config

        cfg = load_config("config")
    from src.services.currency import format_price

    today = date.today()

    async with sm() as session:
        new_bookings = (
            await session.scalar(
                select(func.count(Appointment.id)).where(
                    Appointment.owner_id == owner_id,
                    func.date(Appointment.created_at) == today,
                    Appointment.status == "confirmed",
                )
            )
            or 0
        )

        cancellations = (
            await session.scalar(
                select(func.count(Appointment.id)).where(
                    Appointment.owner_id == owner_id,
                    func.date(Appointment.created_at) == today,
                    Appointment.status == "cancelled",
                )
            )
            or 0
        )

        completed = (
            await session.scalar(
                select(func.count(Appointment.id)).where(
                    Appointment.owner_id == owner_id,
                    func.date(Appointment.appointment_date) == today,
                    Appointment.status == "completed",
                )
            )
            or 0
        )

        no_shows = (
            await session.scalar(
                select(func.count(Appointment.id)).where(
                    Appointment.owner_id == owner_id,
                    func.date(Appointment.appointment_date) == today,
                    Appointment.status == "no_show",
                )
            )
            or 0
        )

        total_spent = (
            await session.scalar(
                select(func.coalesce(func.sum(ClientHistory.total_spent), 0)).where(
                    ClientHistory.owner_id == owner_id,
                )
            )
            or 0.0
        )

        new_clients_today = (
            await session.scalar(
                select(func.count(ClientHistory.id)).where(
                    ClientHistory.owner_id == owner_id,
                    func.date(ClientHistory.first_visit) == today,
                )
            )
            or 0
        )

        clients = (
            (
                await session.execute(
                    select(ClientHistory)
                    .where(ClientHistory.owner_id == owner_id)
                    .order_by(ClientHistory.total_visits.desc())
                    .limit(10)
                )
            )
            .scalars()
            .all()
        )

        unmet = (
            await session.scalar(
                select(func.count(UnmetDemand.id)).where(
                    UnmetDemand.owner_id == owner_id,
                    func.date(UnmetDemand.created_at) == today,
                )
            )
            or 0
        )

        features = (
            await session.scalar(
                select(func.count(FeatureRequest.id)).where(
                    FeatureRequest.owner_id == owner_id,
                    func.date(FeatureRequest.created_at) == today,
                )
            )
            or 0
        )

        # RPT-2: Zakazano danas (confirmed, appointment_date == today)
        scheduled_today_confirmed = (
            await session.scalar(
                select(func.count(Appointment.id)).where(
                    Appointment.owner_id == owner_id,
                    func.date(Appointment.appointment_date) == today,
                    Appointment.status == "confirmed",
                )
            )
            or 0
        )

        # RPT-2: Ukupno termini za danas (svi statusi, appointment_date == today)
        total_appointments_for_today = (
            await session.scalar(
                select(func.count(Appointment.id)).where(
                    Appointment.owner_id == owner_id,
                    func.date(Appointment.appointment_date) == today,
                )
            )
            or 0
        )

    # RPT-1: Visit metrics
    visit_metrics = await compute_visit_metrics(sm, today, today)
    totals = visit_metrics.get("totals", {})
    visited_clients = totals.get("visited_clients", 0)
    booked_clients = totals.get("booked_clients", 0)
    visited_not_booked = totals.get("visited_not_booked", 0)
    conversion_rate = (booked_clients / visited_clients * 100) if visited_clients > 0 else 0.0

    # RPT-8: Quick wins - derived rates
    attended = completed + no_shows
    no_show_rate = (no_shows / attended * 100) if attended > 0 else 0.0

    total_created = new_bookings + cancellations
    cancellation_rate = (cancellations / total_created * 100) if total_created > 0 else 0.0


    spent_text = await format_price(total_spent, cfg)
    lines = [
        f"📊 Dnevni izveštaj — {today.strftime('%d.%m.%Y')}",
        "",
        "📋 Statistika:",
        f"  • Novih termina (kreirani danas, confirmed): {new_bookings}",
        f"  • Zakazano danas (confirmed): {scheduled_today_confirmed}",
        f"  • Ukupno termini za danas (svi statusi): {total_appointments_for_today}",
        f"  • Otkazanih: {cancellations}",
        f"  • Dolazaka: {completed}",
        f"  • Nedolazaka: {no_shows}",
        f"  • Novih klijenata: {new_clients_today}",
        f"  • Ukupna potrošnja: {spent_text}",
        "",
        "📈 Konverzija:",
        f"  • Posetio bota: {visited_clients}",
        f"  • Zakazao termin: {booked_clients}",
        f"  • Nije zakazao: {visited_not_booked}",
        f"  • Konverzija: {conversion_rate:.1f}%",
        "",
        "📊 Efikasnost:",
        f"  • Nedolazaka (no-show): {no_show_rate:.1f}%",
        f"  • Otkazivanja: {cancellation_rate:.1f}%",
        "",
        "👤 Klijenti (top 10):",
    ]
    for c in clients:
        spent = await format_price(c.total_spent, cfg)
        lines.append(f"  • {c.client_name} — {c.total_visits} poseta ({spent})")

    if unmet > 0 or features > 0:
        lines.extend(
            [
                "",
                "📥 Neprepoznate poruke:",
            ]
        )
        if unmet:
            lines.append(f"  • {unmet} neprepoznatih poruka")
        if features:
            lines.append(f"  • {features} detektovanih ograničenja")

    return ReportData(
        text="\n".join(lines),
        total_appointments=new_bookings,
        cancellations=cancellations,
        completed=completed,
        no_shows=no_shows,
        new_clients=new_clients_today,
        revenue=total_spent,
        visited_clients=visited_clients,
        booked_clients=booked_clients,
        visited_not_booked=visited_not_booked,
        conversion_rate=conversion_rate,
        scheduled_today_confirmed=scheduled_today_confirmed,
        total_appointments_for_today=total_appointments_for_today,
        no_show_rate=no_show_rate,
        cancellation_rate=cancellation_rate,
    )


async def generate_daily_questions_review(
    sm,
    owner_id: int | None,
    today: date | None = None,
) -> str | None:
    if not sm or not owner_id:
        return None
    today = today or date.today()

    async with sm() as session:
        result = await session.execute(
            select(
                BotQuestion.normalized_text,
                func.count(BotQuestion.id),
                func.sum(case((BotQuestion.status == "answered", 1), else_=0)),
            )
            .where(
                BotQuestion.owner_id == owner_id,
                func.date(BotQuestion.created_at) == today,
                BotQuestion.normalized_text != "",
            )
            .group_by(BotQuestion.normalized_text)
            .order_by(func.count(BotQuestion.id).desc())
        )
        rows = result.all()

    if not rows:
        return None

    lines = [f"📥 Pregled pitanja — {today.strftime('%d.%m.%Y')}", ""]
    for text, count, answered in rows:
        answered = int(answered or 0)
        status = f" ({answered} odgovoreno)" if answered else ""
        lines.append(f"  • {count}x „{text}“{status}")
    return "\n".join(lines)

# =============================================================================
# RPT-4: Service-level Analitika
# =============================================================================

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
    sm,
    owner_id: int,
    days: int = 30,
) -> ServiceReportData:
    """Generiše service-level analitiku za zadati period."""
    if days > 365:
        days = 365


    from src.models.child import Appointment, Service

    if isinstance(sm, (str, DatabaseConfig)):
        from src.database import get_sessionmaker
        sm = get_sessionmaker(sm)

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
            total = stats["count"]
            cancelled = stats.get("cancelled", 0)
            no_show = stats.get("no_show", 0)

            cancellation_rate = (cancelled / total * 100) if total > 0 else 0.0
            attended = stats.get("completed", 0) + stats.get("no_show", 0)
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


# =============================================================================
# RPT-5: Peak Hours / Day-of-Week
# =============================================================================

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
    sm,
    owner_id: int,
    days: int = 30,
) -> ScheduleReportData:
    """Generiše peak hours / day-of-week analitiku."""
    if days > 365:
        days = 365

    from sqlalchemy import func

    from src.models.child import Appointment

    if isinstance(sm, (str, DatabaseConfig)):
        from src.database import get_sessionmaker
        sm = get_sessionmaker(sm)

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
        total_appointments = sum(row.count for row in hourly_data)

        day_names = ["Pon", "Uto", "Sre", "Čet", "Pet", "Sub", "Ned"]

        hourly_stats = []
        for row in hourly_data:
            hour = int(row.hour)
            count = row.count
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
            count = row.count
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


# =============================================================================
# RPT-6: Employee Performance
# =============================================================================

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
    sm,
    owner_id: int,
    days: int = 30,
) -> EmployeeReportData:
    """Generiše employee performance report."""
    if days > 365:
        days = 365


    from src.models.child import Appointment, Employee

    if isinstance(sm, (str, DatabaseConfig)):
        from src.database import get_sessionmaker
        sm = get_sessionmaker(sm)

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
            total = stats["count"]
            revenue = stats.get("revenue", 0.0)

            cancellation_rate = (stats.get("cancelled", 0) / total * 100) if total > 0 else 0.0
            attended = stats.get("completed", 0) + stats.get("no_show", 0)
            no_show_rate = (stats.get("no_show", 0) / attended * 100) if attended > 0 else 0.0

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
