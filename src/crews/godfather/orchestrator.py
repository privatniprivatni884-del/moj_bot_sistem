from __future__ import annotations

import logging

from src.config import DatabaseConfig
from src.crews.father.db import log_decision_event
from src.crews.godfather.db import update_decision_status

logger = logging.getLogger(__name__)


class Orchestrator:
    def __init__(self, db_cfg: DatabaseConfig):
        self.db_cfg = db_cfg

    async def approve(self, decision_id: int, solution: dict | None = None) -> bool:
        await update_decision_status(self.db_cfg, decision_id, "approved", "godfather", solution)
        logger.info("Decision %d approved by Godfather", decision_id)
        return True

    async def reject(self, decision_id: int, reason: str = "") -> bool:
        await update_decision_status(self.db_cfg, decision_id, "rejected", "godfather")
        await log_decision_event(
            self.db_cfg,
            decision_id,
            "rejected",
            "godfather",
            notes=reason,
        )
        logger.info("Decision %d rejected by Godfather: %s", decision_id, reason)
        return True

    async def need_human(self, decision_id: int, reason: str = "") -> bool:
        await update_decision_status(self.db_cfg, decision_id, "need_human", "godfather")
        await log_decision_event(
            self.db_cfg,
            decision_id,
            "escalated_to_human",
            "godfather",
            notes=reason,
        )
        logger.info("Decision %d escalated to human: %s", decision_id, reason)
        return True
