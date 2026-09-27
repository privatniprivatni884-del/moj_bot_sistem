"""Optimizer operations subpackage."""

from __future__ import annotations

from .evaluation import apply_low_risk_proposal, evaluate_and_gate_variant
from .exceptions import (
    ProposalNotFoundError,
    ProposalNotPendingError,
    VariantNotFoundError,
)
from .proposals import (
    approve_proposal,
    create_change_proposal,
    force_approve_proposal,
    force_approve_rollback,
    list_pending_proposals,
    reject_proposal,
)
from .risk import RISK_BUDGETS, budget_available, classify_risk
from .rollback import auto_rollback, auto_rollback_check, get_rollback_history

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
