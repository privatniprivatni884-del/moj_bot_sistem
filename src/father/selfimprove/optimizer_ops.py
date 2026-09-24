"""SI-7 self-modification loop: proposals, risk routing, budgets, auto-rollback."""

from __future__ import annotations

import time
from datetime import date, datetime, timezone
from typing import Any

import sqlalchemy as sa
from sqlalchemy import func, select

import src.database as database
from src.father.observability import metrics
from src.father.selfimprove.bandit_state import get_all_bandit_states
from src.father.selfimprove.eval_gate import evaluate_variant
from src.father.selfimprove.optimizer_config import get_optimizer_config
from src.father.selfimprove.prompt_versioning import create_prompt_version  # noqa: F401
from src.models.father import (
    EvaluationHistory,
    Experiment,
    ExperimentEvent,
    ExperimentVariant,
    OptimizerChangeProposal,
    PromptVersion,
)

__all__ = [
    "classify_risk",
    "create_change_proposal",
    "RISK_BUDGETS",
    "budget_available",
    "apply_low_risk_proposal",
    "list_pending_proposals",
    "approve_proposal",
    "reject_proposal",
    "get_rollback_history",
    "auto_rollback_check",
    "auto_rollback",
    "evaluate_and_gate_variant",
    "force_approve_proposal",
    "force_approve_rollback",
]


class ProposalNotFoundError(ValueError):
    """Proposal does not exist (handler maps to 404)."""


class ProposalNotPendingError(ValueError):
    """Proposal already processed (handler maps to 409)."""


class VariantNotFoundError(ValueError):
    """Variant does not exist (handler maps to 404)."""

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
    limit = await get_optimizer_config(db_cfg, "change_budget", default=RISK_BUDGETS)
    if isinstance(limit, dict):
        limit = limit.get(risk_level, RISK_BUDGETS[risk_level])
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc)
        count = await session.scalar(
            select(func.count())
            .select_from(OptimizerChangeProposal)
            .where(
                OptimizerChangeProposal.created_at >= start,
                OptimizerChangeProposal.risk_level == risk_level,
            )
        )
    return (count or 0) < int(limit)


async def list_pending_proposals(db_cfg):
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        rows = (
            (
                await session.execute(
                    select(OptimizerChangeProposal).where(
                        OptimizerChangeProposal.status == "pending"
                    )
                )
            )
            .scalars()
            .all()
        )
    return rows


async def _persist_evaluation_history(
    db_cfg,
    experiment_id: int,
    variant_id: int,
    golden_set_name: str,
    golden_set_version: str,
    result: dict,
    passed: bool,
    evaluated_by: str = "auto",
) -> None:
    """Persist evaluation history for audit trail."""
    from src.config import DatabaseConfig

    cfg = DatabaseConfig(host="", port=1, user="", password="", database="", db_schema="father")
    sm = database.get_sessionmaker(cfg)
    async with sm() as session:
        session.add(
            EvaluationHistory(
                experiment_id=experiment_id,
                variant_id=variant_id,
                golden_set_name=golden_set_name,
                golden_set_version=golden_set_version,
                result=result,
                passed=passed,
                evaluated_by=evaluated_by,
            )
        )
        await session.commit()


async def evaluate_and_gate_variant(db_cfg, variant_id: int, golden_set_name: str) -> dict:
    """Evaluate a variant against a golden set and gate deployment based on results.

    Args:
        db_cfg: Database configuration
        variant_id: ExperimentVariant ID to evaluate
        golden_set_name: Name of the golden set fixture

    Returns:
        Dict with passed (bool), result (dict), action (str: "accepted", "rejected", "error")
    """
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        variant = await session.get(ExperimentVariant, variant_id)
        if not variant:
            return {"passed": False, "error": f"Variant {variant_id} not found", "action": "error"}

        # Prepare variant config from variant.config
        variant_config = variant.config or {}

        try:
            result = await evaluate_variant(
                variant_id=variant_id,
                golden_set_name=golden_set_name,
                variant_config=variant_config,
                db_cfg=db_cfg,
            )
        except FileNotFoundError as e:
            return {"passed": False, "error": str(e), "action": "error"}
        except Exception as e:
            return {"passed": False, "error": f"Evaluation failed: {e}", "action": "error"}

    # Persist evaluation history for audit trail
    try:
        exp_id = variant.experiment_id
        # Get golden_set version from metadata (default to 1.0.0)
        golden_set_version = "1.0.0"
        # TODO: In future, fetch from golden_set_metadata table
        await _persist_evaluation_history(
            db_cfg,
            exp_id,
            variant_id,
            golden_set_name,
            golden_set_version,
            result,
            result.get("passed", False),
        )
    except Exception as e:
        # Don't fail the evaluation if history persistence fails
        import logging

        logging.warning(f"Failed to persist evaluation history: {e}")

    if result.get("passed"):
        # Weight stays at 1.0 (or current value)
        return {"passed": True, "result": result, "action": "accepted"}
    else:
        # Gate failed: set variant weight to 0
        async with sm() as session:
            variant = await session.get(ExperimentVariant, variant_id)
            if variant:
                variant.weight = 0.0
                await session.commit()
        return {"passed": False, "result": result, "action": "rejected"}


async def apply_low_risk_proposal(db_cfg, proposal_id: int) -> dict:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        p = await session.get(OptimizerChangeProposal, proposal_id)
        if p is None:
            raise ValueError(f"proposal {proposal_id} not found")
        if p.risk_level != "low":
            raise ValueError("only low-risk proposals may auto-apply")

        p.status = "applied"
        p.reviewed_by = "system"
        p.reviewed_at = datetime.now(timezone.utc)
        await session.commit()
        return {"ok": True, "proposal_id": proposal_id}

        rows = (
            (
                await session.execute(
                    select(OptimizerChangeProposal).where(
                        OptimizerChangeProposal.status == "pending"
                    )
                )
            )
            .scalars()
            .all()
        )
    return rows


async def approve_proposal(db_cfg, proposal_id: int, reviewed_by: str = "human") -> dict:
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        p = await session.get(OptimizerChangeProposal, proposal_id)
        if p is None:
            raise ValueError(f"proposal {proposal_id} not found")
        p.status = "approved"
        p.reviewed_by = reviewed_by
        p.reviewed_at = datetime.now(timezone.utc)
        if p.golden_set and p.parent_version_id:
            # Find variant that uses this prompt_version_id
            from sqlalchemy import select

            result = await session.execute(
                select(ExperimentVariant).where(
                    ExperimentVariant.config["prompt_version_id"].astext == str(p.parent_version_id)
                )
            )
            variant = result.scalars().first()
            if variant:
                gate_result = await evaluate_and_gate_variant(db_cfg, variant.id, p.golden_set)
                if not gate_result["passed"]:
                    # Variant weight already set to 0 in evaluate_and_gate_variant
                    # Optionally update proposal status
                    p.status = "rejected"
                    await session.commit()

    return {"ok": True, "proposal_id": p.id}


async def auto_rollback_check(db_cfg: Any) -> dict:
    """Hourly cron: rollback variants with reward < baseline - N*sigma.

    Args:
        db_cfg: Database configuration

    Returns:
        Dict with rollback results: rolled_back, skipped_insufficient_pulls, skipped_disabled, details
    """
    _start = time.perf_counter()
    enabled = await get_optimizer_config(db_cfg, "auto_rollback.enabled", default=True)
    if not enabled:
        return {"skipped_disabled": True, "rolled_back": 0, "details": []}

    min_pulls = await get_optimizer_config(db_cfg, "auto_rollback.min_pulls", default=20)
    sigma_multiplier = await get_optimizer_config(
        db_cfg, "auto_rollback.sigma_multiplier", default=2.0
    )

    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        experiments = (
            (await session.execute(select(Experiment).where(Experiment.status == "running")))
            .scalars()
            .all()
        )

    rolled_back_count = 0
    skipped_insufficient = 0
    skipped_disabled = 0
    details = []

    for exp in experiments:
        if not exp.bandit_enabled:
            skipped_disabled += 1
            details.append({"experiment_id": exp.id, "reason": "bandit disabled"})
            continue

        states = await get_all_bandit_states(db_cfg, exp.id)
        if len(states) < 2:
            continue  # Need at least control + 1 variant

        # Calculate rewards per variant (rewards / pulls)
        variant_rewards = {}
        for state in states:
            if state.pulls and state.pulls > 0:
                variant_rewards[state.variant_id] = state.rewards / state.pulls

        if not variant_rewards:
            continue

        # Find baseline: control variant reward OR max reward
        baseline_reward = None
        for state in states:
            variant = await session.get(ExperimentVariant, state.variant_id)
            if variant and variant.is_control:
                baseline_reward = variant_rewards.get(state.variant_id, 0.0)
                break

        if baseline_reward is None:
            # No control variant found, use max reward as baseline
            baseline_reward = max(variant_rewards.values())

        # Calculate sigma (std dev of rewards)
        rewards_list = list(variant_rewards.values())
        sigma = 0.1
        if len(rewards_list) >= 2:
            import statistics

            try:
                sigma = statistics.stdev(rewards_list)
            except statistics.StatisticsError:
                sigma = 0.1

        threshold = baseline_reward - (sigma_multiplier * sigma)

        # Check each variant
        for state in states:
            variant = await session.get(ExperimentVariant, state.variant_id)
            if not variant:
                continue

            reward = variant_rewards.get(state.variant_id, 0.0)
            pulls = state.pulls or 0

            if pulls < min_pulls:
                skipped_insufficient += 1
                details.append(
                    {
                        "variant_id": state.variant_id,
                        "experiment_id": exp.id,
                        "reason": f"insufficient pulls ({pulls} < {min_pulls})",
                        "reward": reward,
                        "threshold": threshold,
                    }
                )
                continue

            if reward < threshold:
                # Trigger rollback
                await auto_rollback(
                    db_cfg,
                    state.variant_id,
                    f"reward {reward:.3f} < baseline {baseline_reward:.3f} - {sigma_multiplier}σ ({threshold:.3f})",
                )
                rolled_back_count += 1
                details.append(
                    {
                        "variant_id": state.variant_id,
                        "experiment_id": exp.id,
                        "reason": f"reward < baseline - {sigma_multiplier}σ",
                        "reward": reward,
                        "baseline": baseline_reward,
                        "threshold": threshold,
                        "sigma": sigma,
                    }
                )

    if metrics.metric_enabled():
        metrics.eval_gate_duration.labels(
            variant_id="auto_rollback", gate_type="rollback_check"
        ).observe(time.perf_counter() - _start)

    return {
        "rolled_back": rolled_back_count,
        "skipped_insufficient_pulls": skipped_insufficient,
        "skipped_disabled": skipped_disabled,
        "details": details,
    }


async def auto_rollback(db_cfg: Any, variant_id: int, reason: str) -> dict:
    """Rollback a variant by deactivating its PromptVersion and setting weight=0.

    Args:
        db_cfg: Database configuration
        variant_id: ExperimentVariant ID to rollback
        reason: Reason for rollback

    Returns:
        Dict with rollback result
    """
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        # Get the variant
        variant = await session.get(ExperimentVariant, variant_id)
        if not variant:
            raise ValueError(f"Variant {variant_id} not found")

        # Find associated PromptVersion via config
        prompt_version_id = variant.config.get("prompt_version_id") if variant.config else None
        prompt_version = None
        parent_version = None

        if prompt_version_id:
            prompt_version = await session.get(PromptVersion, prompt_version_id)
            if prompt_version and prompt_version.parent_version_id:
                parent_version = await session.get(PromptVersion, prompt_version.parent_version_id)

        # Deactivate current prompt version
        if prompt_version:
            prompt_version.is_active = False

        # Activate parent version
        if parent_version:
            parent_version.is_active = True

        # Set variant weight to 0 (pause bandit allocation)
        variant.weight = 0.0

        # Log ExperimentEvent
        event = ExperimentEvent(
            experiment_id=variant.experiment_id,
            variant_id=variant_id,
            event_type="auto_rollback",
            payload={
                "reason": reason,
                "prompt_version_id": prompt_version_id,
                "parent_version_id": prompt_version.parent_version_id if prompt_version else None,
                "previous_weight": 1.0,
            },
        )
        session.add(event)

        await session.commit()

    return {
        "rolled_back": True,
        "variant_id": variant_id,
        "experiment_id": variant.experiment_id,
        "reason": reason,
    }


async def reject_proposal(
    db_cfg,
    proposal_id: int,
    reviewed_by: str = "human",
    reason: str | None = None,
) -> dict:
    """Reject a proposal (symmetric to approve_proposal).

    Args:
        db_cfg: Database configuration
        proposal_id: Proposal ID to reject
        reviewed_by: Who rejected it
        reason: Optional rejection reason (written to reasoning column)

    Returns:
        Dict with ok, proposal_id, status
    """
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        p = await session.get(OptimizerChangeProposal, proposal_id)
        if p is None:
            raise ValueError(f"proposal {proposal_id} not found")
        p.status = "rejected"
        p.reviewed_by = reviewed_by
        p.reviewed_at = datetime.now(timezone.utc)
        if reason:
            # Append to existing reasoning or set if empty
            if p.reasoning:
                p.reasoning = f"{p.reasoning}\nRejection reason: {reason}"
            else:
                p.reasoning = f"Rejection reason: {reason}"
        await session.commit()
    return {"ok": True, "proposal_id": p.id, "status": "rejected"}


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

    Sets the proposal to approved, and if a variant is found via
    ``parent_version_id``, activates it (weight=1.0) and writes an
    ``ExperimentEvent`` audit record with the override details.

    Args:
        db_cfg: Database configuration
        proposal_id: OptimizerChangeProposal ID
        reviewed_by: Who approved the override
        reason: Why the override was made
        custom_quality_score: Optional forced quality score (0-1)
        custom_latency_ms: Optional forced latency (ms)

    Returns:
        Dict with ok, proposal_id, variant_id (None if no variant),
        status, and override details.

    Raises:
        ProposalNotFoundError: proposal does not exist
        ProposalNotPendingError: proposal already processed
    """
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        p = await session.get(OptimizerChangeProposal, proposal_id)
        if p is None:
            raise ProposalNotFoundError(f"proposal {proposal_id} not found")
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
            variant.weight = 1.0
            variant_id = variant.id
            event = ExperimentEvent(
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
                    "previous_weight": variant.weight,
                },
            )
            session.add(event)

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

    Args:
        db_cfg: Database configuration
        variant_id: ExperimentVariant ID to deactivate
        reviewed_by: Who initiated the rollback
        reason: Why the override was rolled back

    Returns:
        Dict with ok, variant_id, weight.

    Raises:
        VariantNotFoundError: variant does not exist
    """
    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        variant = await session.get(ExperimentVariant, variant_id)
        if not variant:
            raise VariantNotFoundError(f"Variant {variant_id} not found")

        variant.weight = 0.0

        event = ExperimentEvent(
            experiment_id=variant.experiment_id,
            variant_id=variant_id,
            event_type="force_approve_rollback",
            payload={
                "reviewed_by": reviewed_by,
                "reason": reason,
                "previous_weight": 1.0,
            },
        )
        session.add(event)

        await session.commit()

    return {"ok": True, "variant_id": variant_id, "weight": variant.weight}


async def get_rollback_history(
    db_cfg,
    page: int = 1,
    limit: int = 20,
    experiment_id: int | None = None,
    from_date: datetime | None = None,
) -> dict:
    """Get paginated rollback history from two sources:
    1. Manual rollbacks: OptimizerChangeProposal with status='rejected'
    2. Auto rollbacks: ExperimentEvent with event_type='auto_rollback'

    Args:
        db_cfg: Database configuration
        page: Page number (1-indexed)
        limit: Items per page
        experiment_id: Optional experiment ID filter
        from_date: Optional from date filter (ISO format datetime)

    Returns:
        Dict with items, page, limit, total
    """
    from sqlalchemy import select, union_all

    sm = database.get_sessionmaker(db_cfg)
    async with sm() as session:
        # Source 1: Manual rollbacks (rejected proposals)
        manual_query = select(
            OptimizerChangeProposal.id.label("id"),
            sa.literal("manual").label("type"),
            OptimizerChangeProposal.id.label("proposal_id"),
            sa.cast(None, sa.Integer).label("variant_id"),
            sa.cast(OptimizerChangeProposal.target, sa.String).label("target"),
            OptimizerChangeProposal.reasoning.label("reason"),
            OptimizerChangeProposal.reviewed_at.label("rolled_back_at"),
            OptimizerChangeProposal.reviewed_by.label("rolled_back_by"),
        ).where(OptimizerChangeProposal.status == "rejected")

        # Source 2: Auto rollbacks (ExperimentEvent)
        auto_query = select(
            ExperimentEvent.id.label("id"),
            sa.literal("auto").label("type"),
            sa.cast(None, sa.Integer).label("proposal_id"),
            ExperimentEvent.variant_id.label("variant_id"),
            sa.cast(None, sa.String).label("target"),
            ExperimentEvent.payload["reason"].astext.label("reason"),
            ExperimentEvent.created_at.label("rolled_back_at"),
            sa.literal("auto_rollback_cron").label("rolled_back_by"),
        ).where(
            ExperimentEvent.event_type.in_(("auto_rollback", "force_approve_rollback"))
        )

        # Apply filters
        if experiment_id is not None:
            # For manual: parse experiment_id from target field "experiment:N:variant:M"
            manual_query = manual_query.where(
                OptimizerChangeProposal.target.like(f"experiment:{experiment_id}:%")
            )
            # For auto: direct experiment_id column
            auto_query = auto_query.where(ExperimentEvent.experiment_id == experiment_id)

        if from_date is not None:
            manual_query = manual_query.where(OptimizerChangeProposal.reviewed_at >= from_date)
            auto_query = auto_query.where(ExperimentEvent.created_at >= from_date)

        # Combine and order by timestamp DESC
        combined = union_all(manual_query, auto_query).order_by(sa.desc("rolled_back_at"))

        # Count total before pagination
        total_result = await session.execute(
            select(func.count()).select_from(combined.subquery())
        )
        total = total_result.scalar() or 0

        # Apply pagination
        offset = (page - 1) * limit
        paginated = combined.offset(offset).limit(limit)
        result = await session.execute(paginated)
        rows = result.all()

        items = []
        for row in rows:
            item = {
                "id": row.id,
                "type": row.type,
                "proposal_id": row.proposal_id,
                "variant_id": row.variant_id,
                "target": row.target,
                "reason": row.reason,
                "rolled_back_at": row.rolled_back_at.isoformat() if row.rolled_back_at else None,
                "rolled_back_by": row.rolled_back_by,
            }
            # Add experiment_id parsed from target for manual, or direct for auto
            if row.type == "manual" and row.target:
                try:
                    parts = row.target.split(":")
                    if len(parts) >= 2 and parts[0] == "experiment":
                        item["experiment_id"] = int(parts[1])
                except (ValueError, IndexError):
                    pass
            elif row.type == "auto":
                # For auto rollbacks, we need to get experiment_id from the variant
                # This would require a join; for now leave as None
                pass
            items.append(item)

        return {
            "items": items,
            "page": page,
            "limit": limit,
            "total": total,
        }
