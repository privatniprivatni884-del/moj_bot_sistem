from __future__ import annotations

from datetime import date, time

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.models.base import Base
from src.models.child import Appointment, Owner, Service


def _child_tables_payment():
    names = {
        "owners",
        "services",
        "schedules",
        "schedule_overrides",
        "employees",
        "employee_schedules",
        "employee_services",
        "appointments",
        "client_history",
        "unmet_demands",
        "feature_requests",
        "blacklist",
        "recurring_rules",
        "locations",
        "import_logs",
        "import_appointment_logs",
    }
    return [t for n, t in Base.metadata.tables.items() if n in names]


@pytest.fixture
def session():
    e = create_engine("sqlite://", echo=False)
    for table in _child_tables_payment():
        table.create(e)
    with Session(e) as s:
        yield s


class TestPaymentModelFields:
    def test_owner_has_accepts_online_payment(self) -> None:
        assert hasattr(Owner, "accepts_online_payment")

    def test_owner_accepts_online_payment_defaults_false(self, session) -> None:
        owner = Owner(telegram_id=999, name="Test")
        session.add(owner)
        session.flush()
        assert owner.accepts_online_payment is False

    def test_service_has_currency(self) -> None:
        assert hasattr(Service, "currency")

    def test_service_currency_defaults_eur(self, session) -> None:
        owner = Owner(telegram_id=888, name="Test")
        session.add(owner)
        session.flush()
        svc = Service(
            owner_id=owner.id,
            name="Test",
            duration_minutes=30,
            price=25.0,
        )
        session.add(svc)
        session.flush()
        assert svc.currency == "EUR"

    def test_appointment_has_payment_status(self) -> None:
        assert hasattr(Appointment, "payment_status")

    def test_appointment_payment_status_defaults_none(self, session) -> None:
        owner = Owner(telegram_id=777, name="Test")
        session.add(owner)
        session.flush()
        svc = Service(
            owner_id=owner.id,
            name="Test",
            duration_minutes=30,
        )
        session.add(svc)
        session.flush()
        apt = Appointment(
            owner_id=owner.id,
            service_id=svc.id,
            client_name="Client",
            appointment_date=date(2026, 8, 1),
            start_time=time(10, 0),
            end_time=time(10, 30),
            cancellation_code="test123",
        )
        session.add(apt)
        session.flush()
        assert apt.payment_status is None
