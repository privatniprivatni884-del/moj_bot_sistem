from src.crews.father.rules import (
    build_owner_message,
    check_booking_level,
    check_client_rules,
    check_owner_rules,
    evaluate_client_risk,
)


def test_evaluate_client_risk_thresholds():
    assert evaluate_client_risk(3, 0) == ("alert_client", "warning")
    assert evaluate_client_risk(2, 2) == ("suggest_reminder", "warning")
    assert evaluate_client_risk(5, 0) == ("escalate", "critical")
    assert evaluate_client_risk(0, 4) == ("escalate", "critical")
    assert evaluate_client_risk(0, 0) == ("nothing", "info")


def test_check_client_rules_ok():
    result = check_client_rules(
        {"client_name": "Marko", "cancellations": 0, "no_shows": 0}
    )
    assert result == []


def test_check_client_rules_alert():
    result = check_client_rules(
        {"client_name": "Marko", "cancellations": 3, "no_shows": 0}
    )
    assert len(result) == 1
    assert result[0]["action"] == "alert_client"
    assert result[0]["client_name"] == "Marko"


def test_check_owner_rules_complete():
    result = check_owner_rules(
        {"business_name": "Salon", "service_count": 3, "employee_count": 2}
    )
    assert result == []


def test_check_owner_rules_incomplete():
    result = check_owner_rules(
        {"business_name": "", "service_count": 0, "employee_count": 0}
    )
    assert len(result) >= 3


def test_check_booking_level_today_only():
    result = check_booking_level({"today": 0, "tomorrow": 2})
    assert len(result) == 1
    assert result[0]["severity"] == "warning"
    assert "danas" in result[0]["message"].lower()


def test_check_booking_level_both_empty():
    result = check_booking_level({"today": 0, "tomorrow": 0})
    assert len(result) == 2
    assert any("sutra" in r["message"].lower() for r in result)
    assert any(r["severity"] == "info" for r in result)


def test_build_owner_message():
    assert "Salon" in build_owner_message("Salon")
