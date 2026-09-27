"""Evaluation and gating for optimizer variants."""

from __future__ import annotations

import src.database as database
from src.father.selfimprove.eval_gate import evaluate_variant
from src.models.father import EvaluationHistory

__all__ = [
    "evaluate_and_gate_variant",
    "apply_low_risk_proposal",
]


async def _persist_evaluation_history(
    db_cfg, variant_id: int, golden_set_name: str, result: dict
) -> None:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        session.add(
            EvaluationHistory(
                variant_id=variant_id,
                golden_set_name=golden_set_name,
                score=result.get("score"),
                passed=result.get("passed"),
                details=result.get("details"),
            )
        )
        await session.commit()


async def evaluate_and_gate_variant(db_cfg, variant_id: int, golden_set_name: str) -> dict:
    result = await evaluate_variant(
        variant_id=variant_id,
        golden_set_name=golden_set_name,
        db_cfg=db_cfg,
    )
    await _persist_evaluation_history(db_cfg, variant_id, golden_set_name, result)
    return result


async def apply_low_risk_proposal(db_cfg, proposal_id: int) -> dict:
    """Apply a low-risk proposal automatically after evaluation passes."""
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        from src.father.selfimprove.optimizer.proposals import _get_proposal_or_raise
        obj = await _get_proposal_or_raise(session, proposal_id)
        if obj.risk_level != "low":
            raise ValueError(f"Proposal {proposal_id} is not low risk")
        # For low-risk prompt tweaks, create a new prompt version
        from src.father.selfimprove.prompt_versioning import create_prompt_version
        version = await create_prompt_version(
            db_cfg,
            template=obj.target,
            content=obj.proposed_value,
            parent_version_id=obj.parent_version_id,
            change_type=obj.change_type,
            change_reason=obj.reasoning,
        )
        obj.status = "applied"
        obj.applied_version_id = version.id
        await session.commit()
    return {"status": "applied", "version_id": version.id}
