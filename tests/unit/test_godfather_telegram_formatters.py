from __future__ import annotations

from src.godfather.telegram.formatters import (
    format_template_detail,
    format_templates,
)


def test_format_templates_shows_display_name_with_id():
    items = [
        {
            "name": "frizer",
            "display_name": "Frizer",
            "services_count": 3,
            "schedule_days": 6,
        }
    ]
    out = format_templates(items)
    assert "*Frizer* (frizer)" in out


def test_format_templates_dedup_when_display_equals_id():
    items = [
        {
            "name": "frizer",
            "display_name": "frizer",
            "services_count": 3,
            "schedule_days": 6,
        }
    ]
    out = format_templates(items)
    assert "*frizer*" in out
    assert "(frizer)" not in out


def test_format_templates_fallback_without_display_name():
    items = [{"name": "frizer", "services_count": 3, "schedule_days": 6}]
    out = format_templates(items)
    assert "*frizer*" in out


def test_detail_prefers_bot_name():
    data = {"bot": {"template": "frizer", "name": "Frizer"}}
    assert "*Frizer*" in format_template_detail(data)


def test_detail_falls_back_to_id_not_nepoznat():
    data = {"bot": {"template": "frizer"}}
    out = format_template_detail(data)
    assert "*frizer*" in out
    assert "Nepoznat" not in out


def test_detail_last_resort_nepoznat():
    assert "Nepoznat" in format_template_detail({"bot": {}})


class TestFormatDashboard:
    async def test_returns_formatted_string_with_all_stats(self):
        from src.godfather.telegram.formatters import format_dashboard

        data = {
            "total_fathers": 5,
            "active_fathers": 3,
            "silent_fathers": 1,
            "total_child_bots": 47,
            "total_appointments": 1234,
            "total_revenue": 2847500.0,
            "pending_features": 8,
            "last_report_time": "pre 2h",
            "last_report_father": "Father-1",
        }
        result = format_dashboard(data)
        assert "GODFATHER DASHBOARD" in result
        assert "5" in result
        assert "47" in result


class TestFormatFathersList:
    async def test_returns_formatted_fathers(self):
        from src.godfather.telegram.formatters import format_fathers_list

        fathers = [
            {
                "father_id": "Father-1",
                "status": "active",
                "is_active": True,
                "child_bot_count": 12,
                "last_report_at": "pre 2h",
            },
        ]
        result = format_fathers_list(fathers, page=1, total_pages=2)
        assert "Father-1" in result
        assert "strana 1/2" in result


class TestFormatSilentAlert:
    async def test_returns_alert_message(self):
        from src.godfather.telegram.formatters import format_silent_alert

        fathers = [{"father_id": "Father-3", "last_report_at": "pre 26h"}]
        result = format_silent_alert(fathers)
        assert "SILENT" in result or "silent" in result
        assert "Father-3" in result


class TestFormatFeatureRequestAlert:
    async def test_returns_alert_message(self):
        from src.godfather.telegram.formatters import format_feature_request_alert

        feature = {
            "id": 1,
            "father_id": "Father-1",
            "request_type": "feature",
            "description": "Dodaj online placanje",
        }
        result = format_feature_request_alert(feature)
        assert "Father-1" in result
        assert "Dodaj online placanje" in result


def test_format_templates_escapes_markdown_in_display_name():
    items = [
        {
            "name": "frizer",
            "display_name": "Frizer_kod *vrata`",
            "services_count": 3,
            "schedule_days": 6,
        }
    ]
    out = format_templates(items)
    assert r"Frizer\_kod \*vrata\`" in out
    assert "Frizer_kod *vrata`" not in out.replace("\\_", "_").replace("\\*", "*")


def test_format_template_detail_escapes_name_and_location():
    out = format_template_detail(
        {
            "name": "zub_ar",
            "bot": {
                "location": "Novi_Sad *centar",
                "start_time": "09:00",
                "end_time": "17:00",
                "timezone": "Europe/Belgrade",
                "language": "sr",
                "booking_horizon_days": 30,
                "cancel_deadline_min": 120,
                "services": [],
            },
        }
    )
    assert "*zub\\_ar*" in out
    assert "Novi\\_Sad \\*centar" in out
