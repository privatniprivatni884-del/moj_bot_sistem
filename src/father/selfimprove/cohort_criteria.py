"""Cohort criteria evaluation for SI-5 v2-3."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models.child import Appointment, Owner

INTENT_CATEGORIES = ["price", "location", "schedule", "service", "other", "booking", "cancellation", "info"]


async def _build_user_profile(user_id: int, session: AsyncSession) -> dict:
    """Build user profile for criteria evaluation."""
    # Get owner info
    owner = await session.get(Owner, user_id)
    if not owner:
        return {
            "intent": "other",
            "template": "default",
            "tenure_days": 0,
            "value_tier": 0,
            "min_appointments": 0,
            "geo": "RS",
        }

    # Calculate tenure (days since first appointment or registration)
    tenure_days = 0
    if owner.created_at:
        tenure_days = (datetime.now() - owner.created_at.replace(tzinfo=None)).days

    # Count appointments
    appt_count = (await session.execute(
        select(func.count()).select_from(Appointment).where(Appointment.owner_id == user_id)
    )).scalar_one() or 0

    # Get most recent intent from AiDecision or fallback
    template = "default"
    # Could query AiDecision for most recent intent

    return {
        "intent": "price",  # default, could be enhanced
        "template": template,
        "tenure_days": tenure_days,
        "value_tier": 100,  # placeholder
        "min_appointments": appt_count,
        "geo": "RS",
    }


def _matches_criteria(profile: dict, criteria: dict) -> bool:
    """Check if user profile matches cohort criteria."""
    if not criteria:
        return True

    # Intent matching
    if "intent" in criteria:
        if isinstance(criteria["intent"], list):
            if profile.get("intent") not in criteria["intent"]:
                return False
        elif profile.get("intent") != criteria["intent"]:
            return False

    # Template matching
    if "template" in criteria:
        templates = criteria["template"] if isinstance(criteria["template"], list) else [criteria["template"]]
        if profile.get("template") not in templates:
            return False

    # Tenure days range
    if "tenure_days_min" in criteria:
        if profile.get("tenure_days", 0) < criteria["tenure_days_min"]:
            return False
    if "tenure_days_max" in criteria:
        if profile.get("tenure_days", 0) > criteria["tenure_days_max"]:
            return False

    # Value tier range
    if "value_tier_min" in criteria:
        if profile.get("value_tier", 0) < criteria["value_tier_min"]:
            return False
    if "value_tier_max" in criteria:
        if profile.get("value_tier", 0) > criteria["value_tier_max"]:
            return False

    # Min appointments
    if "min_appointments" in criteria:
        if profile.get("min_appointments", 0) < criteria["min_appointments"]:
            return False

    # Geo
    if "geo" in criteria:
        geos = criteria["geo"] if isinstance(criteria["geo"], list) else [criteria["geo"]]
        if profile.get("geo", "RS") not in geos:
            return False

    return True


async def evaluate_reeval_trigger(user_id: int, trigger: dict, session: AsyncSession) -> bool:
    """Evaluate if re-evaluation trigger condition is met."""
    if not trigger:
        return False

    profile = await _build_user_profile(user_id, session)

    # Tenure threshold
    if "tenure_days" in trigger:
        if profile.get("tenure_days", 0) >= trigger["tenure_days"]:
            return True

    # Value tier threshold
    if "value_tier" in trigger:
        if profile.get("value_tier", 0) >= trigger["value_tier"]:
            return True

    # Min appointments
    if "min_appointments" in trigger:
        if profile.get("min_appointments", 0) >= trigger["min_appointments"]:
            return True

    return False


__all__ = ["_matches_criteria", "_build_user_profile", "evaluate_reeval_trigger"]
