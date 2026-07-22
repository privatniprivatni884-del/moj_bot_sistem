from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

GODFATHER_SCHEMA = "godfather"


class SystemReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "system_reports"
    __table_args__ = {"schema": GODFATHER_SCHEMA}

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
    is_implemented: Mapped[bool] = mapped_column(Boolean, default=False)
