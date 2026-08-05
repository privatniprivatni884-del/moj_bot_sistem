from __future__ import annotations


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
