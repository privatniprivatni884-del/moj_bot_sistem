"""Tests for power analysis API endpoints (SI-5 v2-2 Task 2)."""

from __future__ import annotations

import importlib
import json
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import make_mocked_request


def make_request(method: str, path: str, match_info: dict | None = None, app: dict | None = None):
    """Create a mocked request with proper app dict."""
    mock_app = MagicMock()
    mock_app.__app_dict = app or {"db_cfg": MagicMock()}
    mock_app.__getitem__ = lambda self, key: self.__app_dict[key]
    mock_app.__setitem__ = lambda self, key, value: self.__app_dict.__setitem__(key, value)

    request = make_mocked_request(method, path, app=mock_app, match_info=match_info or {})
    return request


def parse_json_response(resp):
    """Parse JSON from web.Response."""
    return json.loads(resp.body.decode())


def reload_abtest_routes():
    """Reload the abtest power routes module to pick up patches."""
    import src.father.routes.abtest_power_api as abtest_routes
    importlib.reload(abtest_routes)
    return abtest_routes


class TestSampleSizeHandler:
    """Tests for POST /api/experiments/sample-size"""

    async def test_sample_size_proportion_basic(self):
        """Basic proportion sample size calculation."""
        with patch("src.father.selfimprove.power_analysis.sample_size_two_proportion", return_value=388):
            routes = reload_abtest_routes()
            request = make_request("POST", "/api/experiments/sample-size")
            request.json = AsyncMock(return_value={
                "outcome_type": "proportion",
                "baseline_rate": 0.50,
                "mde": 0.10,
                "alpha": 0.05,
                "power": 0.80,
            })

            resp = await routes.sample_size_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["outcome_type"] == "proportion"
            assert data["fixed_sample_size_per_group"] == 388
            assert data["sequential_sample_size_per_group"] == 388
            assert data["inflation_factor"] == 1.0

    async def test_sample_size_proportion_with_sequential_pocock(self):
        """Proportion sample size with Pocock sequential design."""
        with patch("src.father.selfimprove.power_analysis.sample_size_two_proportion", return_value=388), \
             patch("src.father.selfimprove.power_analysis.sequential_sample_size", return_value=480):
            routes = reload_abtest_routes()
            request = make_request("POST", "/api/experiments/sample-size")
            request.json = AsyncMock(return_value={
                "outcome_type": "proportion",
                "baseline_rate": 0.50,
                "mde": 0.10,
                "alpha": 0.05,
                "power": 0.80,
                "sequential_method": "pocock",
                "max_looks": 4,
            })

            resp = await routes.sample_size_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["parameters"]["sequential_method"] == "pocock"
            assert data["parameters"]["max_looks"] == 4
            assert data["sequential_sample_size_per_group"] == 480
            assert data["inflation_factor"] > 1.0

    async def test_sample_size_continuous(self):
        """Continuous outcome sample size."""
        with patch("src.father.selfimprove.power_analysis.sample_size_continuous", return_value=64):
            routes = reload_abtest_routes()
            request = make_request("POST", "/api/experiments/sample-size")
            request.json = AsyncMock(return_value={
                "outcome_type": "continuous",
                "baseline_mean": 0.0,
                "mde": 0.5,
                "std_dev": 1.0,
                "alpha": 0.05,
                "power": 0.80,
            })

            resp = await routes.sample_size_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["outcome_type"] == "continuous"
            assert data["fixed_sample_size_per_group"] == 64

    async def test_sample_size_invalid_outcome_type(self):
        routes = reload_abtest_routes()
        request = make_request("POST", "/api/experiments/sample-size")
        request.json = AsyncMock(return_value={
            "outcome_type": "invalid",
        })

        resp = await routes.sample_size_handler(request)
        assert resp.status == 400
        data = parse_json_response(resp)
        assert "outcome_type" in data["error"]

    async def test_sample_size_missing_baseline_mde(self):
        routes = reload_abtest_routes()
        request = make_request("POST", "/api/experiments/sample-size")
        request.json = AsyncMock(return_value={
            "outcome_type": "proportion",
        })

        resp = await routes.sample_size_handler(request)
        assert resp.status == 400

    async def test_sample_size_invalid_baseline_rate(self):
        routes = reload_abtest_routes()
        request = make_request("POST", "/api/experiments/sample-size")
        request.json = AsyncMock(return_value={
            "outcome_type": "proportion",
            "baseline_rate": 1.5,
            "mde": 0.10,
        })

        resp = await routes.sample_size_handler(request)
        assert resp.status == 400

    async def test_sample_size_invalid_mde(self):
        routes = reload_abtest_routes()
        request = make_request("POST", "/api/experiments/sample-size")
        request.json = AsyncMock(return_value={
            "outcome_type": "proportion",
            "baseline_rate": 0.50,
            "mde": 0.0,
        })

        resp = await routes.sample_size_handler(request)
        assert resp.status == 400

    async def test_sample_size_baseline_plus_mde_exceeds_one(self):
        routes = reload_abtest_routes()
        request = make_request("POST", "/api/experiments/sample-size")
        request.json = AsyncMock(return_value={
            "outcome_type": "proportion",
            "baseline_rate": 0.90,
            "mde": 0.20,
        })

        resp = await routes.sample_size_handler(request)
        assert resp.status == 400

    async def test_sample_size_invalid_sequential_method(self):
        routes = reload_abtest_routes()
        request = make_request("POST", "/api/experiments/sample-size")
        request.json = AsyncMock(return_value={
            "outcome_type": "proportion",
            "baseline_rate": 0.50,
            "mde": 0.10,
            "sequential_method": "bogus",
        })

        resp = await routes.sample_size_handler(request)
        assert resp.status == 400


class TestPowerAnalysisHandler:
    """Tests for GET /api/experiments/{id}/power-analysis"""

    async def test_power_analysis_success(self):
        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.name = "test-exp"
        mock_exp.power_config = None

        mock_control = MagicMock()
        mock_control.variant_id = 1
        mock_control.variant_name = "control"
        mock_control.is_control = True
        mock_control.sample_size = 100
        mock_control.question_reduction_rate = 0.50

        mock_treatment = MagicMock()
        mock_treatment.variant_id = 2
        mock_treatment.variant_name = "treatment"
        mock_treatment.is_control = False
        mock_treatment.sample_size = 100
        mock_treatment.question_reduction_rate = 0.60

        mock_results = MagicMock()
        mock_results.variants = [mock_control, mock_treatment]

        with patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=mock_exp)), \
             patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(return_value=mock_results)), \
             patch("src.father.selfimprove.power_analysis.achieved_power_two_proportion", return_value=0.79):
            routes = reload_abtest_routes()
            request = make_request("GET", "/api/experiments/1/power-analysis", {"id": "1"})

            resp = await routes.power_analysis_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["experiment_id"] == 1
            assert data["achieved_power"] == 0.79
            assert data["control"]["variant_name"] == "control"
            assert data["treatment"]["variant_name"] == "treatment"

    async def test_power_analysis_not_found(self):
        with patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=None)):
            routes = reload_abtest_routes()
            request = make_request("GET", "/api/experiments/999/power-analysis", {"id": "999"})

            resp = await routes.power_analysis_handler(request)
            assert resp.status == 404

    async def test_power_analysis_insufficient_data(self):
        mock_exp = MagicMock()
        mock_exp.id = 1

        mock_control = MagicMock()
        mock_control.variant_id = 1
        mock_control.variant_name = "control"
        mock_control.is_control = True
        mock_control.sample_size = 0
        mock_control.question_reduction_rate = None

        mock_treatment = MagicMock()
        mock_treatment.variant_id = 2
        mock_treatment.variant_name = "treatment"
        mock_treatment.is_control = False
        mock_treatment.sample_size = 0
        mock_treatment.question_reduction_rate = None

        mock_results = MagicMock()
        mock_results.variants = [mock_control, mock_treatment]

        with patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=mock_exp)), \
             patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(return_value=mock_results)):
            routes = reload_abtest_routes()
            request = make_request("GET", "/api/experiments/1/power-analysis", {"id": "1"})

            resp = await routes.power_analysis_handler(request)
            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["achieved_power"] is None


class TestExperimentSampleSizeHandler:
    """Tests for GET /api/experiments/{id}/sample-size"""

    async def test_experiment_sample_size_success(self):
        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.power_config = {
            "outcome_type": "proportion",
            "baseline_rate": 0.50,
            "mde": 0.10,
            "alpha": 0.05,
            "power": 0.80,
            "sequential_method": "pocock",
            "max_looks": 4,
        }

        with patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=mock_exp)), \
             patch("src.father.selfimprove.power_analysis.sample_size_two_proportion", return_value=388), \
             patch("src.father.selfimprove.power_analysis.sequential_sample_size", return_value=480):
            routes = reload_abtest_routes()
            request = make_request("GET", "/api/experiments/1/sample-size", {"id": "1"})

            resp = await routes.experiment_sample_size_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["experiment_id"] == 1
            assert data["fixed_sample_size_per_group"] == 388
            assert data["sequential_sample_size_per_group"] == 480
            assert data["inflation_factor"] > 1.0

    async def test_experiment_sample_size_not_found(self):
        with patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=None)):
            routes = reload_abtest_routes()
            request = make_request("GET", "/api/experiments/999/sample-size", {"id": "999"})

            resp = await routes.experiment_sample_size_handler(request)
            assert resp.status == 404

    async def test_experiment_sample_size_no_power_config(self):
        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.power_config = None

        with patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=mock_exp)):
            routes = reload_abtest_routes()
            request = make_request("GET", "/api/experiments/1/sample-size", {"id": "1"})

            resp = await routes.experiment_sample_size_handler(request)
            assert resp.status == 400
            data = parse_json_response(resp)
            assert "power_config" in data["error"]


class TestExperimentDictIncludesPowerConfig:
    """Test that _experiment_dict includes power_config field."""

    def test_experiment_dict_includes_power_config(self):
        from src.father.routes.abtest_api import _experiment_dict

        exp = MagicMock()
        exp.id = 1
        exp.name = "test"
        exp.description = ""
        exp.status = "running"
        exp.variant_type = "ab"
        exp.traffic_allocation = {}
        exp.holdout_percentage = 0.05
        exp.ramp_config = None
        exp.guardrail_config = None
        exp.sequential_config = None
        exp.power_config = {"outcome_type": "proportion", "baseline_rate": 0.5, "mde": 0.1}
        exp.winner_variant_id = None
        exp.concluded_at = None
        exp.cross_template_enabled = False
        exp.source_template = None
        exp.target_templates = None
        exp.bridge_strategy = None
        exp.propagation_mode = None
        exp.pause_reason = None
        exp.bandit_enabled = False
        exp.bandit_type = None
        exp.bandit_config = None
        exp.bandit_reward_type = None
        exp.burn_in_pulls = 10
        exp.exploitation_threshold = 0.95

        d = _experiment_dict(exp)
        assert "power_config" in d
        assert d["power_config"] == {"outcome_type": "proportion", "baseline_rate": 0.5, "mde": 0.1}
