from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

GODFATHER_SCHEMA = "godfather"


class FatherRegistry(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "father_registry"
    __table_args__ = {"schema": GODFATHER_SCHEMA}

    father_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), default="")
    api_key_hash: Mapped[str | None] = mapped_column(String(255), nullable=True, default="")
    status: Mapped[str] = mapped_column(String(50), default="active")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_report_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    child_bot_count: Mapped[int] = mapped_column(Integer, default=0)
    port: Mapped[int | None] = mapped_column(Integer, nullable=True)
    schema_name: Mapped[str | None] = mapped_column(String(63), nullable=True)
    managed_by: Mapped[str] = mapped_column(String(20), default="static", server_default="static")
    fail_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    restart_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    restart_window_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_restart_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    def __init__(self, **kwargs):
        kwargs.setdefault("managed_by", "static")
        kwargs.setdefault("fail_count", 0)
        kwargs.setdefault("restart_count", 0)
        super().__init__(**kwargs)


class SystemReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "system_reports"
    __table_args__ = {"schema": GODFATHER_SCHEMA}

    father_id: Mapped[str] = mapped_column(String(255), nullable=False)
    report_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    total_bots: Mapped[int] = mapped_column(Integer, default=0)
    active_bots: Mapped[int] = mapped_column(Integer, default=0)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_revenue: Mapped[float] = mapped_column(Float, default=0.0)
    total_clients: Mapped[int] = mapped_column(Integer, default=0)
    trends: Mapped[str] = mapped_column(Text, default="")


class FeatureRequestLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "feature_request_logs"
    __table_args__ = {"schema": GODFATHER_SCHEMA}

    father_bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    child_bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    request_type: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    template: Mapped[str] = mapped_column(String(255), default="", server_default="")
    is_implemented: Mapped[bool] = mapped_column(Boolean, default=False)

    def __init__(self, **kwargs):
        kwargs.setdefault("template", "")
        super().__init__(**kwargs)
