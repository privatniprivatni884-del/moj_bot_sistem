from __future__ import annotations

"""Common imports for handlers package to avoid circular imports.

This module provides the original resolve_role function from guidance.
Tests should patch src.services.guidance.resolve_role directly.
"""

from src.services.guidance import resolve_role

__all__ = ["resolve_role"]