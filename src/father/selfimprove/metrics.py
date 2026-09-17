"""Aggregation functions for outcome measurements (facade)."""

from __future__ import annotations

from src.father.selfimprove.metrics_costs import get_cost_overview as get_cost_overview
from src.father.selfimprove.metrics_costs import get_cost_summary as get_cost_summary
from src.father.selfimprove.metrics_experiment import (
    get_bandit_allocation_history as get_bandit_allocation_history,
)
from src.father.selfimprove.metrics_experiment import (
    get_cross_template_results as get_cross_template_results,
)
from src.father.selfimprove.metrics_experiment import (
    get_experiment_context as get_experiment_context,
)
from src.father.selfimprove.metrics_experiment import (
    get_guardrail_events as get_guardrail_events,
)
from src.father.selfimprove.metrics_experiment import (
    get_sequential_test_history as get_sequential_test_history,
)
from src.father.selfimprove.metrics_outcomes import (
    format_outcome_summary as format_outcome_summary,
)
from src.father.selfimprove.metrics_outcomes import (
    get_outcome_measurements as get_outcome_measurements,
)
from src.father.selfimprove.metrics_outcomes import (
    get_outcomes_by_gap_type as get_outcomes_by_gap_type,
)
from src.father.selfimprove.metrics_outcomes import (
    get_outcomes_summary as get_outcomes_summary,
)
from src.father.selfimprove.metrics_outcomes import (
    get_outcomes_trending as get_outcomes_trending,
)
from src.father.selfimprove.metrics_outcomes import (
    get_recent_outcomes as get_recent_outcomes,
)

__all__ = [
    "get_outcomes_summary",
    "get_outcomes_by_gap_type",
    "get_recent_outcomes",
    "format_outcome_summary",
    "get_outcomes_trending",
    "get_outcome_measurements",
    "get_cost_overview",
    "get_cost_summary",
    "get_experiment_context",
    "get_bandit_allocation_history",
    "get_sequential_test_history",
    "get_guardrail_events",
    "get_cross_template_results",
]
