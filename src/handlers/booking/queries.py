from __future__ import annotations

import logging
from datetime import date, time
from typing import TYPE_CHECKING

from sqlalchemy import select

from src.models.child import (
    Appointment,
    Employee,
    EmployeeSchedule,
    EmployeeService,
    Location,
    Owner,
    ScheduleOverride,
    Service,
)
from src.services.scheduler import (
    DayOverride,
    ServiceConfig,
    Slot,
    WorkingHours,
    generate_slots,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from telegram.ext import ContextTypes

logger = logging.getLogger(__name__)


async def _get_employees_for_service(sm, cfg, service_item) -> list:
    if not sm:
        return []
    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            return []
        stmt = select(Employee).where(Employee.owner_id == owner_obj.id).where(Employee.is_active)
        result = await session.execute(stmt)
        all_employees: list[Employee] = list(result.scalars().all())
        if not all_employees:
            return []
        svc_name = service_item.name
        svc_result = await session.execute(
            select(Service).where(Service.owner_id == owner_obj.id, Service.name == svc_name)
        )
        db_svc = svc_result.scalar_one_or_none()
        if not db_svc:
            return []
        es_result = await session.execute(
            select(EmployeeService.employee_id).where(EmployeeService.service_id == db_svc.id)
        )
        restricted_ids = {row[0] for row in es_result.all()}
        if not restricted_ids:
            return all_employees
        return [e for e in all_employees if e.id in restricted_ids]


async def _get_employee_hours(sm, employee_id: int) -> list:
    if not sm:
        return []
    async with sm() as session:
        result = await session.execute(
            select(EmployeeSchedule).where(EmployeeSchedule.employee_id == employee_id)
        )
        rows = result.scalars().all()
        if not rows:
            return []
        return [WorkingHours(r.day_of_week, r.start_time, r.end_time) for r in rows]


async def _get_locations_for_owner(sm, cfg) -> list:
    if not sm:
        return []
    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            return []
        result = await session.execute(
            select(Location).where(Location.owner_id == owner_obj.id, Location.is_active)
        )
        return list(result.scalars().all())


async def _get_overrides(context: ContextTypes.DEFAULT_TYPE, day: date) -> list[DayOverride]:
    sm = context.bot_data.get("_sessionmaker")
    owner_id = context.bot_data.get("_owner_db_id")
    if not sm or not owner_id:
        return []
    async with sm() as session:
        result = await session.execute(
            select(ScheduleOverride).where(
                ScheduleOverride.owner_id == owner_id,
                ScheduleOverride.override_date == day,
            )
        )
        rows = result.scalars().all()
    return [
        DayOverride(
            date=ov.override_date, is_closed=ov.is_closed, start=ov.start_time, end=ov.end_time
        )
        for ov in rows
    ]


async def _get_existing_slots(
    cfg,
    day: date,
    context: ContextTypes.DEFAULT_TYPE,
    employee_id: int | None = None,
    exclude_appointment_id: int | None = None,
) -> list[Slot]:
    sm: async_sessionmaker[AsyncSession] | None = context.bot_data.get("_sessionmaker")
    if not sm:
        return []
    async with sm() as session:
        stmt = (
            select(Appointment.appointment_date, Appointment.start_time, Appointment.end_time)
            .where(Appointment.appointment_date == day)
            .where(Appointment.status.in_(["confirmed", "pending"]))
        )
        if employee_id is not None:
            stmt = stmt.where(Appointment.employee_id == employee_id)
        if exclude_appointment_id is not None:
            stmt = stmt.where(Appointment.id != exclude_appointment_id)
        result = await session.execute(stmt)
        return [Slot(row.appointment_date, row.start_time, row.end_time) for row in result.all()]


async def _get_available_slots(cfg, day: date, context: ContextTypes.DEFAULT_TYPE) -> list[Slot]:
    def _parse_time(t: str) -> time:
        parts = t.split(":")
        return time(int(parts[0]), int(parts[1]))

    wh = [
        WorkingHours(sch.day_of_week, _parse_time(sch.start_time), _parse_time(sch.end_time))
        for sch in cfg.bot.schedule
    ]
    if context.user_data is None:
        return []
    service = context.user_data.get("selected_service")
    if not service:
        return []
    svc_cfg = ServiceConfig(
        service.name, service.duration_minutes, service.price, getattr(service, "buffer_minutes", 0)
    )
    overrides = await _get_overrides(context, day)
    emp_id = context.user_data.get("selected_employee_id")
    if emp_id and emp_id != "any":
        sm = context.bot_data.get("_sessionmaker")
        emp_hours = await _get_employee_hours(sm, emp_id) if sm else None
        existing = await _get_existing_slots(cfg, day, context, employee_id=emp_id)
        return generate_slots(
            day, svc_cfg, wh, existing, overrides=overrides, employee_hours=emp_hours or None
        )
    existing = await _get_existing_slots(cfg, day, context)
    return generate_slots(day, svc_cfg, wh, existing, overrides=overrides)


async def _get_owner(session: AsyncSession, owner_telegram_id: int) -> Owner | None:
    result = await session.execute(select(Owner).where(Owner.telegram_id == owner_telegram_id))
    return result.scalar_one_or_none()


async def _assign_any_employee(
    session: AsyncSession, slot: Slot, service_id: int, owner_id: int
) -> int | None:
    busy_subq = select(Appointment.employee_id).where(
        Appointment.appointment_date == slot.day,
        Appointment.start_time < slot.end,
        Appointment.end_time > slot.start,
        Appointment.status.in_(["confirmed", "pending"]),
    )
    stmt = (
        select(Employee.id)
        .where(Employee.owner_id == owner_id, Employee.is_active)
        .where(~Employee.id.in_(busy_subq))
        .limit(1)
    )
    result = await session.execute(stmt)
    return result.scalar_one_or_none()


async def _get_service(session: AsyncSession, owner_id: int, name: str) -> Service | None:
    result = await session.execute(
        select(Service).where(Service.owner_id == owner_id, Service.name == name)
    )
    return result.scalar_one_or_none()


async def _get_service_by_id(
    session: AsyncSession, owner_id: int, service_id: int
) -> Service | None:
    result = await session.execute(
        select(Service).where(
            Service.owner_id == owner_id,
            Service.id == service_id,
            Service.is_active,
        )
    )
    return result.scalar_one_or_none()


async def _get_active_services(sm, cfg) -> list[Service]:
    if not sm:
        return list(cfg.bot.services)
    async with sm() as session:
        owner = await session.execute(select(Owner).where(Owner.telegram_id == cfg.bot.owner_id))
        owner_obj = owner.scalar_one_or_none()
        if not owner_obj:
            return list(cfg.bot.services)
        result = await session.execute(
            select(Service)
            .where(Service.owner_id == owner_obj.id, Service.is_active)
            .order_by(Service.name)
        )
        services = list(result.scalars().all())
    return services or list(cfg.bot.services)
