from __future__ import annotations

"""Shared dependencies for child handlers package.

This module avoids circular imports by providing a single source
for shared imports used across commands, callbacks, and services.
"""

from src.services.guidance import resolve_role

__all__ = ["resolve_role"]
