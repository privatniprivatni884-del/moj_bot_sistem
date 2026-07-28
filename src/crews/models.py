from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class MentorInsight(BaseModel):
    action: Literal["ask_owner", "alert", "escalate", "nothing"]
    message: str
    target: str = "owner"
    severity: str = "info"


class ClientInsight(BaseModel):
    action: Literal["suggest_reminder", "alert_client", "escalate", "nothing"]
    message: str
    client_name: str
    severity: str = "info"


class StrategistDecision(BaseModel):
    decision: Literal["approved", "rejected", "need_human"]
    summary: str
    analysis: str
    solution: str
    alternatives: list[str]
    risks: list[str]
    impact: str
    cost_estimate: str


class EscalationRequest(BaseModel):
    source_bot_id: str
    reason: str
    severity: Literal["critical", "warning", "info"]
    details: dict = Field(default_factory=dict)
    status: str = "pending"


class WeeklyReview(BaseModel):
    week_start: str
    total_decisions: int = 0
    approved: int = 0
    vetoed: int = 0
    summary: str = ""
    concerns: list[str] = Field(default_factory=list)
