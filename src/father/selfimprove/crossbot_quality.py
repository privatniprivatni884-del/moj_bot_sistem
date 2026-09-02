"""Cross-bot quality gate: weighted confidence evaluation (SI-4-v2 §3.1)."""
from __future__ import annotations

import os
from sqlalchemy import select

from src.config import DatabaseConfig
from src.database import get_sessionmaker
from src.models.father import CrossBotKBEntry, CrossBotQualityGate, BotRegistry

__all__ = ["evaluate_propagation_candidate", "evaluate_pending_candidates",
           "AUTO_THRESHOLD", "REVIEW_THRESHOLD"]


AUTO_THRESHOLD = 0.7
REVIEW_THRESHOLD = 0.4


def _auto_threshold() -> float:
    return float(os.environ.get("CROSS_BOT_AUTO_THRESHOLD", "0.7"))


def _review_threshold() -> float:
    return float(os.environ.get("CROSS_BOT_REVIEW_THRESHOLD", "0.4"))


async def _get_template_bot_count(template: str, db_cfg=None) -> int:
    sm = get_sessionmaker(db_cfg)
    async with sm() as session:
        return len((await session.execute(
            select(BotRegistry).where(BotRegistry.template == template)
        )).scalars().all())


def _stability(template: str) -> float:
    return 0.95  # placeholder; Phase 3 wires template-history stability


async def evaluate_propagation_candidate(candidate: CrossBotKBEntry, db_cfg=None) -> dict:
    total = max(await _get_template_bot_count(candidate.template, db_cfg), 1)
    breakdown = {
        "source_conf": (candidate.confidence or 0.0) * 0.5,
        "volume_weight": min((candidate.source_bot_appointments or 0) / 1000, 1.0) * 0.2,
        "agreement": (candidate.unique_bots or 0) / total * 0.2,
        "template_stability": _stability(candidate.template) * 0.1,
    }
    combined = sum(breakdown.values())
    if combined >= _auto_threshold():
        status = "auto_propagate"
    elif combined >= _review_threshold():
        status = "review"
    else:
        status = "failed"
    return {"status": status, "confidence": combined,
            "breakdown": breakdown, "template": candidate.template}


async def evaluate_pending_candidates(db_cfg) -> list[dict]:
    sm = get_sessionmaker(db_cfg)
    results = []
    async with sm() as session:
        pending = (await session.execute(
            select(CrossBotKBEntry).where(CrossBotKBEntry.quality_gate_status.is_(None))
        )).scalars().all()
        for cand in pending:
            res = await evaluate_propagation_candidate(cand, db_cfg)
            cand.quality_gate_status = res["status"]
            cand.confidence = res["confidence"]
            cand.confidence_breakdown = res["breakdown"]
            session.add(CrossBotQualityGate(
                template=cand.template, question_hash=cand.question_hash,
                candidate_id=cand.id, confidence=res["confidence"],
                confidence_breakdown=res["breakdown"], gate_status=res["status"],
                auto_threshold=_auto_threshold(), review_threshold=_review_threshold(),
            ))
            results.append(res)
        await session.commit()
    return results
