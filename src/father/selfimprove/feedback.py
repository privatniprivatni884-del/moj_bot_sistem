"""Client feedback collection for outcome measurement."""

from __future__ import annotations

import json
import logging

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import FATHER_SCHEMA, OutcomeMeasurement

logger = logging.getLogger(__name__)

__all__ = [
    "store_feedback",
    "validate_feedback_type",
    "validate_score",
    "format_feedback_stored",
]

VALID_FEEDBACK_TYPES = {"booking", "visit"}
MIN_SCORE = 1
MAX_SCORE = 5


def validate_feedback_type(feedback_type: str) -> bool:
    return feedback_type in VALID_FEEDBACK_TYPES


def validate_score(score: int) -> bool:
    return MIN_SCORE <= score <= MAX_SCORE


def format_feedback_stored(feedback_type: str, score: int) -> str:
    return f"Feedback ({feedback_type}): {score}/5"


async def store_feedback(
    bot_id: str,
    feedback_type: str,
    score: int,
    decision_id: int | None = None,
    db_cfg: DatabaseConfig | None = None,
) -> OutcomeMeasurement | None:
    """Store client feedback as an outcome measurement."""
    if not validate_feedback_type(feedback_type):
        logger.warning("Invalid feedback_type: %s", feedback_type)
        return None
    if not validate_score(score):
        logger.warning("Invalid score: %s", score)
        return None

    if db_cfg is None:
        db_cfg = _load_father_db_cfg()

    details = json.dumps({"feedback_type": feedback_type})

    measurement = OutcomeMeasurement(
        decision_id=decision_id or 0,
        bot_id=bot_id,
        metric_type="feedback_score",
        metric_value=float(score),
        measurement_window_days=0,
        sample_before=0,
        sample_after=0,
        p_value=None,
        outcome_status="feedback",
        details=details,
    )

    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        session.add(measurement)
        await session.commit()
        logger.info("Feedback stored: bot=%s type=%s score=%d", bot_id, feedback_type, score)
        return measurement


def _load_father_db_cfg() -> DatabaseConfig:
    from src.config import load_config

    default_cfg = load_config("config")
    return DatabaseConfig(
        host=default_cfg.database.host,
        port=default_cfg.database.port,
        user=default_cfg.database.user,
        password=default_cfg.database.password,
        database=default_cfg.database.database,
        db_schema=FATHER_SCHEMA,
    )
