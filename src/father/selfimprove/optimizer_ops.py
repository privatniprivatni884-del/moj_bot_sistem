"""SI-7 self-modification loop: proposals, risk routing, budgets."""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import func, select

import src.database as database
from src.father.selfimprove.optimizer_config import get_optimizer_config
from src.father.selfimprove.prompt_versioning import create_prompt_version  # noqa: F401
from src.models.father import OptimizerChangeProposal

__all__ = [
    "classify_risk", "create_change_proposal", "RISK_BUDGETS",
    "budget_available", "apply_low_risk_proposal", "list_pending_proposals",
    "approve_proposal",
]

RISK_BUDGETS = {"low": 3, "medium": 1, "high": 1}

_CHANGE_TYPE_RISK = {
    "prompt_tweak": "low",
    "few_shot": "low",
    "heuristic_threshold": "medium",
    "prompt_structure": "high",
    "model_config": "high",
    "code_change": "high",
}


def classify_risk(change_type: str) -> str:
    return _CHANGE_TYPE_RISK.get(change_type, "high")


async def create_change_proposal(db_cfg, data: dict):
    sm = database.get_sessionmaker(db_cfg)
    risk = classify_risk(data["change_type"])
    async with sm() as session:
        obj = OptimizerChangeProposal(
            risk_level=risk,
            change_type=data["change_type"],
            target=data["target"],
            current_value=data.get("current_value"),
            proposed_value=data["proposed_value"],
            reasoning=data.get("reasoning"),
            expected_impact=data.get("expected_impact"),
            confidence=data.get("confidence"),
            status="pending",
            parent_version_id=data.get("parent_version_id"),
            created_by=data.get("created_by", "llm_analyst"),
        )
        session.add(obj)
        await session.commit()
        await session.refresh(obj)
        return obj


async def budget_available(db_cfg, risk_level: str, day: date | None = None) -> bool:
    day = day or date.today()
    limit = (await get_optimizer_config(db_cfg, "change_budget", default=RISK_BUDGETS))
    if isinstance(limit, dict):
        limit = limit.get(risk_level, RISK_BUDGETS[risk_level])
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
        count = await session.scalar(
            select(func.count()).select_from(OptimizerChangeProposal).where(
                OptimizerChangeProposal.created_at >= start,
                OptimizerChangeProposal.risk_level == risk_level,
            )
        )
    return (count or 0) < int(limit)


async def list_pending_proposals(db_cfg):
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (
            await session.execute(
                select(OptimizerChangeProposal).where(
                    OptimizerChangeProposal.status == "pending"
                )
            )
        ).scalars().all()
    return rows


async def apply_low_risk_proposal(db_cfg, proposal_id: int) -> dict:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        p = await session.get(OptimizerChangeProposal, proposal_id)
        if p is None:
            raise ValueError(f"proposal {proposal_id} not found")
        if p.risk_level != "low":
            raise ValueError("only low-risk proposals may auto-apply")
        p.status = "applied"
        await session.commit()
        return {"ok": True, "proposal_id": p.id, "target": p.target}


async def approve_proposal(db_cfg, proposal_id: int, reviewed_by: str = "human") -> dict:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        p = await session.get(OptimizerChangeProposal, proposal_id)
        if p is None:
            raise ValueError(f"proposal {proposal_id} not found")
        p.status = "approved"
        p.reviewed_by = reviewed_by
        p.reviewed_at = datetime.now(timezone.utc)
        await session.commit()
    return {"ok": True, "proposal_id": p.id}
