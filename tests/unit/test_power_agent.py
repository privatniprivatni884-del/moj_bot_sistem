"""Tests for power agent module (SI-5 v2-2 Phase 2 Task 5).

Covers:
- run_power_monitor_once: alerts for underpowered, high power, no alert
- suggest_experiment_design: feasible config with/without history
- interpret_experiment_result: winner, underpowered, no result
- Alert dataclass structure
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

# These imports will fail initially (RED phase)
from src.father.selfimprove.power_agent import (
    Alert,
    interpret_experiment_result,
    run_power_monitor_once,
    suggest_experiment_design,
)


@pytest.fixture
def mock_db_cfg(tmp_db_path):
    from src.config import DatabaseConfig

    class TestDatabaseConfig(DatabaseConfig):
        @property
        def url(self) -> str:
            return tmp_db_path

    return TestDatabaseConfig(host="", port=1, user="", password="", database="", db_schema="")


@pytest.fixture(autouse=True)
def _bind_sessionmaker(monkeypatch):
    """Mock get_sessionmaker to avoid real DB connections."""
    mock_sm = MagicMock()
    mock_session = AsyncMock()
    mock_session.__aenter__ = AsyncMock(return_value=mock_session)
    mock_session.__aexit__ = AsyncMock(return_value=None)
    mock_sm.return_value = mock_session

    # Mock session.execute to return empty results by default
    mock_result = MagicMock()
    mock_result.scalars.return_value.all.return_value = []
    mock_result.scalar_one_or_none.return_value = None
    mock_session.execute = AsyncMock(return_value=mock_result)
    mock_session.scalar = AsyncMock(return_value=None)
    mock_session.commit = AsyncMock()
    mock_session.flush = AsyncMock()

    monkeypatch.setattr("src.database.get_sessionmaker", lambda _: mock_sm)


class TestAlertDataclass:
    """Test Alert dataclass structure."""

    def test_alert_fields(self):
        """Alert should have experiment_id, type, message, severity."""
        alert = Alert(
            experiment_id=42,
            type="underpowered",
            message="Experiment underpowered at 50% planned N",
            severity="warning",
        )
        assert alert.experiment_id == 42
        assert alert.type == "underpowered"
        assert alert.message == "Experiment underpowered at 50% planned N"
        assert alert.severity == "warning"

    def test_alert_types(self):
        """Alert type should be one of the valid types."""
        valid_types = ["underpowered", "high_power", "early_conclude"]
        for t in valid_types:
            alert = Alert(experiment_id=1, type=t, message="test", severity="info")
            assert alert.type == t

    def test_alert_severities(self):
        """Alert severity should be one of valid severities."""
        valid_severities = ["info", "warning", "critical"]
        for s in valid_severities:
            alert = Alert(experiment_id=1, type="underpowered", message="test", severity=s)
            assert alert.severity == s


class TestRunPowerMonitorOnce:
    """Tests for run_power_monitor_once function."""

    @pytest.fixture
    def mock_running_experiments(self):
        """Create mock running experiments with power_config."""
        exp1 = MagicMock()
        exp1.id = 1
        exp1.name = "exp-underpowered"
        exp1.power_config = {
            "outcome_type": "proportion",
            "baseline_rate": 0.15,
            "mde": 0.03,
            "alpha": 0.05,
            "power": 0.8,
            "sequential_method": "pocock",
            "max_looks": 5,
        }
        exp1.sequential_config = {"method": "pocock", "max_looks": 5, "alpha": 0.05}

        exp2 = MagicMock()
        exp2.id = 2
        exp2.name = "exp-high-power"
        exp2.power_config = {
            "outcome_type": "proportion",
            "baseline_rate": 0.20,
            "mde": 0.05,
            "alpha": 0.05,
            "power": 0.8,
        }
        exp2.sequential_config = {}

        exp3 = MagicMock()
        exp3.id = 3
        exp3.name = "exp-normal"
        exp3.power_config = {
            "outcome_type": "proportion",
            "baseline_rate": 0.15,
            "mde": 0.03,
            "alpha": 0.05,
            "power": 0.8,
        }
        exp3.sequential_config = {}

        exp4 = MagicMock()
        exp4.id = 4
        exp4.name = "exp-no-power-config"
        exp4.power_config = None
        exp4.sequential_config = {}

        return [exp1, exp2, exp3, exp4]

    @pytest.fixture
    def mock_aggregate_results(self):
        """Create mock aggregate results for experiments."""
        # For exp1 (underpowered): 60% of planned N, power < 0.5
        # With baseline=0.15, mde=0.03, planned fixed_n ≈ 2402, sequential (pocock 5) ≈ 4149
        # So 60% = ~2500 per variant
        control1 = MagicMock()
        control1.variant_id = 1
        control1.variant_name = "control"
        control1.is_control = True
        control1.sample_size = 2500  # 60% of ~4149 planned
        control1.question_reduction_rate = 0.15
        control1.p_value = None
        control1.outcome_status = "insufficient_data"

        treatment1 = MagicMock()
        treatment1.variant_id = 2
        treatment1.variant_name = "treatment"
        treatment1.is_control = False
        treatment1.sample_size = 2550
        treatment1.question_reduction_rate = 0.16  # Small effect
        treatment1.p_value = 0.35
        treatment1.outcome_status = "no_change"

        results1 = MagicMock()
        results1.variants = [control1, treatment1]

        # For exp2 (high power): large effect, power > 0.95
        control2 = MagicMock()
        control2.variant_id = 3
        control2.variant_name = "control"
        control2.is_control = True
        control2.sample_size = 800
        control2.question_reduction_rate = 0.20
        control2.p_value = None
        control2.outcome_status = "insufficient_data"

        treatment2 = MagicMock()
        treatment2.variant_id = 4
        treatment2.variant_name = "treatment"
        treatment2.is_control = False
        treatment2.sample_size = 820
        treatment2.question_reduction_rate = 0.35  # Large effect
        treatment2.p_value = 0.001
        treatment2.outcome_status = "improved"

        results2 = MagicMock()
        results2.variants = [control2, treatment2]

        # For exp3 (normal): moderate power
        control3 = MagicMock()
        control3.variant_id = 5
        control3.variant_name = "control"
        control3.is_control = True
        control3.sample_size = 1000
        control3.question_reduction_rate = 0.15
        control3.p_value = None
        control3.outcome_status = "insufficient_data"

        treatment3 = MagicMock()
        treatment3.variant_id = 6
        treatment3.variant_name = "treatment"
        treatment3.is_control = False
        treatment3.sample_size = 1020
        treatment3.question_reduction_rate = 0.18
        treatment3.p_value = 0.08
        treatment3.outcome_status = "no_change"

        results3 = MagicMock()
        results3.variants = [control3, treatment3]

        return {
            1: results1,
            2: results2,
            3: results3,
        }

    @pytest.mark.asyncio
    async def test_run_power_monitor_once_alerts_underpowered(
        self, mock_db_cfg, mock_running_experiments, mock_aggregate_results
    ):
        """Mock running exp with power_config, power < 0.5 at >50% N → alert."""
        # exp1: underpowered (power=0.42), exp2: high power (0.97), exp3: normal (0.72)
        with patch("src.father.selfimprove.experiment.list_experiments", new=AsyncMock(return_value=mock_running_experiments)), \
             patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(side_effect=lambda exp_id, window_days=7, db_cfg=None: mock_aggregate_results[exp_id])), \
             patch("src.father.selfimprove.power_agent_core.achieved_power_two_proportion", side_effect=[0.42, 0.97, 0.72]):

            alerts = await run_power_monitor_once(mock_db_cfg)

            # Should generate alert for exp1 (underpowered)
            underpowered_alerts = [a for a in alerts if a.type == "underpowered"]
            assert len(underpowered_alerts) == 1
            assert underpowered_alerts[0].experiment_id == 1
            assert "underpowered" in underpowered_alerts[0].message.lower()
            assert underpowered_alerts[0].severity == "warning"

    @pytest.mark.asyncio
    async def test_run_power_monitor_once_alerts_high_power(
        self, mock_db_cfg, mock_running_experiments, mock_aggregate_results
    ):
        """Power > 0.95 → suggest early conclude."""
        with patch("src.father.selfimprove.experiment.list_experiments", new=AsyncMock(return_value=mock_running_experiments)), \
             patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(side_effect=lambda exp_id, window_days=7, db_cfg=None: mock_aggregate_results[exp_id])), \
             patch("src.father.selfimprove.power_agent_core.achieved_power_two_proportion", side_effect=[0.42, 0.97, 0.72]):

            alerts = await run_power_monitor_once(mock_db_cfg)

            # Should generate alert for exp2 (high power)
            high_power_alerts = [a for a in alerts if a.type == "high_power"]
            assert len(high_power_alerts) == 1
            assert high_power_alerts[0].experiment_id == 2
            assert "high power" in high_power_alerts[0].message.lower() or "early" in high_power_alerts[0].message.lower()
            assert high_power_alerts[0].severity == "info"

    @pytest.mark.asyncio
    async def test_run_power_monitor_once_no_alert(
        self, mock_db_cfg, mock_running_experiments, mock_aggregate_results
    ):
        """Power in normal range → no alert."""
        with patch("src.father.selfimprove.experiment.list_experiments", new=AsyncMock(return_value=mock_running_experiments)), \
             patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(side_effect=lambda exp_id, window_days=7, db_cfg=None: mock_aggregate_results[exp_id])), \
             patch("src.father.selfimprove.power_agent_core.achieved_power_two_proportion", side_effect=[0.72, 0.97, 0.72]):

            alerts = await run_power_monitor_once(mock_db_cfg)

            # exp3 has normal power (0.72), no alert
            normal_alerts = [a for a in alerts if a.experiment_id == 3]
            assert len(normal_alerts) == 0

    @pytest.mark.asyncio
    async def test_run_power_monitor_once_skips_no_power_config(
        self, mock_db_cfg, mock_running_experiments, mock_aggregate_results
    ):
        """Experiments without power_config should be skipped."""
        with patch("src.father.selfimprove.experiment.list_experiments", new=AsyncMock(return_value=mock_running_experiments)), \
             patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(side_effect=lambda exp_id, window_days=7, db_cfg=None: mock_aggregate_results[exp_id])), \
             patch("src.father.selfimprove.power_agent_core.achieved_power_two_proportion", side_effect=[0.42, 0.97, 0.72]):

            alerts = await run_power_monitor_once(mock_db_cfg)

            # exp4 has no power_config, should be skipped
            no_config_alerts = [a for a in alerts if a.experiment_id == 4]
            assert len(no_config_alerts) == 0

    @pytest.mark.asyncio
    async def test_run_power_monitor_once_handles_errors_gracefully(
        self, mock_db_cfg, mock_running_experiments
    ):
        """Errors in one experiment should not stop monitoring others."""
        with patch("src.father.selfimprove.experiment.list_experiments", new=AsyncMock(return_value=mock_running_experiments)), \
             patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(side_effect=Exception("DB error"))):

            alerts = await run_power_monitor_once(mock_db_cfg)

            # Should return empty list (no alerts) but not crash
            assert isinstance(alerts, list)


class TestSuggestExperimentDesign:
    """Tests for suggest_experiment_design function."""

    @pytest.mark.asyncio
    async def test_suggest_experiment_design_feasible(self, mock_db_cfg):
        """Template/intent with history → feasible config."""
        mock_aggregate = MagicMock()
        mock_aggregate.variants = [
            MagicMock(is_control=True, question_reduction_rate=0.18, sample_size=5000),
            MagicMock(is_control=False, question_reduction_rate=0.22, sample_size=5100),
        ]

        with patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(return_value=mock_aggregate)):
            config = await suggest_experiment_design(mock_db_cfg, template="frizer", intent="booking")

            assert config["outcome_type"] == "proportion"
            assert 0.15 <= config["baseline_rate"] <= 0.25
            assert config["mde"] > 0
            assert config["power"] == 0.8
            assert config["alpha"] == 0.05
            assert "duration_days" in config
            assert "feasibility_note" in config

    @pytest.mark.asyncio
    async def test_suggest_experiment_design_no_history(self, mock_db_cfg):
        """No history → default config."""
        mock_aggregate = MagicMock()
        mock_aggregate.variants = []

        with patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(return_value=mock_aggregate)):
            config = await suggest_experiment_design(mock_db_cfg, template="unknown", intent="unknown")

            assert config["outcome_type"] == "proportion"
            assert config["baseline_rate"] == 0.15  # default
            assert config["mde"] == 0.03  # default
            assert config["power"] == 0.8
            assert config["alpha"] == 0.05
            assert "duration_days" in config

    @pytest.mark.asyncio
    async def test_suggest_experiment_design_continuous_outcome(self, mock_db_cfg):
        """Template with continuous outcome history → continuous config."""
        mock_aggregate = MagicMock()
        mock_aggregate.variants = [
            MagicMock(is_control=True, question_reduction_rate=0.0, sample_size=5000, cost_per_interaction=0.05),
            MagicMock(is_control=False, question_reduction_rate=0.0, sample_size=5100, cost_per_interaction=0.04),
        ]

        with patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(return_value=mock_aggregate)):
            config = await suggest_experiment_design(mock_db_cfg, template="frizer", intent="cost_optimization")

            # Should detect continuous outcome from cost data
            assert config["outcome_type"] in ("proportion", "continuous")
            if config["outcome_type"] == "continuous":
                assert "baseline_mean" in config
                assert "std_dev" in config


class TestInterpretExperimentResult:
    """Tests for interpret_experiment_result function."""

    @pytest.mark.asyncio
    async def test_interpret_experiment_result_winner(self, mock_db_cfg):
        """Winner variant + high power → rollout recommendation."""
        mock_results = MagicMock()
        mock_results.variants = [
            MagicMock(is_control=True, variant_name="control", sample_size=2000, question_reduction_rate=0.20, p_value=None),
            MagicMock(is_control=False, variant_name="treatment", sample_size=2050, question_reduction_rate=0.28, p_value=0.001),
        ]

        with patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(return_value=mock_results)), \
             patch("src.father.selfimprove.power_agent_interpret.achieved_power_two_proportion", return_value=0.92):

            summary = await interpret_experiment_result(mock_db_cfg, 42)

            assert isinstance(summary, str)
            assert "Experiment #42 Result" in summary
            assert "Winner" in summary
            assert "treatment" in summary.lower()
            assert "Rollout" in summary or "rollout" in summary.lower()
            assert "Power" in summary or "power" in summary.lower()

    @pytest.mark.asyncio
    async def test_interpret_experiment_result_underpowered(self, mock_db_cfg):
        """Low power → replication note."""
        mock_results = MagicMock()
        mock_results.variants = [
            MagicMock(is_control=True, variant_name="control", sample_size=500, question_reduction_rate=0.20, p_value=None),
            MagicMock(is_control=False, variant_name="treatment", sample_size=520, question_reduction_rate=0.22, p_value=0.25),
        ]

        with patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(return_value=mock_results)), \
             patch("src.father.selfimprove.power_agent_interpret.achieved_power_two_proportion", return_value=0.35):

            summary = await interpret_experiment_result(mock_db_cfg, 42)

            assert isinstance(summary, str)
            assert "Experiment #42 Result" in summary
            assert "underpowered" in summary.lower() or "replication" in summary.lower()
            assert "35%" in summary or "0.35" in summary

    @pytest.mark.asyncio
    async def test_interpret_experiment_result_no_result(self, mock_db_cfg):
        """No data → appropriate message."""
        mock_results = MagicMock()
        mock_results.variants = [
            MagicMock(is_control=True, variant_name="control", sample_size=0, question_reduction_rate=None, p_value=None),
            MagicMock(is_control=False, variant_name="treatment", sample_size=0, question_reduction_rate=None, p_value=None),
        ]

        with patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(return_value=mock_results)), \
             patch("src.father.selfimprove.experiment.get_experiment", new=AsyncMock(return_value=None)):

            summary = await interpret_experiment_result(mock_db_cfg, 42)

            assert isinstance(summary, str)
            assert "Experiment #42 Result" in summary
            assert "insufficient" in summary.lower() or "no data" in summary.lower()

    @pytest.mark.asyncio
    async def test_interpret_experiment_result_no_significant_winner(self, mock_db_cfg):
        """No significant winner but adequate power → no clear winner."""
        mock_results = MagicMock()
        mock_results.variants = [
            MagicMock(is_control=True, variant_name="control", sample_size=2000, question_reduction_rate=0.20, p_value=None),
            MagicMock(is_control=False, variant_name="treatment", sample_size=2050, question_reduction_rate=0.21, p_value=0.45),
        ]

        with patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(return_value=mock_results)), \
             patch("src.father.selfimprove.power_agent_interpret.achieved_power_two_proportion", return_value=0.85):

            summary = await interpret_experiment_result(mock_db_cfg, 42)

            assert isinstance(summary, str)
            assert "Experiment #42 Result" in summary
            assert "no clear winner" in summary.lower() or "no significant" in summary.lower()
            assert "85%" in summary or "0.85" in summary


class TestPowerAgentIntegration:
    """Integration-style tests for power agent functions."""

    @pytest.mark.asyncio
    async def test_full_monitor_cycle(self, mock_db_cfg):
        """Full cycle: monitor → alerts → notification."""
        mock_experiments = [
            MagicMock(id=1, name="test-exp", power_config={"baseline_rate": 0.15, "mde": 0.03, "alpha": 0.05, "power": 0.8, "sequential_method": "pocock", "max_looks": 5}, sequential_config={"method": "pocock", "max_looks": 5, "alpha": 0.05}),
        ]
        mock_results = MagicMock()
        mock_results.variants = [
            MagicMock(is_control=True, variant_name="control", sample_size=2500, question_reduction_rate=0.15, p_value=None),
            MagicMock(is_control=False, variant_name="treatment", sample_size=2550, question_reduction_rate=0.16, p_value=0.35),
        ]

        with patch("src.father.selfimprove.experiment.list_experiments", new=AsyncMock(return_value=mock_experiments)), \
             patch("src.father.selfimprove.analysis.aggregate_results", new=AsyncMock(return_value=mock_results)), \
             patch("src.father.selfimprove.power_agent_core.achieved_power_two_proportion", return_value=0.42):

            alerts = await run_power_monitor_once(mock_db_cfg)

            assert len(alerts) == 1
            assert alerts[0].type == "underpowered"
            assert alerts[0].experiment_id == 1
