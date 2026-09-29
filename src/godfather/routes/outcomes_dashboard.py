"""Outcomes dashboard web handlers.

This module re-exports from the outcomes_dashboard subpackage for backward compatibility.
"""

from __future__ import annotations

from src.godfather.routes.outcomes_dashboard import (
    handle_conclude_experiment,
    handle_create_experiment,
    handle_export,
    handle_outcomes_bandit,
    handle_outcomes_cost,
    handle_outcomes_cross_template,
    handle_outcomes_experiments,
    handle_outcomes_guardrails,
    handle_outcomes_kb_review,
    handle_outcomes_overview,
    handle_outcomes_sequential,
    handle_outcomes_sse,
    handle_outcomes_trending,
    handle_pause_experiment,
    handle_start_experiment,
    outcome_routes,
)

__all__ = [
    "handle_outcomes_overview",
    "handle_outcomes_trending",
    "handle_outcomes_cost",
    "handle_outcomes_experiments",
    "handle_outcomes_bandit",
    "handle_outcomes_sequential",
    "handle_outcomes_guardrails",
    "handle_outcomes_cross_template",
    "handle_outcomes_kb_review",
    "outcome_routes",
    "handle_create_experiment",
    "handle_start_experiment",
    "handle_pause_experiment",
    "handle_conclude_experiment",
    "handle_export",
    "handle_outcomes_sse",
]
