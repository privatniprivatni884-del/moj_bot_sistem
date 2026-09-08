"""Tests for experiment API handlers (SI-5 v2-4)."""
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


def reload_experiment_routes():
    """Reload the experiment routes module to pick up patches."""
    import src.father.routes.experiment as exp_routes
    importlib.reload(exp_routes)
    return exp_routes


class TestStartExperimentHandler:
    async def test_start_experiment_success(self):
        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.status = "draft"
        mock_exp.bandit_enabled = True
        mock_exp.bandit_type = "thompson_binary"
        mock_exp.bandit_config = {"alpha": 1.0, "beta": 1.0}
        mock_exp.bandit_reward_type = "binary"
        mock_exp.cross_template_enabled = False

        with patch("src.father.selfimprove.experiment.start_experiment", new=AsyncMock()), \
             patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=mock_exp)):
            exp_routes = reload_experiment_routes()
            request = make_request("POST", "/api/experiments/1/start", {"exp_id": "1"})

            resp = await exp_routes.start_experiment_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["status"] == "ok"

    async def test_start_experiment_not_found(self):
        async def mock_start_experiment(db_cfg, exp_id):
            raise ValueError(f"Experiment {exp_id} not found")

        with patch("src.father.selfimprove.experiment.start_experiment", new=mock_start_experiment):
            exp_routes = reload_experiment_routes()
            request = make_request("POST", "/api/experiments/999/start", {"exp_id": "999"})

            resp = await exp_routes.start_experiment_handler(request)
            assert resp.status == 400

    async def test_start_experiment_invalid_id(self):
        exp_routes = reload_experiment_routes()
        request = make_request("POST", "/api/experiments/invalid/start", {"exp_id": "invalid"})

        resp = await exp_routes.start_experiment_handler(request)
        assert resp.status == 400


class TestPauseExperimentHandler:
    async def test_pause_experiment_success(self):
        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.status = "running"
        mock_exp.bandit_enabled = True

        with patch("src.father.selfimprove.experiment.pause_experiment", new=AsyncMock()), \
             patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=mock_exp)):
            exp_routes = reload_experiment_routes()
            request = make_request("POST", "/api/experiments/1/pause", {"exp_id": "1"})

            resp = await exp_routes.pause_experiment_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["status"] == "ok"

    async def test_pause_experiment_not_found(self):
        async def mock_pause_experiment(db_cfg, exp_id):
            raise ValueError(f"Experiment {exp_id} not found")

        with patch("src.father.selfimprove.experiment.pause_experiment", new=mock_pause_experiment):
            exp_routes = reload_experiment_routes()
            request = make_request("POST", "/api/experiments/999/pause", {"exp_id": "999"})

            resp = await exp_routes.pause_experiment_handler(request)
            assert resp.status == 400


class TestResumeExperimentHandler:
    async def test_resume_experiment_success(self):
        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.status = "paused"
        mock_exp.bandit_enabled = True

        with patch("src.father.selfimprove.experiment.resume_experiment", new=AsyncMock()), \
             patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=mock_exp)):
            exp_routes = reload_experiment_routes()
            request = make_request("POST", "/api/experiments/1/resume", {"exp_id": "1"})

            resp = await exp_routes.resume_experiment_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["status"] == "ok"

    async def test_resume_experiment_not_paused(self):
        async def mock_resume_experiment(db_cfg, exp_id):
            raise ValueError(f"Experiment {exp_id} is not paused")

        with patch("src.father.selfimprove.experiment.resume_experiment", new=mock_resume_experiment):
            exp_routes = reload_experiment_routes()
            request = make_request("POST", "/api/experiments/1/resume", {"exp_id": "1"})

            resp = await exp_routes.resume_experiment_handler(request)
            assert resp.status == 400


class TestConcludeExperimentHandler:
    async def test_conclude_experiment_success(self):
        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.status = "running"
        mock_exp.bandit_enabled = True

        with patch("src.father.selfimprove.experiment.conclude_experiment", new=AsyncMock()), \
             patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=mock_exp)):
            exp_routes = reload_experiment_routes()
            request = make_request("POST", "/api/experiments/1/conclude", {"exp_id": "1"})
            request.json = AsyncMock(return_value={"winner_variant_id": 1})

            resp = await exp_routes.conclude_experiment_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["status"] == "ok"

    async def test_conclude_experiment_missing_winner(self):
        exp_routes = reload_experiment_routes()
        request = make_request("POST", "/api/experiments/1/conclude", {"exp_id": "1"})
        request.json = AsyncMock(return_value={})

        resp = await exp_routes.conclude_experiment_handler(request)
        assert resp.status == 400


class TestGetExperimentHandler:
    async def test_get_experiment_success(self):
        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.name = "test-exp"
        mock_exp.template = "frizer"
        mock_exp.variant_type = "ab"
        mock_exp.status = "running"
        mock_exp.bandit_enabled = True
        mock_exp.bandit_type = "thompson_binary"
        mock_exp.bandit_config = {"alpha": 1.0, "beta": 1.0}
        mock_exp.bandit_reward_type = "binary"

        with patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=mock_exp)):
            exp_routes = reload_experiment_routes()
            request = make_request("GET", "/api/experiments/1", {"exp_id": "1"})

            resp = await exp_routes.get_experiment_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["status"] == "ok"
            assert data["experiment"]["id"] == 1
            assert data["experiment"]["name"] == "test-exp"

    async def test_get_experiment_not_found(self):
        with patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=None)):
            exp_routes = reload_experiment_routes()
            request = make_request("GET", "/api/experiments/999", {"exp_id": "999"})

            resp = await exp_routes.get_experiment_handler(request)
            assert resp.status == 404


class TestListExperimentsHandler:
    async def test_list_experiments(self):
        mock_exp1 = MagicMock()
        mock_exp1.id = 1
        mock_exp1.name = "exp1"
        mock_exp1.template = "frizer"
        mock_exp1.variant_type = "ab"
        mock_exp1.status = "running"
        mock_exp1.bandit_enabled = True
        mock_exp1.bandit_type = "thompson_binary"

        mock_exp2 = MagicMock()
        mock_exp2.id = 2
        mock_exp2.name = "exp2"
        mock_exp2.template = "frizer"
        mock_exp2.variant_type = "ab"
        mock_exp2.status = "draft"
        mock_exp2.bandit_enabled = False
        mock_exp2.bandit_type = None

        with patch("src.father.selfimprove.experiment.list_experiments", new=AsyncMock(return_value=[mock_exp1, mock_exp2])):
            exp_routes = reload_experiment_routes()
            request = make_request("GET", "/api/experiments", {})

            resp = await exp_routes.list_experiments_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["status"] == "ok"
            assert len(data["experiments"]) == 2


class TestValidateBanditConfigHandler:
    async def test_validate_bandit_config_valid(self):
        with patch("src.father.selfimprove.experiment.validate_bandit_config", new=AsyncMock()):
            exp_routes = reload_experiment_routes()
            request = make_request("POST", "/api/experiments/validate-bandit", {})
            request.json = AsyncMock(return_value={
                "bandit_type": "thompson_binary",
                "bandit_config": {"alpha": 1.0, "beta": 1.0},
                "bandit_reward_type": "binary",
            })

            resp = await exp_routes.validate_bandit_config_handler(request)

            assert resp.status == 200
            data = parse_json_response(resp)
            assert data["status"] == "ok"
            assert data["valid"] is True

    async def test_validate_bandit_config_invalid(self):
        with patch("src.father.selfimprove.experiment.validate_bandit_config", new=AsyncMock(side_effect=ValueError("Invalid bandit type"))):
            exp_routes = reload_experiment_routes()
            request = make_request("POST", "/api/experiments/validate-bandit", {})
            request.json = AsyncMock(return_value={
                "bandit_type": "invalid_type",
                "bandit_config": {},
            })

            resp = await exp_routes.validate_bandit_config_handler(request)
            assert resp.status == 400
            data = parse_json_response(resp)
            assert data["status"] == "error"
