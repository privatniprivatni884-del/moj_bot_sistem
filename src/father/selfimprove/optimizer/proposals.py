"""Proposal CRUD operations for optimizer."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

import src.database as database
from src.father.selfimprove.optimizer.exceptions import (
    ProposalNotFoundError,
    ProposalNotPendingError,
)
from src.models.father import (
    OptimizerChangeProposal,
)

__all__ = [
    "create_change_proposal",
    "list_pending_proposals",
    "approve_proposal",
    "reject_proposal",
    "force_approve_proposal",
    "force_approve_rollback",
]


async def create_change_proposal(db_cfg, data: dict):
    sm = database.get_sessionmaker(db_cfg)
    from src.father.selfimprove.optimizer.risk import classify_risk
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


async def list_pending_proposals(db_cfg):
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (
            await session.execute(
                select(OptimizerChangeProposal).where(OptimizerChangeProposal.status == "pending")
            )
        ).scalars().all()
        return [
            {
                "id": p.id,
                "risk_level": p.risk_level,
                "change_type": p.change_type,
                "target": p.target,
                "current_value": p.current_value,
                "proposed_value": p.proposed_value,
                "reasoning": p.reasoning,
                "expected_impact": p.expected_impact,
                "confidence": p.confidence,
                "created_by": p.created_by,
                "created_at": p.created_at.isoformat() if p.created_at else None,
            }
            for p in rows
        ]


async def _get_proposal_or_raise(sm, proposal_id: int) -> OptimizerChangeProposal:
    obj = await sm.get(OptimizerChangeProposal, proposal_id)
    if obj is None:
        raise ProposalNotFoundError(f"Proposal {proposal_id} not found")
    if obj.status != "pending":
        raise ProposalNotPendingError(f"Proposal {proposal_id} is not pending")
    return obj


async def approve_proposal(db_cfg, proposal_id: int, reviewed_by: str = "human"):
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        obj = await _get_proposal_or_raise(session, proposal_id)
        obj.status = "approved"
        obj.reviewed_by = reviewed_by
        obj.reviewed_at = datetime.now(timezone.utc)
        await session.commit()
    return {"status": "approved", "id": proposal_id}


async def reject_proposal(db_cfg, proposal_id: int, reason: str, reviewed_by: str = "human"):
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        obj = await _get_proposal_or_raise(session, proposal_id)
        obj.status = "rejected"
        obj.reviewed_by = reviewed_by
        obj.reviewed_at = datetime.now(timezone.utc)
        obj.rejection_reason = reason
        await session.commit()
    return {"status": "rejected", "id": proposal_id}


async def force_approve_proposal(db_cfg, proposal_id: int, reviewed_by: str = "human"):
    """Force-approve a proposal bypassing risk budget (admin only)."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        obj = await session.get(OptimizerChangeProposal, proposal_id)
        if obj is None:
            raise ProposalNotFoundError(f"Proposal {proposal_id} not found")
        obj.status = "approved"
        obj.reviewed_by = reviewed_by
        obj.reviewed_at = datetime.now(timezone.utc)
        await session.commit()
    return {"status": "approved", "id": proposal_id, "forced": True}


async def force_approve_rollback(db_cfg, proposal_id: int, reviewed_by: str = "human"):
    """Force-approve rollback of a previously approved proposal (admin only)."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        obj = await session.get(OptimizerChangeProposal, proposal_id)
        if obj is None:
            raise ProposalNotFoundError(f"Proposal {proposal_id} not found")
        if obj.status != "approved":
            raise ProposalNotPendingError(f"Proposal {proposal_id} is not approved")
        obj.status = "rolled_back"
        obj.reviewed_by = reviewed_by
        obj.reviewed_at = datetime.now(timezone.utc)
        await session.commit()
    return {"status": "rolled_back", "id": proposal_id, "forced": True}
