"""Weighted voting for conflicting cross-bot answers."""

from __future__ import annotations

import math
import os

__all__ = ["resolve_answers", "_weight"]


def _threshold() -> float:
    return float(os.environ.get("CROSS_BOT_CONFLICT_THRESHOLD", "0.6"))


def _weight(appointments: int) -> float:
    """Sublinear weight scaling by appointment volume."""
    return math.log(1 + max(0, appointments or 0))


def resolve_answers(answers: list[dict]) -> dict:
    """Resolve conflicting answers by weighted voting.

    Each item: {"answer": str, "appointments": int}.

    Returns {"resolution": "auto"|"pending", "answer": str|None, "weights": {answer: float}}
    """
    if not answers:
        return {"resolution": "pending", "answer": None, "weights": {}}
    grouped: dict[str, float] = {}
    for a in answers:
        grouped[a["answer"]] = grouped.get(a["answer"], 0.0) + _weight(a.get("appointments", 0))

    total = sum(grouped.values())
    if total <= 0:
        return {"resolution": "pending", "answer": None, "weights": grouped}

    top = max(grouped.items(), key=lambda kv: kv[1])
    res = {"resolution": "pending", "answer": None, "weights": grouped}
    if top[1] / total > _threshold():
        res["resolution"] = "auto"
        res["answer"] = top[0]
    return res
