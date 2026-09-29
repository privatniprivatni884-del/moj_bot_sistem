"""Exceptions for optimizer operations."""

from __future__ import annotations


class ProposalNotFoundError(ValueError):
    """Proposal does not exist (handler maps to 404)."""


class ProposalNotPendingError(ValueError):
    """Proposal already processed (handler maps to 409)."""


class VariantNotFoundError(ValueError):
    """Variant does not exist (handler maps to 404)."""
