from datetime import date, datetime, time

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.config.defaults import OWNER_SETTINGS_DEFAULTS
from src.models.base import Base, IdentifiedMixin, TimestampMixin


class ImportLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "import_logs"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String(500), default="")
    format: Mapped[str] = mapped_column(String(10), default="csv")
    mode: Mapped[str] = mapped_column(String(20), default="merge")
    strict_mode: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    imported_employees: Mapped[int] = mapped_column(Integer, default=0)
    imported_schedules: Mapped[int] = mapped_column(Integer, default=0)
    imported_services: Mapped[int] = mapped_column(Integer, default=0)
    imported_employee_ids: Mapped[str] = mapped_column(Text, default="")
    imported_schedule_ids: Mapped[str] = mapped_column(Text, default="")
    imported_promotions: Mapped[int] = mapped_column(Integer, default=0)
    imported_promotion_ids: Mapped[str] = mapped_column(Text, default="")
    imported_service_ids: Mapped[str] = mapped_column(Text, default="")
    error_count: Mapped[int] = mapped_column(Integer, default=0)
    errors_json: Mapped[str] = mapped_column(Text, default="")
    reverted_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)


class ImportAppointmentLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "import_appointment_logs"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String(500), default="")
    format: Mapped[str] = mapped_column(String(10), default="csv")
    mode: Mapped[str] = mapped_column(String(20), default="merge")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    total_rows: Mapped[int] = mapped_column(Integer, default=0)
    imported_appointments: Mapped[int] = mapped_column(Integer, default=0)
    conflict_count: Mapped[int] = mapped_column(Integer, default=0)
    imported_appointment_ids: Mapped[str] = mapped_column(Text, default="")
    errors_json: Mapped[str] = mapped_column(Text, default="")
    reverted_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)


class Owner(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "owners"

    telegram_id: Mapped[int] = mapped_column(BigInteger, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str] = mapped_column(String(50), default="")
    email: Mapped[str] = mapped_column(String(255), default="")
    business_name: Mapped[str] = mapped_column(String(255), default="")
    timezone: Mapped[str] = mapped_column(String(50), default="Europe/Belgrade")
    language: Mapped[str] = mapped_column(String(10), default="sr")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    accepts_online_payment: Mapped[bool] = mapped_column(Boolean, default=False)
    is_worker: Mapped[bool] = mapped_column(Boolean, default=False)
    onboarding_complete: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # F2.1: poslovni settings iz DB — defaulti IZ JEDNOG IZVORA
    # (src/config/defaults.py, debt-sweep Task 8); server_default DRŽI DDL
    # create_all-a i ALTER-a identičnim (str() over the same value)
    booking_type: Mapped[str] = mapped_column(
        String(20),
        default=OWNER_SETTINGS_DEFAULTS["booking_type"],
        server_default=str(OWNER_SETTINGS_DEFAULTS["booking_type"]),
    )
    buffer_minutes: Mapped[int] = mapped_column(
        Integer,
        default=OWNER_SETTINGS_DEFAULTS["buffer_minutes"],
        server_default=str(OWNER_SETTINGS_DEFAULTS["buffer_minutes"]),
    )
    booking_horizon_days: Mapped[int] = mapped_column(
        Integer,
        default=OWNER_SETTINGS_DEFAULTS["booking_horizon_days"],
        server_default=str(OWNER_SETTINGS_DEFAULTS["booking_horizon_days"]),
    )
    cancel_deadline_min: Mapped[int] = mapped_column(
        Integer,
        default=OWNER_SETTINGS_DEFAULTS["cancel_deadline_min"],
        server_default=str(OWNER_SETTINGS_DEFAULTS["cancel_deadline_min"]),
    )
    base_currency: Mapped[str] = mapped_column(
        String(10),
        default=OWNER_SETTINGS_DEFAULTS["base_currency"],
        server_default=str(OWNER_SETTINGS_DEFAULTS["base_currency"]),
    )
    display_currency: Mapped[str] = mapped_column(
        String(10),
        default=OWNER_SETTINGS_DEFAULTS["display_currency"],
        server_default=str(OWNER_SETTINGS_DEFAULTS["display_currency"]),
    )

    services = relationship("Service", back_populates="owner", cascade="all, delete-orphan")
    employees = relationship("Employee", back_populates="owner", cascade="all, delete-orphan")


class Service(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "services"
    __table_args__ = (
        UniqueConstraint("owner_id", "name", name="uq_service_owner_name"),
    )

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    price: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(10), default="EUR")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    owner = relationship("Owner", back_populates="services")
    appointments = relationship("Appointment", back_populates="service")
    employee_services = relationship(
        "EmployeeService", back_populates="service", cascade="all, delete-orphan"
    )
    promotions = relationship(
        "Promotion", secondary="promotion_services", back_populates="services"
    )


class Promotion(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "promotions"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    discount_type: Mapped[str] = mapped_column(String(20), default="percent")
    discount_value: Mapped[float] = mapped_column(Float, default=0.0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    services = relationship(
        "Service",
        secondary="promotion_services",
        back_populates="promotions",
    )


class PromotionService(Base):
    __tablename__ = "promotion_services"

    promotion_id: Mapped[int] = mapped_column(
        ForeignKey("promotions.id"), primary_key=True
    )
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"), primary_key=True)


class Schedule(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "schedules"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ScheduleOverride(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "schedule_overrides"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    override_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_closed: Mapped[bool] = mapped_column(Boolean, default=True)
    start_time: Mapped[time] = mapped_column(Time, nullable=True)
    end_time: Mapped[time] = mapped_column(Time, nullable=True)
    reason: Mapped[str] = mapped_column(String(255), default="")


class Employee(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "employees"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone: Mapped[str] = mapped_column(String(50), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    invite_code: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)

    owner = relationship("Owner", back_populates="employees")
    appointments = relationship("Appointment", back_populates="employee")
    schedule = relationship(
        "EmployeeSchedule", back_populates="employee", cascade="all, delete-orphan"
    )
    services = relationship(
        "EmployeeService", back_populates="employee", cascade="all, delete-orphan"
    )


class EmployeeSchedule(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "employee_schedules"

    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)

    employee = relationship("Employee", back_populates="schedule")


class EmployeeService(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "employee_services"
    __table_args__ = (
        UniqueConstraint("employee_id", "service_id", name="uq_employee_service"),
    )

    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), nullable=False)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"), nullable=False)

    employee = relationship("Employee", back_populates="services")
    service = relationship("Service", back_populates="employee_services")


class Appointment(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "appointments"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    service_id: Mapped[int] = mapped_column(ForeignKey("services.id"), nullable=False)
    employee_id: Mapped[int] = mapped_column(ForeignKey("employees.id"), nullable=True)
    client_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=True)
    client_name: Mapped[str] = mapped_column(String(255), nullable=False)
    client_phone: Mapped[str] = mapped_column(String(50), default="")
    appointment_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="confirmed")
    cancellation_code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    location: Mapped[str] = mapped_column(String(500), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    reminder_sent_24h: Mapped[bool] = mapped_column(Boolean, default=False)
    reminder_sent_2h: Mapped[bool] = mapped_column(Boolean, default=False)
    recurring_rule_id: Mapped[int] = mapped_column(ForeignKey("recurring_rules.id"), nullable=True)
    payment_status: Mapped[str | None] = mapped_column(String(20), nullable=True, default=None)

    service = relationship("Service", back_populates="appointments")
    employee = relationship("Employee", back_populates="appointments")


class RecurringRule(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "recurring_rules"

    frequency: Mapped[str] = mapped_column(String(20), nullable=False)
    day_of_week: Mapped[int] = mapped_column(Integer, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class ClientHistory(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "client_history"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    client_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=True)
    client_name: Mapped[str] = mapped_column(String(255), nullable=False)
    client_phone: Mapped[str] = mapped_column(String(50), default="")
    total_visits: Mapped[int] = mapped_column(Integer, default=0)
    total_spent: Mapped[float] = mapped_column(Float, default=0.0)
    last_visit: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    first_visit: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    total_no_shows: Mapped[int] = mapped_column(Integer, default=0)
    notes: Mapped[str] = mapped_column(Text, default="")
    last_notified_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)


class UnmetDemand(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "unmet_demands"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    client_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=True)
    client_message: Mapped[str] = mapped_column(Text, nullable=False)
    detected_service: Mapped[str] = mapped_column(String(255), default="")
    is_notified: Mapped[bool] = mapped_column(Boolean, default=False)


class FeatureRequest(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "feature_requests"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    request_type: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    is_sent_to_father: Mapped[bool] = mapped_column(Boolean, default=False)


class Location(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "locations"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(String(500), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Blacklist(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "blacklist"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    client_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=True)
    client_name: Mapped[str] = mapped_column(String(255), nullable=False)
    reason: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class BotQuestion(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "child_bot_questions"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
    source: Mapped[str] = mapped_column(String(50), default="father")
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    client_telegram_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    client_name: Mapped[str] = mapped_column(String(255), default="")
    normalized_text: Mapped[str] = mapped_column(String(500), default="", index=True)
    context_text: Mapped[str] = mapped_column(Text, default="")
    member_json: Mapped[str] = mapped_column(Text, default="[]")
    reply_mode: Mapped[str] = mapped_column(String(20), default="single")
    reply_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    answered_to_client_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reminded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class BotAnswer(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "child_bot_answers"

    question_id: Mapped[int] = mapped_column(ForeignKey("child_bot_questions.id"), nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False)
    action_taken: Mapped[str] = mapped_column(String(255), default="")
    was_helpful: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class KnowledgeBase(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "knowledge_base"

    __table_args__ = (
        CheckConstraint("confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)", name="ck_knowledge_base_confidence_range"),
    )
    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False, default="")
    keywords: Mapped[str] = mapped_column(Text, default="")
    usage_count: Mapped[int] = mapped_column(Integer, default=0)
    answered: Mapped[bool] = mapped_column(Boolean, default=False)
    proactive_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    cross_bot_source: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_template: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_bot_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    template_version: Mapped[str | None] = mapped_column(String(50), nullable=True)
    template: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    valid_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_question_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    quality_gate_result: Mapped[str | None] = mapped_column(String(20), nullable=True)
    quality_gate_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    calibrated_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)


class PendingEvent(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "pending_events"

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    event_key: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    sent: Mapped[bool] = mapped_column(Boolean, default=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class OwnerNotification(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "owner_notifications"

    owner_id: Mapped[int] = mapped_column(ForeignKey("owners.id"), nullable=False)
    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
