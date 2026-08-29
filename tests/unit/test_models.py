from __future__ import annotations

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.models.base import Base
from src.models.child import (
    Appointment,
    Blacklist,
    ClientHistory,
    Employee,
    EmployeeService,
    FeatureRequest,
    ImportAppointmentLog,
    ImportLog,
    Owner,
    Schedule,
    ScheduleOverride,
    Service,
    UnmetDemand,
)
from src.models.father import BotEvent


def _child_tables():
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
        "locations",
        "import_logs",
        "import_appointment_logs",
    }
    return [t for n, t in Base.metadata.tables.items() if n in names]


@pytest.fixture
def engine():
    e = create_engine("sqlite://", echo=False)
    for table in _child_tables():
        table.create(e)
    return e


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


class TestOwner:
    def test_create(self, session):
        owner = Owner(telegram_id=123, name="Test Vlasnik")
        session.add(owner)
        session.commit()
        assert owner.id == 1
        assert owner.business_name == ""
        assert owner.timezone == "Europe/Belgrade"

    def test_telegram_id_unique(self, session):
        session.add(Owner(telegram_id=1, name="A"))
        session.commit()
        session.add(Owner(telegram_id=1, name="B"))
        with pytest.raises(Exception):
            session.commit()


class TestService:
    def test_create(self, session):
        owner = Owner(telegram_id=1, name="Vlasnik")
        session.add(owner)
        session.flush()
        service = Service(owner_id=owner.id, name="Šišanje", duration_minutes=30)
        session.add(service)
        session.commit()
        assert service.price == 0.0


class TestSchedule:
    def test_create(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        from datetime import time

        sched = Schedule(owner_id=owner.id, day_of_week=1, start_time=time(9), end_time=time(17))
        session.add(sched)
        session.commit()
        assert sched.is_active is True


class TestScheduleOverride:
    def test_create(self, session):
        from datetime import date

        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        so = ScheduleOverride(owner_id=owner.id, override_date=date.today(), is_closed=True)
        session.add(so)
        session.commit()
        assert so.reason == ""


class TestEmployee:
    def test_create(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        emp = Employee(owner_id=owner.id, name="Radnik")
        session.add(emp)
        session.commit()
        assert emp.telegram_id is None


class TestAppointment:
    def test_full_flow(self, session):
        from datetime import date, time

        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        service = Service(owner_id=owner.id, name="Šišanje", duration_minutes=30)
        session.add(service)
        session.flush()
        appt = Appointment(
            owner_id=owner.id,
            service_id=service.id,
            client_name="Klijent",
            appointment_date=date.today(),
            start_time=time(10),
            end_time=time(10, 30),
            cancellation_code="abc123",
        )
        session.add(appt)
        session.commit()
        assert appt.status == "confirmed"
        assert appt.cancellation_code == "abc123"

    def test_unique_cancellation_code(self, session):
        from datetime import date, time

        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        service = Service(owner_id=owner.id, name="S", duration_minutes=30)
        session.add(service)
        session.flush()
        appt1 = Appointment(
            owner_id=owner.id,
            service_id=service.id,
            client_name="A",
            appointment_date=date.today(),
            start_time=time(9),
            end_time=time(9, 30),
            cancellation_code="same",
        )
        appt2 = Appointment(
            owner_id=owner.id,
            service_id=service.id,
            client_name="B",
            appointment_date=date.today(),
            start_time=time(10),
            end_time=time(10, 30),
            cancellation_code="same",
        )
        session.add(appt1)
        session.add(appt2)
        with pytest.raises(Exception):
            session.commit()


class TestClientHistory:
    def test_create(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        ch = ClientHistory(owner_id=owner.id, client_name="Marko", total_visits=5)
        session.add(ch)
        session.commit()
        assert ch.total_spent == 0.0


class TestUnmetDemand:
    def test_create(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        ud = UnmetDemand(owner_id=owner.id, client_message="Trebam masažu")
        session.add(ud)
        session.commit()
        assert ud.is_notified is False


class TestFeatureRequest:
    def test_create(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        fr = FeatureRequest(
            owner_id=owner.id, request_type="employee", description="Dodaj zaposlene"
        )
        session.add(fr)
        session.commit()
        assert fr.is_sent_to_father is False


class TestBlacklist:
    def test_create(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        bl = Blacklist(owner_id=owner.id, client_name="Nezeljeni")
        session.add(bl)
        session.commit()
        assert bl.is_active is True


class TestImportLog:
    def test_create(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        log = ImportLog(
            owner_id=owner.id,
            filename="employees.csv",
            format="csv",
            mode="merge",
            strict_mode=True,
            status="completed",
            total_rows=5,
            imported_employees=3,
            imported_schedules=12,
            imported_services=4,
            imported_employee_ids="[1,2,3]",
            imported_schedule_ids="[10,11,12]",
            error_count=0,
            errors_json="[]",
        )
        session.add(log)
        session.commit()
        assert log.id is not None
        assert log.filename == "employees.csv"

    def test_defaults(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        log = ImportLog(owner_id=owner.id, filename="test.csv")
        session.add(log)
        session.commit()
        assert log.status == "pending"
        assert log.mode == "merge"
        assert log.strict_mode is True

    def test_query_by_status(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        session.add(ImportLog(owner_id=owner.id, filename="a.csv", status="completed"))
        session.add(ImportLog(owner_id=owner.id, filename="b.csv", status="failed"))
        session.commit()
        logs = (
            session.execute(select(ImportLog).where(ImportLog.status == "completed"))
            .scalars()
            .all()
        )
        assert len(logs) == 1


class TestImportAppointmentLog:
    def test_create(self, session):
        log = ImportAppointmentLog(
            owner_id=1,
            filename="appointments.csv",
            format="csv",
            mode="merge",
            status="completed",
            total_rows=15,
            imported_appointments=12,
            conflict_count=0,
            imported_appointment_ids="[1,2,3]",
            errors_json="[]",
        )
        session.add(log)
        session.commit()
        assert log.id is not None
        assert log.filename == "appointments.csv"
        assert log.imported_appointments == 12

    def test_defaults(self, session):
        log = ImportAppointmentLog(owner_id=1)
        session.add(log)
        session.commit()
        assert log.status == "pending"
        assert log.mode == "merge"
        assert log.total_rows == 0


class TestRelationships:
    def test_owner_services(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        s1 = Service(owner_id=owner.id, name="S1", duration_minutes=30)
        s2 = Service(owner_id=owner.id, name="S2", duration_minutes=45)
        session.add_all([s1, s2])
        session.commit()
        session.refresh(owner)
        assert len(owner.services) == 2

    def test_service_appointments(self, session):
        from datetime import date, time

        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        service = Service(owner_id=owner.id, name="S", duration_minutes=30)
        session.add(service)
        session.flush()
        a1 = Appointment(
            owner_id=owner.id,
            service_id=service.id,
            client_name="A",
            appointment_date=date.today(),
            start_time=time(9),
            end_time=time(9, 30),
            cancellation_code="c1",
        )
        a2 = Appointment(
            owner_id=owner.id,
            service_id=service.id,
            client_name="B",
            appointment_date=date.today(),
            start_time=time(10),
            end_time=time(10, 30),
            cancellation_code="c2",
        )
        session.add_all([a1, a2])
        session.commit()
        session.refresh(service)
        assert len(service.appointments) == 2


class TestEmployeeService:
    def test_create(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        emp = Employee(owner_id=owner.id, name="Marko")
        session.add(emp)
        session.flush()
        svc = Service(owner_id=owner.id, name="Šišanje", duration_minutes=30)
        session.add(svc)
        session.flush()
        es = EmployeeService(employee_id=emp.id, service_id=svc.id)
        session.add(es)
        session.commit()
        assert es.id is not None
        assert es.employee_id == emp.id
        assert es.service_id == svc.id

    def test_relationship(self, session):
        owner = Owner(telegram_id=1, name="V")
        session.add(owner)
        session.flush()
        emp = Employee(owner_id=owner.id, name="Marko")
        session.add(emp)
        session.flush()
        svc1 = Service(owner_id=owner.id, name="Šišanje", duration_minutes=30)
        svc2 = Service(owner_id=owner.id, name="Farbanje", duration_minutes=60)
        session.add_all([svc1, svc2])
        session.flush()
        session.add_all(
            [
                EmployeeService(employee_id=emp.id, service_id=svc1.id),
                EmployeeService(employee_id=emp.id, service_id=svc2.id),
            ]
        )
        session.commit()
        session.refresh(emp)
        emp_svcs = (
            session.execute(select(EmployeeService).where(EmployeeService.employee_id == emp.id))
            .scalars()
            .all()
        )
        assert len(emp_svcs) == 2


class TestEmployeeInviteCode:
    def test_has_invite_code_column(self):
        cols = {c.name for c in Employee.__table__.columns}
        assert "invite_code" in cols

    def test_invite_code_unique_and_nullable(self):
        col = Employee.__table__.columns["invite_code"]
        assert col.unique is True
        assert col.nullable is True


class TestBotEvent:
    def test_table_and_columns(self):
        assert BotEvent.__tablename__ == "bot_events"
        cols = {c.name for c in BotEvent.__table__.columns}
        assert {"bot_id", "event_type", "payload_json", "id"} <= cols

    def test_unique_bot_id_event_key_constraint(self):
        constraints = BotEvent.__table__.constraints
        names = {c.name for c in constraints}
        assert "uq_bot_events_bot_id_event_key" in names
        constraint = next(
            c for c in constraints if c.name == "uq_bot_events_bot_id_event_key"
        )
        assert {c.name for c in constraint.columns} == {"bot_id", "event_key"}


def test_question_counter_model():
    from src.models.father import QuestionCounter
    assert QuestionCounter.__tablename__ == "f_question_counter"
    cols = {c.name for c in QuestionCounter.__table__.columns}
    assert {"bot_id", "language", "intent", "normalized_question", "count", "updated_at"}.issubset(cols)


def test_proactive_kb_queue_model():
    from src.models.father import ProactiveKBQueue
    assert ProactiveKBQueue.__tablename__ == "f_proactive_kb_queue"
    cols = {c.name for c in ProactiveKBQueue.__table__.columns}
    assert {"bot_id", "question_text", "normalized_question", "intent", "language", "status", "retry_count"}.issubset(cols)


def test_knowledge_base_proactive_source():
    from src.models.child import KnowledgeBase
    cols = {c.name for c in KnowledgeBase.__table__.columns}
    assert "proactive_source" in cols
