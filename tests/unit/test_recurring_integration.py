from __future__ import annotations

from datetime import date, time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.models.base import Base
from src.models.child import Appointment, Owner, RecurringRule
from src.models.child import Service as Svc
from src.services.recurring import generate_dates

_TEST_TABLES = [t for t in Base.metadata.tables.values() if not t.schema]


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://", echo=False)
    for table in _TEST_TABLES:
        table.create(engine)
    with Session(engine) as session:
        yield session


def test_recurring_rule_crud(db_session):
    owner = Owner(telegram_id=1, name="V")
    db_session.add(owner)
    db_session.flush()

    svc = Svc(owner_id=owner.id, name="Test", duration_minutes=30, price=10.0)
    db_session.add(svc)
    db_session.flush()

    apt = Appointment(
        owner_id=owner.id,
        service_id=svc.id,
        client_name="Client",
        appointment_date=date(2026, 8, 3),
        start_time=time(10, 0),
        end_time=time(10, 30),
        cancellation_code="test-code-001",
    )
    db_session.add(apt)
    db_session.flush()

    rule = RecurringRule(
        appointment_id=apt.id,
        frequency="weekly",
        day_of_week=0,
        end_date=date(2026, 8, 31),
    )
    db_session.add(rule)
    db_session.flush()
    apt.recurring_rule_id = rule.id

    future_dates = generate_dates(
        appointment_date=date(2026, 8, 3),
        day_of_week=0,
        end_date=date(2026, 8, 31),
        from_date=date(2026, 8, 4),
    )
    for d in future_dates:
        db_session.add(
            Appointment(
                owner_id=owner.id,
                service_id=svc.id,
                client_name="Client",
                appointment_date=d,
                start_time=time(10, 0),
                end_time=time(10, 30),
                cancellation_code=f"test-code-{d.isoformat()}",
                recurring_rule_id=rule.id,
            )
        )

    db_session.commit()

    instances = (
        db_session.query(Appointment)
        .where(Appointment.recurring_rule_id == rule.id)
        .where(Appointment.status == "confirmed")
        .all()
    )
    assert len(instances) == 5
    assert rule.is_active is True


def test_cancel_series_marks_rule_inactive(db_session):
    owner = Owner(telegram_id=1, name="V")
    db_session.add(owner)
    db_session.flush()

    svc = Svc(owner_id=owner.id, name="Test", duration_minutes=30, price=10.0)
    db_session.add(svc)
    db_session.flush()

    apt = Appointment(
        owner_id=owner.id,
        service_id=svc.id,
        client_name="Client",
        appointment_date=date(2026, 8, 3),
        start_time=time(10, 0),
        end_time=time(10, 30),
        cancellation_code="test-code-002",
    )
    db_session.add(apt)
    db_session.flush()

    rule = RecurringRule(
        appointment_id=apt.id,
        frequency="weekly",
        day_of_week=0,
        end_date=date(2026, 8, 31),
    )
    db_session.add(rule)
    db_session.flush()
    apt.recurring_rule_id = rule.id
    db_session.commit()

    rule.is_active = False

    future_instances = (
        db_session.query(Appointment)
        .where(Appointment.recurring_rule_id == rule.id)
        .where(Appointment.status == "confirmed")
        .all()
    )
    for inst in future_instances:
        inst.status = "cancelled"
    db_session.commit()

    db_session.refresh(rule)
    assert rule.is_active is False
    remaining = (
        db_session.query(Appointment)
        .where(Appointment.recurring_rule_id == rule.id)
        .where(Appointment.status == "confirmed")
        .count()
    )
    assert remaining == 0


def test_generate_dates_returns_weekly(db_session):
    dates = generate_dates(
        appointment_date=date(2026, 7, 27),
        day_of_week=0,
        end_date=date(2026, 8, 17),
    )
    assert dates == [
        date(2026, 7, 27),
        date(2026, 8, 3),
        date(2026, 8, 10),
        date(2026, 8, 17),
    ]


def test_generate_dates_respects_from_date(db_session):
    dates = generate_dates(
        appointment_date=date(2026, 7, 27),
        day_of_week=0,
        end_date=date(2026, 8, 17),
        from_date=date(2026, 8, 1),
    )
    assert dates == [
        date(2026, 8, 3),
        date(2026, 8, 10),
        date(2026, 8, 17),
    ]
