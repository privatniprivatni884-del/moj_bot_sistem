from __future__ import annotations

import pytest

from src.crews.models import (
    ClientInsight,
    EscalationRequest,
    MentorInsight,
    StrategistDecision,
    WeeklyReview,
)


class TestMentorInsight:
    def test_default_severity(self):
        insight = MentorInsight(action="ask_owner", message="Test")
        assert insight.severity == "info"
        assert insight.target == "owner"

    def test_escalate_action(self):
        insight = MentorInsight(action="escalate", message="Problem")
        assert insight.action == "escalate"

    def test_invalid_action_raises(self):
        with pytest.raises(ValueError):
            MentorInsight(action="invalid", message="x")  # type: ignore[arg-type]


class TestClientInsight:
    def test_requires_client_name(self):
        insight = ClientInsight(
            action="suggest_reminder",
            message="Podsetnik",
            client_name="Marko",
        )
        assert insight.client_name == "Marko"

    def test_default_severity(self):
        insight = ClientInsight(
            action="nothing",
            message="OK",
            client_name="Pera",
        )
        assert insight.severity == "info"


class TestStrategistDecision:
    def test_approved_default(self):
        d = StrategistDecision(
            decision="approved",
            summary="OK",
            analysis="Sve u redu",
            solution="Nista",
            alternatives=[],
            risks=[],
            impact="Mali",
            cost_estimate="0",
        )
        assert d.decision == "approved"

    def test_need_human(self):
        d = StrategistDecision(
            decision="need_human",
            summary="Treba provera",
            analysis="Nejasno",
            solution="Pitaj coveka",
            alternatives=[],
            risks=["Nepoznat rizik"],
            impact="Veliki",
            cost_estimate="?",
        )
        assert d.decision == "need_human"


class TestEscalationRequest:
    def test_escalation_has_source(self):
        req = EscalationRequest(
            source_bot_id="test-bot",
            reason="3 bota traze group_booking",
            severity="warning",
        )
        assert req.source_bot_id == "test-bot"
        assert req.severity == "warning"

    def test_escalation_default_status(self):
        req = EscalationRequest(
            source_bot_id="bot-1",
            reason="Anomalija",
            severity="critical",
        )
        assert req.status == "pending"


class TestWeeklyReview:
    def test_defaults(self):
        r = WeeklyReview(
            week_start="2026-07-28",
            total_decisions=10,
            approved=8,
            vetoed=2,
            summary="OK",
            concerns=[],
        )
        assert r.approved == 8
        assert r.vetoed == 2
