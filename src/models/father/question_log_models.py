from datetime import datetime

from sqlalchemy import DateTime, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, IdentifiedMixin


class QuestionLog(Base, IdentifiedMixin):
    __tablename__ = "f_question_log"
    __table_args__ = {}

    bot_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    event_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    detected_intent: Mapped[str | None] = mapped_column(String(50), nullable=True)
    language: Mapped[str] = mapped_column(String(10), server_default="sr")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
