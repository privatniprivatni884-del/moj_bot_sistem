from datetime import datetime

from sqlalchemy import DateTime, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin
from src.models.father.utils import FATHER_SCHEMA


class DailyReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "daily_reports"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    report_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    new_clients: Mapped[int] = mapped_column(Integer, default=0)
    revenue: Mapped[float] = mapped_column(Float, default=0.0)
    no_shows: Mapped[int] = mapped_column(Integer, default=0)
    insights: Mapped[str] = mapped_column(Text, default="")


class AnalyticsAggregate(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "analytics_aggregates"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    period: Mapped[str] = mapped_column(String(20), nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_revenue: Mapped[float] = mapped_column(Float, default=0.0)
    unique_clients: Mapped[int] = mapped_column(Integer, default=0)


class MonthlyReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "monthly_reports"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_revenue: Mapped[float] = mapped_column(Float, default=0.0)
    new_clients: Mapped[int] = mapped_column(Integer, default=0)
    returning_clients: Mapped[int] = mapped_column(Integer, default=0)

    questions_total: Mapped[int] = mapped_column(Integer, default=0)
    questions_answered: Mapped[int] = mapped_column(Integer, default=0)
    clients_with_bookings: Mapped[int] = mapped_column(Integer, default=0)
    clients_with_cancellations: Mapped[int] = mapped_column(Integer, default=0)
    cancellation_rate: Mapped[float | None] = mapped_column(Float, nullable=True)
    visited_not_booked: Mapped[int] = mapped_column(Integer, default=0)
    # RPT-3 new fields
    visited_clients: Mapped[int] = mapped_column(Integer, default=0)
    conversion_rate: Mapped[float | None] = mapped_column(Float, nullable=True)

    def __init__(self, **kwargs):
        if "visited_clients" not in kwargs:
            kwargs["visited_clients"] = 0
        if "conversion_rate" not in kwargs:
            kwargs["conversion_rate"] = None
        super().__init__(**kwargs)


class SupervisorReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "supervisor_reports"
    __table_args__ = {"schema": FATHER_SCHEMA}

    period: Mapped[str] = mapped_column(String(20), nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    total_bots: Mapped[int] = mapped_column(Integer, default=0)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_insights: Mapped[int] = mapped_column(Integer, default=0)
    total_escalations: Mapped[int] = mapped_column(Integer, default=0)
    silent_bots: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str] = mapped_column(Text, default="")
    details_json: Mapped[str] = mapped_column(Text, default="{}")


class ExtensionLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "extension_logs"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    extension: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")
