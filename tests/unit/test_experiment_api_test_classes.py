"""Tests for experiment API handlers (SI-5 v2-4) - Test Classes."""
from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock


class TestStartExperimentHandler:
    async def test_start_experiment_success(self, exp_routes):
        from tests.unit.test_experiment_api import (
            _mocks,
            _reset_mocks,
            make_request,
        )

        _reset_mocks()

        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.status = "draft"
        mock_exp.bandit_enabled = True
        mock_exp.bandit_type = "thompson_binary"
        mock_exp.bandit_config = {"alpha": 1.0, "beta": 1.0}
        mock_exp.bandit_reward_type = "binary"
        mock_exp.cross_template_enabled = False

        _mocks["get_experiment"].return_value = mock_exp

        request = make_request("POST", "/api/experiments/1/start", {"exp_id": "1"})

        import importlib

        import src.father.routes.experiment as exp_routes
        importlib.reload(exp_routes)

        resp = await exp_routes.start_experiment_handler(request)

        assert resp.status == 200
        import json
        data = json.loads(resp.body.decode())
        assert data["status"] == "ok"

    async def test_start_experiment_not_found(self, exp_routes):
        from tests.unit.test_experiment_api import _mocks, make_request
        _mocks["start_experiment"].side_effect = ValueError("Experiment 999 not found")

        request = make_request("POST", "/api/experiments/999/start", {"exp_id": "999"})

        resp = await exp_routes.start_experiment_handler(request)
        assert resp.status == 400

    async def test_start_experiment_invalid_id(self, exp_routes):
        from tests.unit.test_experiment_api import make_request
        request = make_request("POST", "/api/experiments/invalid/start", {"exp_id": "invalid"})

        resp = await exp_routes.start_experiment_handler(request)
        assert resp.status == 400


class TestPauseExperimentHandler:
    async def test_pause_experiment_success(self, exp_routes):
        from unittest.mock import MagicMock

        from tests.unit.test_experiment_api import _mocks, make_request

        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.status = "running"
        mock_exp.bandit_enabled = True

        _mocks["get_experiment"].return_value = mock_exp

        request = make_request("POST", "/api/experiments/1/pause", {"exp_id": "1"})

        resp = await exp_routes.pause_experiment_handler(request)

        assert resp.status == 200
        import json
        data = json.loads(resp.body.decode())
        assert data["status"] == "ok"

    async def test_pause_experiment_not_found(self, exp_routes):
        from tests.unit.test_experiment_api import _mocks, make_request
        _mocks["pause_experiment"].side_effect = ValueError("Experiment 999 not found")

        request = make_request("POST", "/api/experiments/999/pause", {"exp_id": "999"})

        resp = await exp_routes.pause_experiment_handler(request)
        assert resp.status == 400


class TestResumeExperimentHandler:
    async def test_resume_experiment_success(self, exp_routes):
        from unittest.mock import MagicMock

        from tests.unit.test_experiment_api import _mocks, make_request

        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.status = "paused"
        mock_exp.bandit_enabled = True

        _mocks["get_experiment"].return_value = mock_exp

        request = make_request("POST", "/api/experiments/1/resume", {"exp_id": "1"})

        resp = await exp_routes.resume_experiment_handler(request)

        assert resp.status == 200
        import json
        data = json.loads(resp.body.decode())
        assert data["status"] == "ok"

    async def test_resume_experiment_not_paused(self, exp_routes):
        from tests.unit.test_experiment_api import _mocks, make_request
        _mocks["resume_experiment"].side_effect = ValueError("Experiment 1 is not paused")

        request = make_request("POST", "/api/experiments/1/resume", {"exp_id": "1"})

        resp = await exp_routes.resume_experiment_handler(request)
        assert resp.status == 400


class TestConcludeExperimentHandler:
    async def test_conclude_experiment_success(self, exp_routes):
        from unittest.mock import AsyncMock, MagicMock

        from tests.unit.test_experiment_api import _mocks, make_request

        mock_exp = MagicMock()
        mock_exp.id = 1
        mock_exp.status = "running"
        mock_exp.bandit_enabled = True

        _mocks["get_experiment"].return_value = mock_exp

        request = make_request("POST", "/api/experiments/1/conclude", {"exp_id": "1"})
        request.json = AsyncMock(return_value={"winner_variant_id": 1})

        resp = await exp_routes.conclude_experiment_handler(request)

        assert resp.status == 200
        import json
        data = json.loads(resp.body.decode())
        assert data["status"] == "ok"

    async def test_conclude_experiment_missing_winner(self, exp_routes):
        from tests.unit.test_experiment_api import make_request
        request = make_request("POST", "/api/experiments/1/conclude", {"exp_id": "1"})
        request.json = AsyncMock(return_value={})

        resp = await exp_routes.conclude_experiment_handler(request)
        assert resp.status == 400


class TestGetExperimentHandler:
    async def test_get_experiment_success(self, exp_routes):
        from unittest.mock import MagicMock

        from tests.unit.test_experiment_api import _mocks, make_request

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

        _mocks["get_experiment"].return_value = mock_exp

        request = make_request("GET", "/api/experiments/1", {"exp_id": "1"})

        resp = await exp_routes.get_experiment_handler(request)

        assert resp.status == 200
        import json
        data = json.loads(resp.body.decode())
        assert data["status"] == "ok"
        assert data["experiment"]["id"] == 1
        assert data["experiment"]["name"] == "test-exp"

    async def test_get_experiment_not_found(self, exp_routes):
        from tests.unit.test_experiment_api import _mocks, make_request
        _mocks["get_experiment"].return_value = None

        request = make_request("GET", "/api/experiments/999", {"exp_id": "999"})

        resp = await exp_routes.get_experiment_handler(request)
        assert resp.status == 404


class TestListExperimentsHandler:
    async def test_list_experiments(self, exp_routes):
        from unittest.mock import MagicMock

        from tests.unit.test_experiment_api import _mocks, make_request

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

        _mocks["list_experiments"].return_value = [mock_exp1, mock_exp2]

        request = make_request("GET", "/api/experiments", {})

        resp = await exp_routes.list_experiments_handler(request)

        assert resp.status == 200
        import json
        data = json.loads(resp.body.decode())
        assert data["status"] == "ok"
        assert len(data["experiments"]) == 2


class TestValidateBanditConfigHandler:
    async def test_validate_bandit_config_valid(self, exp_routes):
        from tests.unit.test_experiment_api import make_request
        request = make_request("POST", "/api/experiments/validate-bandit", {})
        request.json = AsyncMock(return_value={
            "bandit_type": "thompson_binary",
            "bandit_config": {"alpha": 1.0, "beta": 1.0},
            "bandit_reward_type": "binary",
        })

        resp = await exp_routes.validate_bandit_config_handler(request)

        assert resp.status == 200
        import json
        data = json.loads(resp.body.decode())
        assert data["status"] == "ok"
        assert data["valid"] is True

    async def test_validate_bandit_config_invalid(self, exp_routes):
        from tests.unit.test_experiment_api import _mocks, make_request
        _mocks["validate_bandit_config"].side_effect = ValueError("Invalid bandit type")

        request = make_request("POST", "/api/experiments/validate-bandit", {})
        request.json = AsyncMock(return_value={
            "bandit_type": "invalid_type",
            "bandit_config": {},
        })

        resp = await exp_routes.validate_bandit_config_handler(request)
        assert resp.status == 400
        import json
        data = json.loads(resp.body.decode())
        assert data["status"] == "error"
