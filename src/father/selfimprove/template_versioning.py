"""Helper functions for cross-bot template compatibility checks."""

from __future__ import annotations

import re

__all__ = ["template_family", "is_compatible"]

_SEP_RE = re.compile(r"[\s\-_]+")


def template_family(template: str) -> str:
    """Normalize a template identifier to its canonical family slug."""
    return _SEP_RE.sub("", template or "").lower()


def is_compatible(candidate_version: str | None, target_version: str | None) -> bool:
    """Return True if the candidate template version may propagate to target.

    None indicates 'unknown' which we treat as compatible (lenient).
    """
    if candidate_version is None or target_version is None:
        return True
    return template_family(candidate_version) == template_family(target_version)
