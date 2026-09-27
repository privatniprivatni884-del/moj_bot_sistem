"""Model eligibility filtering and manual override protection (SI-6/7-v1-4).

Implements eligibility rules for catalog models and protects manually
overridden models from automatic lifecycle changes.
"""
from __future__ import annotations

from decimal import Decimal
from typing import Any

from src.models.father import ModelCatalogRow

__all__ = [
    "is_eligible",
    "check_manual_override",
    "protect_manual_override",
    "DEFAULT_PRICE_LIMIT",
    "DEFAULT_CAPABILITIES",
]

# Default configuration constants
DEFAULT_PRICE_LIMIT = Decimal("0.50")
DEFAULT_CAPABILITIES = {"text_in": True, "text_out": True}


def is_eligible(
    model: "ModelCatalogRow",
    price_limit: Decimal = DEFAULT_PRICE_LIMIT,
    required_capabilities: dict[str, bool] | None = None,
) -> tuple[bool, str | None]:
    """Check if a catalog model is eligible for promotion.

    Eligibility criteria (spec §5.2):
    - Price: prompt + completion <= price_limit per 1K tokens
    - Capabilities: text in/out by default; tools/vision opt-in
    - No fixed per-request price required (A18)

    Args:
        model: ModelCatalogRow from f_model_catalog
        price_limit: Maximum allowed cost per 1K prompt+completion tokens
        required_capabilities: Optional dict of capability requirements

    Returns:
        (eligible: bool, reason: str | None)
    """
    # Price filter: worst case (prompt + completion) per 1K
    prompt_price = model.pricing_prompt or Decimal("0")
    completion_price = model.pricing_completion or Decimal("0")
    total_price = prompt_price + completion_price

    if total_price > price_limit:
        return False, f"price_exceeds_limit: {total_price} > {price_limit}"

    # Capability filter: text in/out default, tools/vision opt-in
    caps = required_capabilities or DEFAULT_CAPABILITIES

    if caps.get("text_in", True) and "text" not in model.modalities:
        return False, "missing_text_input"
    if caps.get("text_out", True) and "text" not in model.modalities:
        return False, "missing_text_output"

    # Tools/vision are opt-in - reject if not explicitly allowed
    if not caps.get("tools", False) and "tools" in model.modalities:
        return False, "tools_not_opted_in"
    if not caps.get("vision", False) and ("image" in model.modalities or "video" in model.modalities):
        return False, "vision_not_opted_in"

    # Price of zero is allowed (A30)
    # Negative or unparsable prices already rejected at sync time

    return True, None


def check_manual_override(model: "ModelCatalogRow") -> tuple[bool, str | None]:
    """Check if model has active manual override protection.

    Manual override (spec §5.3, A17):
    - Model is protected if manual_override=True AND manual_override_* fields set
    - Protected models cannot have lifecycle_state changed by sync
    - Override service writes is_active + all 4 manual_override_* fields atomically

    Args:
        model: ModelCatalogRow from f_model_catalog or f_model_registry

    Returns:
        (is_protected: bool, reason: str | None)
    """
    if not model.manual_override:
        return False, None

    # Check all 4 override fields are set (A17)
    if not model.manual_override_reason:
        return False, "missing_override_reason"
    if not model.manual_override_actor:
        return False, "missing_override_actor"
    if model.manual_override_at is None:
        return False, "missing_override_timestamp"

    # Cannot reactivate failed/deprecated routes (A17)
    if model.lifecycle_state in ("failed", "deprecated") and model.is_active:
        return True, "cannot_reactivate_failed_deprecated"

    return True, "manual_override_active"


def protect_manual_override(model: "ModelCatalogRow") -> tuple[bool, str | None]:
    """Enforce manual override protection during sync/reconciliation.

    Called during catalog sync to prevent automatic state changes
    on manually overridden models.

    Args:
        model: ModelCatalogRow from f_model_catalog or f_model_registry

    Returns:
        (should_skip: bool, reason: str | None)
    """
    protected, reason = check_manual_override(model)
    if protected:
        return True, reason or "manual_override_protection"
    return False, None


def get_eligibility_config(
    price_limit: Decimal = DEFAULT_PRICE_LIMIT,
    text_in: bool = True,
    text_out: bool = True,
    tools: bool = False,
    vision: bool = False,
) -> dict[str, Any]:
    """Build eligibility configuration dict for config storage."""
    return {
        "price_limit_per_1k": str(price_limit),
        "capabilities": {
            "text_in": text_in,
            "text_out": text_out,
            "tools": tools,
            "vision": vision,
        },
    }
