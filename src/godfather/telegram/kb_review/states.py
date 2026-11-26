"""FSM states for KB review flows.

Note: Current implementation uses context.user_data for edit flow state
instead of aiogram FSM. This module is kept for future FSM migration
and API compatibility.
"""

from __future__ import annotations

# Placeholder for future FSM states
# Current edit flow uses context.user_data["kb_edit_id"]

class KBReviewStates:
    """FSM states for KB review (not currently used)."""
    EDIT_WAITING = "kb_review_edit_waiting"


# Export for compatibility
KB_EDIT_STATE = "kb_edit_id"
