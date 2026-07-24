from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

FATHER_SCHEMA = "father"


class AIInsight(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "ai_insights"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    insight_type: Mapped[str] = mapped_column(String(50), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="info")
    metadata_json: Mapped[str] = mapped_column(Text, default="{}")


class AIDecision(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "ai_decisions"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(50), nullable=False)
    target: Mapped[str] = mapped_column(String(20), default="")
    message: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(20), default="info")
    was_helpful: Mapped[bool | None] = mapped_column(Boolean, nullable=True)


class BotQuestion(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_questions"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    target: Mapped[str] = mapped_column(String(20), nullable=False)
    question: Mapped[str] = mapped_column(Text, nullable=False)
    answered: Mapped[bool] = mapped_column(Boolean, default=False)
    answer_text: Mapped[str] = mapped_column(Text, default="")


class BotAnswer(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_answers"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    question_id: Mapped[int] = mapped_column(Integer, nullable=False)
    answer_text: Mapped[str] = mapped_column(Text, nullable=False)


class BotRegistry(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_registry"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    token_encrypted: Mapped[str] = mapped_column(String(255), nullable=False)
    owner_telegram_id: Mapped[int] = mapped_column(Integer, nullable=False)
    template: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    last_report_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class DailyReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "daily_reports"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    report_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    new_clients: Mapped[int] = mapped_column(Integer, default=0)
    revenue: Mapped[float] = mapped_column(Float, default=0.0)
    no_shows: Mapped[int] = mapped_column(Integer, default=0)
    insights: Mapped[str] = mapped_column(Text, default="")


class AnalyticsAggregate(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "analytics_aggregates"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    period: Mapped[str] = mapped_column(String(20), nullable=False)
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_revenue: Mapped[float] = mapped_column(Float, default=0.0)
    unique_clients: Mapped[int] = mapped_column(Integer, default=0)


class ExtensionLog(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "extension_logs"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    extension: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="pending")


class MonthlyReport(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "monthly_reports"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    month: Mapped[str] = mapped_column(String(7), nullable=False)
    total_appointments: Mapped[int] = mapped_column(Integer, default=0)
    total_revenue: Mapped[float] = mapped_column(Float, default=0.0)
    new_clients: Mapped[int] = mapped_column(Integer, default=0)
    returning_clients: Mapped[int] = mapped_column(Integer, default=0)


class BotDeployment(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_deployments"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="deployed")
    log: Mapped[str] = mapped_column(Text, default="")
