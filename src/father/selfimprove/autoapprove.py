"""Auto-approve of complete, validated, low-risk gap proposals.

Only proposals whose details are fully extracted from the client's question
(no LLM fabrication), whose fields validate, and that pass all safety
guardrails are auto-applied. schedule_override is NEVER auto-applied.
"""

from __future__ import annotations

__all__ = [
    "ELIGIBLE_GAP_TYPES",
    "is_eligible_gap_type",
    "is_complete",
    "is_valid",
]

ELIGIBLE_GAP_TYPES = frozenset({"service", "location", "kb_answer"})


def is_eligible_gap_type(details: dict) -> bool:
    return details.get("gap_type") in ELIGIBLE_GAP_TYPES


def _as_int(value) -> int | None:
    try:
        number = int(float(value))
        return number if number > 0 else None
    except (TypeError, ValueError):
        return None


def is_complete(details: dict) -> bool:
    gap_type = details.get("gap_type")
    if gap_type == "service":
        return bool(
            details.get("name")
            and details.get("price") not in (None, "")
            and details.get("duration_minutes") not in (None, "")
        )
    if gap_type == "location":
        return bool(details.get("address"))
    if gap_type == "kb_answer":
        return bool(details.get("question") and details.get("answer"))
    return False


def is_valid(details: dict) -> bool:
    gap_type = details.get("gap_type")
    if gap_type == "service":
        return _as_int(details.get("price")) is not None and _as_int(details.get("duration_minutes")) is not None
    return True
