from __future__ import annotations

from unittest.mock import MagicMock

from src.father.routes.abtest_api import _experiment_dict


def test_experiment_dict_serializes_cross_template_fields():
    exp = MagicMock()
    exp.id = 1
    exp.name = "ct-test"
    exp.description = ""
    exp.status = "running"
    exp.variant_type = "ab"
    exp.traffic_allocation = {}
    exp.holdout_percentage = 0.05
    exp.ramp_config = None
    exp.guardrail_config = None
    exp.sequential_config = None
    exp.winner_variant_id = None
    exp.concluded_at = None
    exp.cross_template_enabled = True
    exp.source_template = "tpl_a"
    exp.target_templates = ["tpl_b"]
    exp.bridge_strategy = "auto"
    exp.propagation_mode = "canary"
    exp.pause_reason = None
    exp.cohort_enabled = False  # ensure we don't break existing fields

    d = _experiment_dict(exp)
    assert d["cross_template_enabled"] is True
    assert d["source_template"] == "tpl_a"
    assert d["target_templates"] == ["tpl_b"]
    assert d["bridge_strategy"] == "auto"
    assert d["propagation_mode"] == "canary"
    assert d["pause_reason"] is None
