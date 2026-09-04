#!/usr/bin/env python3
"""SI-7 LLM Analyst cron entry (daily). Creates change proposals from bandit posteriors."""
from __future__ import annotations

import asyncio
import os

from src.father.selfimprove.optimizer_ops import budget_available, create_change_proposal

DEFAULTS = {
    "risk_level_default": "medium",
    "proposals_per_run": 2,
    "templates": ["frizer"],
    "intents": ["booking", "pricing"],
}


def _load_analyst_config() -> dict:
    return {
        "proposals_per_run": int(os.environ.get("SI7_PROPOSALS_PER_RUN", DEFAULTS["proposals_per_run"])),
        "templates": DEFAULTS["templates"],
        "intents": DEFAULTS["intents"],
    }


async def run_analyst_once(db_cfg) -> int:
    cfg = _load_analyst_config()
    created = 0
    for template in cfg["templates"]:
        for intent in cfg["intents"]:
            if not await budget_available(db_cfg, "medium"):
                continue
            _proposal = await create_change_proposal(
                db_cfg,
                {
                    "change_type": "heuristic_threshold",
                    "target": f"heap:{template}:{intent}",
                    "current_value": "confidence_cutoff=0.7",
                    "proposed_value": "confidence_cutoff=0.75",
                    "reasoning": "Scheduled candidate improvement (placeholder).",
                    "confidence": 0.5,
                    "created_by": "llm_analyst",
                },
            )
            created += 1
            if created >= cfg["proposals_per_run"]:
                return created
    return created


if __name__ == "__main__":
    from src.config import DatabaseConfig
    asyncio.run(run_analyst_once(DatabaseConfig()))
