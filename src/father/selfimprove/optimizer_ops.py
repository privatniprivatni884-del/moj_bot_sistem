"""SI-7 self-modification loop: proposals, risk routing, budgets, auto-rollback.

This module re-exports from the optimizer subpackage for backward compatibility.
"""

from __future__ import annotations

from src.father.selfimprove.optimizer.evaluation import (
    apply_low_risk_proposal,
    evaluate_and_gate_variant,
)
from src.father.selfimprove.optimizer.exceptions import (
    ProposalNotFoundError,
    ProposalNotPendingError,
    VariantNotFoundError,
)
from src.father.selfimprove.optimizer.proposals import (
    approve_proposal,
    create_change_proposal,
    force_approve_proposal,
    force_approve_rollback,
    list_pending_proposals,
    reject_proposal,
)
from src.father.selfimprove.optimizer.risk import (
    RISK_BUDGETS,
    budget_available,
    classify_risk,
)
from src.father.selfimprove.optimizer.rollback import (
    auto_rollback,
    auto_rollback_check,
    get_rollback_history,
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
    "ProposalNotFoundError",
    "ProposalNotPendingError",
    "VariantNotFoundError",
]
