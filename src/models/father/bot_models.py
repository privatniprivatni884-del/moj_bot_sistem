from datetime import datetime

import sqlalchemy as sa
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin, TimestampMixin

FATHER_SCHEMA = "father"

JSONB_VARIANT = JSONB().with_variant(sa.JSON(), "sqlite")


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
    owner_telegram_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    template: Mapped[str] = mapped_column(String(255), default="")
    status: Mapped[str] = mapped_column(String(20), default="active")
    last_report_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=True)
    last_event_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    cross_learning_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=sa.text("true"), nullable=False
    )
    father_id: Mapped[str | None] = mapped_column(String(255), nullable=True, server_default="")
    cloned_from: Mapped[str | None] = mapped_column(String(255), nullable=True)
    industry_category: Mapped[str | None] = mapped_column(String(100), nullable=True)
    language_preference: Mapped[str | None] = mapped_column(String(10), nullable=True)
    privacy_kb_propagation: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=sa.text("true")
    )
    privacy_schedule_mining: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=sa.text("true")
    )
    privacy_missing_service: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=sa.text("true")
    )
    cross_template_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=sa.text("false")
    )
    experiment_bucket: Mapped[str | None] = mapped_column(String(20), nullable=True)
    reviewer_config: Mapped[dict | None] = mapped_column(JSONB_VARIANT, nullable=True)


class BotDeployment(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_deployments"
    __table_args__ = {"schema": FATHER_SCHEMA}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False)
    version: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="deployed")
    log: Mapped[str] = mapped_column(Text, default="")


class BotEvent(Base, IdentifiedMixin, TimestampMixin):
    __tablename__ = "bot_events"
    __table_args__ = (
        UniqueConstraint("bot_id", "event_key", name="uq_bot_events_bot_id_event_key"),
        {"schema": FATHER_SCHEMA},
    )

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    event_type: Mapped[str] = mapped_column(String(50), nullable=False)
    payload_json: Mapped[str] = mapped_column(Text, default="{}")
    event_key: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
