from __future__ import annotations

import pytest

from src.profile_loader import apply_template_to_config, merge_template_additive


def _make_template(**overrides) -> dict:
    data = {
        "bot": {
            "template": "frizer",
            "timezone": "Europe/Belgrade",
            "language": "sr",
            "cancel_deadline_min": 120,
            "booking_horizon_days": 14,
            "services": [
                {"name": "Šišanje", "duration_minutes": 30, "price": 15.0},
                {"name": "Brada", "duration_minutes": 15, "price": 10.0},
            ],
            "schedule": [
                {"day_of_week": 1, "start_time": "09:00", "end_time": "17:00"},
                {"day_of_week": 2, "start_time": "09:00", "end_time": "17:00"},
            ],
        }
    }
    data["bot"].update(overrides)
    return data


class TestApplyTemplateToConfig:
    def test_copies_services_whole(self):
        cfg = apply_template_to_config(_make_template(), {})
        expected = _make_template()["bot"]["services"]
        assert cfg["bot"]["services"] == expected

    def test_copies_schedule_whole(self):
        cfg = apply_template_to_config(_make_template(), {})
        expected = _make_template()["bot"]["schedule"]
        assert cfg["bot"]["schedule"] == expected

    def test_fills_scalar_settings(self):
        cfg = apply_template_to_config(_make_template(), {})
        bot = cfg["bot"]
        assert bot["timezone"] == "Europe/Belgrade"
        assert bot["language"] == "sr"
        assert bot["cancel_deadline_min"] == 120
        assert bot["booking_horizon_days"] == 14

    def test_never_overwrites_token_and_owner(self):
        template = _make_template(
            owner_id=999,
            token_encrypted="stolen",
        )
        cfg = {"bot": {"token_encrypted": "enc", "owner_id": 42}}
        cfg = apply_template_to_config(template, cfg)
        assert cfg["bot"]["token_encrypted"] == "enc"
        assert cfg["bot"]["owner_id"] == 42

    def test_caller_values_take_precedence(self):
        cfg = {"bot": {"timezone": "Europe/Paris"}}
        cfg = apply_template_to_config(_make_template(), cfg)
        assert cfg["bot"]["timezone"] == "Europe/Paris"
        assert cfg["bot"]["cancel_deadline_min"] == 120

    def test_maps_locations_list_to_dict(self):
        template = _make_template(
            locations=[{"name": "Salon", "address": "Knez Mihailova 5"}]
        )
        cfg = apply_template_to_config(template, {})
        assert cfg["bot"]["locations"] == {
            "Salon": {"name": "Salon", "address": "Knez Mihailova 5"}
        }

    def test_location_without_name_raises(self):
        template = _make_template(locations=[{"address": "Nekuda"}])
        with pytest.raises(ValueError):
            apply_template_to_config(template, {})

    def test_raises_without_bot_section(self):
        with pytest.raises(ValueError):
            apply_template_to_config({"other": 1}, {})

    def test_raises_without_services(self):
        with pytest.raises(ValueError):
            apply_template_to_config({"bot": {"schedule": []}}, {})

    def test_raises_without_schedule(self):
        with pytest.raises(ValueError):
            apply_template_to_config({"bot": {"services": []}}, {})

    def test_returns_same_cfg_dict(self):
        cfg = {}
        result = apply_template_to_config(_make_template(), cfg)
        assert result is cfg


class TestMergeTemplateAdditive:
    def test_adds_missing_services_keeps_existing(self):
        cfg = {
            "bot": {
                "services": [{"name": "Šišanje", "duration_minutes": 30, "price": 15.0}],
                "schedule": [],
            }
        }
        result = merge_template_additive(_make_template(), cfg)
        names = [s["name"] for s in result["bot"]["services"]]
        assert names == ["Šišanje", "Brada"]
        assert result["bot"]["services"][0]["duration_minutes"] == 30

    def test_adds_missing_schedule_keeps_existing(self):
        cfg = {
            "bot": {
                "services": [],
                "schedule": [
                    {"day_of_week": 1, "start_time": "09:00", "end_time": "17:00"}
                ],
            }
        }
        result = merge_template_additive(_make_template(), cfg)
        days = [(s["day_of_week"], s["start_time"]) for s in result["bot"]["schedule"]]
        assert days == [(1, "09:00"), (2, "09:00")]

    def test_merges_locations_by_name(self):
        cfg = {"bot": {"locations": {"Salon": {"name": "Salon", "address": "A"}}}}
        template = _make_template(
            locations=[
                {"name": "Salon", "address": "A"},
                {"name": "Salon 2", "address": "B"},
            ]
        )
        result = merge_template_additive(template, cfg)
        assert list(result["bot"]["locations"].keys()) == ["Salon", "Salon 2"]

    def test_fills_scalars_only_when_unset(self):
        cfg = {"bot": {"timezone": "Europe/Paris", "services": [], "schedule": []}}
        result = merge_template_additive(_make_template(), cfg)
        assert result["bot"]["timezone"] == "Europe/Paris"
        assert result["bot"]["cancel_deadline_min"] == 120

    def test_does_not_touch_token_and_owner(self):
        template = _make_template(owner_id=999, token_encrypted="x")
        cfg = {"bot": {"token_encrypted": "enc", "owner_id": 42, "services": [], "schedule": []}}
        result = merge_template_additive(template, cfg)
        assert result["bot"]["token_encrypted"] == "enc"
        assert result["bot"]["owner_id"] == 42

    def test_raises_without_bot_section(self):
        with pytest.raises(ValueError):
            merge_template_additive({"x": 1}, {})

    def test_raises_on_bad_location(self):
        template = _make_template(locations=[{"address": "NoName"}])
        with pytest.raises(ValueError):
            merge_template_additive(template, {"bot": {"services": [], "schedule": []}})
