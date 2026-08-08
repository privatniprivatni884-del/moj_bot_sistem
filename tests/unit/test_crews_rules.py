from src.crews.father.rules import (
    build_daily_items,
    build_monthly_proposals,
    build_owner_message,
    build_weekly_trends,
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


def test_build_daily_items_healthy():
    items, critical = build_daily_items(
        {"total_bots": 1, "total_appointments": 5, "total_insights": 0,
         "total_escalations": 0, "silent_bots": 0}
    )
    assert critical == []
    assert len(items) >= 1
    assert "total_bots" in items[0]["message"] or "izveštaj" in items[0]["message"]


def test_build_daily_items_silent_bot_critical():
    items, critical = build_daily_items(
        {"total_bots": 2, "total_appointments": 0, "total_insights": 0,
         "total_escalations": 0, "silent_bots": 1}
    )
    assert len(critical) >= 1
    assert critical[0]["severity"] == "critical"


def test_build_weekly_trends_growth_and_decline():
    cur = {"total_appointments": 30}
    prev = {"total_appointments": 20}
    items, critical = build_weekly_trends(cur, prev)
    assert any("rast" in it["message"] for it in items)

    cur2 = {"total_appointments": 10}
    prev2 = {"total_appointments": 20}
    items2, critical2 = build_weekly_trends(cur2, prev2)
    assert len(critical2) >= 1


def test_build_monthly_proposals_empty_feature_requests():
    stats = {"month": "2026-08", "total_bots": 1, "total_appointments": 100,
             "total_revenue": 0.0, "new_clients": 5, "returning_clients": 3}
    items, critical = build_monthly_proposals(stats)
    assert isinstance(items, list)
    assert isinstance(critical, list)


def test_build_monthly_proposals_negative_revenue_critical():
    stats = {"month": "2026-08", "total_bots": 1, "total_appointments": 100,
             "total_revenue": -100.0, "new_clients": 5, "returning_clients": 3}
    items, critical = build_monthly_proposals(stats)
    assert len(critical) >= 1
    assert critical[0]["severity"] == "critical"


def test_build_weekly_trends_no_previous_data():
    items, critical = build_weekly_trends(
        {"total_appointments": 10}, {"total_appointments": 0}
    )
    assert items == []
    assert critical == []
