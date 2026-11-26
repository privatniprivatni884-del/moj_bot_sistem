from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any


@dataclass
class PromoState:
    """State container for promotion creation wizard."""
    title: str = ""
    start_date: date | None = None
    end_date: date | None = None
    discount_type: str = ""
    discount_value: float = 0.0
    service_ids: list[int] = field(default_factory=list)

    def clear(self) -> None:
        """Reset all fields to defaults."""
        self.title = ""
        self.start_date = None
        self.end_date = None
        self.discount_type = ""
        self.discount_value = 0.0
        self.service_ids.clear()

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for user_data storage."""
        return {
            "title": self.title,
            "start_date": self.start_date,
            "end_date": self.end_date,
            "discount_type": self.discount_type,
            "discount_value": self.discount_value,
            "service_ids": self.service_ids,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> PromoState:
        """Create PromoState from dictionary."""
        state = cls()
        state.title = data.get("title", "")
        state.start_date = data.get("start_date")
        state.end_date = data.get("end_date")
        state.discount_type = data.get("discount_type", "")
        state.discount_value = data.get("discount_value", 0.0)
        state.service_ids = data.get("service_ids", [])
        return state


def get_promo_state(context: Any) -> dict:
    """Get or create promo state dict in user_data."""
    if not context.user_data:
        return {}
    return context.user_data.setdefault("promo", {})


def clear_promo_state(context: Any) -> None:
    """Clear promo state from user_data."""
    if context.user_data:
        context.user_data.pop("promo", None)
