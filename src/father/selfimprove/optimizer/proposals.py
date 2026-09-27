"""Proposal CRUD operations for optimizer."""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import select

import src.database as database
from src.father.selfimprove.optimizer.exceptions import (
    ProposalNotFoundError,
    ProposalNotPendingError,
    VariantNotFoundError,
)
from src.models.father import (
    ExperimentEvent,
    ExperimentVariant,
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


async def reject_proposal(
    db_cfg,
    proposal_id: int,
    reviewed_by: str = "human",
    reason: str | None = None,
):
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        obj = await _get_proposal_or_raise(session, proposal_id)
        obj.status = "rejected"
        obj.reviewed_by = reviewed_by
        obj.reviewed_at = datetime.now(timezone.utc)
        if reason:
            if obj.reasoning:
                obj.reasoning = f"{obj.reasoning}\nRejection reason: {reason}"
            else:
                obj.reasoning = f"Rejection reason: {reason}"
        await session.commit()
    return {"ok": True, "proposal_id": obj.id, "status": "rejected"}


async def force_approve_proposal(
    db_cfg,
    proposal_id: int,
    *,
    reviewed_by: str,
    reason: str | None = None,
    custom_quality_score: float | None = None,
    custom_latency_ms: float | None = None,
) -> dict:
    """Force-approve a proposal, bypassing the eval gate (v1-20).

    Raises:
        ProposalNotFoundError: proposal does not exist
        ProposalNotPendingError: proposal already processed
    """
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        p = await session.get(OptimizerChangeProposal, proposal_id)
        if p is None:
            raise ProposalNotFoundError(f"Proposal {proposal_id} not found")
        if p.status != "pending":
            raise ProposalNotPendingError(
                f"proposal {proposal_id} not pending (current status: {p.status})"
            )

        p.status = "approved"
        p.reviewed_by = reviewed_by
        p.reviewed_at = datetime.now(timezone.utc)

        variant = None
        variant_id = None
        if p.parent_version_id:
            result = await session.execute(
                select(ExperimentVariant).where(
                    ExperimentVariant.config["prompt_version_id"].astext
                    == str(p.parent_version_id)
                )
            )
            variant = result.scalars().first()

        if variant:
            previous_weight = variant.weight
            variant.weight = 1.0
            variant_id = variant.id
            session.add(
                ExperimentEvent(
                    experiment_id=variant.experiment_id,
                    variant_id=variant.id,
                    event_type="force_approve",
                    payload={
                        "proposal_id": proposal_id,
                        "reviewed_by": reviewed_by,
                        "reason": reason,
                        "custom_quality_score": custom_quality_score,
                        "custom_latency_ms": custom_latency_ms,
                        "bypassed_gate": True,
                        "golden_set": p.golden_set,
                        "previous_weight": previous_weight,
                    },
                )
            )

        await session.commit()

    return {
        "ok": True,
        "proposal_id": proposal_id,
        "variant_id": variant_id,
        "status": "approved",
        "override": {
            "bypassed_gate": True,
            "custom_quality_score": custom_quality_score,
            "custom_latency_ms": custom_latency_ms,
        },
    }


async def force_approve_rollback(
    db_cfg,
    variant_id: int,
    *,
    reviewed_by: str,
    reason: str | None = None,
) -> dict:
    """Deactivate a forced variant (v1-20): sets weight=0 and audits.

    Raises:
        VariantNotFoundError: variant does not exist
    """
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        variant = await session.get(ExperimentVariant, variant_id)
        if not variant:
            raise VariantNotFoundError(f"Variant {variant_id} not found")

        previous_weight = variant.weight
        variant.weight = 0.0

        session.add(
            ExperimentEvent(
                experiment_id=variant.experiment_id,
                variant_id=variant_id,
                event_type="force_approve_rollback",
                payload={
                    "reviewed_by": reviewed_by,
                    "reason": reason,
                    "previous_weight": previous_weight,
                },
            )
        )

        await session.commit()

    return {"ok": True, "variant_id": variant_id, "weight": variant.weight}
