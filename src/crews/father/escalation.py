from __future__ import annotations

import logging

from src.crews.father.db import log_decision_event, save_escalation
from src.crews.models import EscalationRequest, MentorInsight

logger = logging.getLogger(__name__)


class EscalationManager:
    """Proverava da li Father treba da eskalira Godfather-u."""

    def should_escalate(self, insight: MentorInsight, context: dict | None = None) -> bool:
        if insight.action == "escalate":
            return True
        if insight.severity == "critical":
            return True
        return False

    async def push(self, db_cfg, req: EscalationRequest) -> int:
        dec_id = await save_escalation(db_cfg, req)
        await log_decision_event(
            db_cfg,
            dec_id,
            "escalated",
            "father",
            new_status="pending",
            notes=req.reason,
        )
        logger.info("Escalated to Godfather: %s", req.reason)
        return dec_id
