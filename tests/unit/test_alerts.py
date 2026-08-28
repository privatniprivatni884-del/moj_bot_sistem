from src.father.selfimprove.alerts import (
    format_alert_message,
    should_alert,
    should_rollback,
)


def test_should_alert_worsened():
    assert should_alert("worsened", p_value=0.01) is True


def test_should_alert_improved():
    assert should_alert("improved", p_value=0.01) is False


def test_should_alert_no_change():
    assert should_alert("no_change", p_value=0.3) is False


def test_should_rollback_enabled_and_strong():
    assert should_rollback("worsened", p_value=0.005, auto_rollback=True) is True


def test_should_rollback_disabled():
    assert should_rollback("worsened", p_value=0.005, auto_rollback=False) is False


def test_should_rollback_weak_evidence():
    assert should_rollback("worsened", p_value=0.03, auto_rollback=True) is False


def test_format_alert_message():
    msg = format_alert_message(
        decision_id=42,
        metric_type="question_reduction",
        metric_value=-0.35,
        p_value=0.003,
        bot_id="bot_123",
    )
    assert "42" in msg
    assert "bot_123" in msg
