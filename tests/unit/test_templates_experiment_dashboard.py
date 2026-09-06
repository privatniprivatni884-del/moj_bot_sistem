from __future__ import annotations

from pathlib import Path

import pytest
from jinja2 import Environment, FileSystemLoader


@pytest.fixture
def jinja_env():
    """Create a Jinja2 environment with the templates directory."""
    templates_dir = Path(__file__).parent.parent.parent / "src" / "godfather" / "templates"
    return Environment(loader=FileSystemLoader(str(templates_dir)), enable_async=True)


class TestBanditPartial:
    """Test bandit_partial.html template rendering."""

    @pytest.mark.asyncio
    async def test_bandit_partial_renders_canvas(self, jinja_env):
        data = {
            "bot_id": "test-bot",
            "exp_id": 1,
            "data": {
                "variants": [
                    {
                        "variant_id": 1,
                        "name": "control",
                        "allocations": [
                            {"date": "2026-09-01", "probability": 0.5, "alpha": 10.2, "beta": 8.1},
                            {"date": "2026-09-02", "probability": 0.45, "alpha": 11.0, "beta": 9.2},
                        ],
                    },
                    {
                        "variant_id": 2,
                        "name": "treatment",
                        "allocations": [
                            {"date": "2026-09-01", "probability": 0.5, "alpha": 9.8, "beta": 7.9},
                            {"date": "2026-09-02", "probability": 0.55, "alpha": 12.1, "beta": 8.5},
                        ],
                    },
                ]
            },
        }
        template = jinja_env.get_template("bandit_partial.html")
        rendered = await template.render_async(data)

        assert '<canvas id="banditChart"></canvas>' in rendered
        assert "banditChart" in rendered
        assert "Chart.js" in rendered or "new Chart" in rendered

    @pytest.mark.asyncio
    async def test_bandit_partial_renders_with_empty_data(self, jinja_env):
        data = {"bot_id": "test-bot", "exp_id": 1, "data": {"variants": []}}
        template = jinja_env.get_template("bandit_partial.html")
        rendered = await template.render_async(data)

        assert '<canvas id="banditChart"></canvas>' in rendered


class TestSequentialPartial:
    """Test sequential_partial.html template rendering."""

    @pytest.mark.asyncio
    async def test_sequential_partial_renders_canvas(self, jinja_env):
        data = {
            "bot_id": "test-bot",
            "exp_id": 1,
            "data": {
                "looks": [
                    {
                        "look": 1,
                        "date": "2026-09-01",
                        "variant_id": 2,
                        "p_value": 0.12,
                        "upper_bound": 2.5,
                        "lower_bound": -2.5,
                        "stopped": False,
                    },
                    {
                        "look": 2,
                        "date": "2026-09-08",
                        "variant_id": 2,
                        "p_value": 0.03,
                        "upper_bound": 2.5,
                        "lower_bound": -2.5,
                        "stopped": True,
                    },
                ]
            },
        }
        template = jinja_env.get_template("sequential_partial.html")
        rendered = await template.render_async(data)

        assert '<canvas id="sequentialChart"></canvas>' in rendered
        assert "sequentialChart" in rendered
        assert "new Chart" in rendered

    @pytest.mark.asyncio
    async def test_sequential_partial_renders_with_empty_data(self, jinja_env):
        data = {"bot_id": "test-bot", "exp_id": 1, "data": {"looks": []}}
        template = jinja_env.get_template("sequential_partial.html")
        rendered = await template.render_async(data)

        assert '<canvas id="sequentialChart"></canvas>' in rendered


class TestGuardrailsPartial:
    """Test guardrails_partial.html template rendering."""

    @pytest.mark.asyncio
    async def test_guardrails_partial_renders_table(self, jinja_env):
        data = {
            "bot_id": "test-bot",
            "exp_id": 1,
            "data": {
                "events": [
                    {
                        "timestamp": "2026-09-01T10:00:00Z",
                        "type": "cost_threshold",
                        "triggered": True,
                        "value": 125.0,
                        "threshold": 100.0,
                        "action": "paused",
                    },
                    {
                        "timestamp": "2026-09-02T14:30:00Z",
                        "type": "error_rate",
                        "triggered": False,
                        "value": 0.02,
                        "threshold": 0.05,
                        "action": "none",
                    },
                ]
            },
        }
        template = jinja_env.get_template("guardrails_partial.html")
        rendered = await template.render_async(data)

        assert "<table" in rendered
        assert "Timestamp" in rendered
        assert "Tip" in rendered
        assert "Pokrenut" in rendered
        assert "Vrednost" in rendered
        assert "Prag" in rendered
        assert "Akcija" in rendered
        assert "cost_threshold" in rendered
        assert "error_rate" in rendered
        assert "125.0" in rendered
        assert "100.0" in rendered

    @pytest.mark.asyncio
    async def test_guardrails_partial_renders_with_empty_events(self, jinja_env):
        data = {"bot_id": "test-bot", "exp_id": 1, "data": {"events": []}}
        template = jinja_env.get_template("guardrails_partial.html")
        rendered = await template.render_async(data)

        assert "Nema beleženih guardrail događaja" in rendered


class TestCrossTemplatePartial:
    """Test cross_template_partial.html template rendering."""

    @pytest.mark.asyncio
    async def test_cross_template_partial_renders_table(self, jinja_env):
        data = {
            "bot_id": "test-bot",
            "exp_id": 1,
            "data": {
                "source_template": "frizer",
                "bridges": [
                    {
                        "bridge_id": 3,
                        "target_template": "kozmeticki_salon",
                        "similarity_score": 0.92,
                        "status": "canary",
                        "canary_percentage": 0.1,
                        "propagated_variants": ["treatment"],
                        "propagation_active": True,
                    }
                ],
            },
        }
        template = jinja_env.get_template("cross_template_partial.html")
        rendered = await template.render_async(data)

        assert "<table" in rendered
        assert "Bridge ID" in rendered or "bridge_id" in rendered.lower()
        assert "Target Template" in rendered or "target_template" in rendered.lower()
        assert "Similarity" in rendered or "similarity_score" in rendered.lower()
        assert "Status" in rendered or "status" in rendered.lower()
        assert "kozmeticki_salon" in rendered
        assert "0.92" in rendered
        assert "canary" in rendered

    @pytest.mark.asyncio
    async def test_cross_template_partial_renders_with_empty_bridges(self, jinja_env):
        data = {"bot_id": "test-bot", "exp_id": 1, "data": {"source_template": "frizer", "bridges": []}}
        template = jinja_env.get_template("cross_template_partial.html")
        rendered = await template.render_async(data)

        assert "Nema cross-template mostova" in rendered


class TestCreatePartial:
    """Test create_partial.html template rendering."""

    @pytest.mark.asyncio
    async def test_create_partial_renders_form(self, jinja_env):
        data = {"templates": [{"name": "frizer", "display_name": "Frizer"}]}
        template = jinja_env.get_template("create_partial.html")
        rendered = await template.render_async(data)

        assert '<form' in rendered
        assert 'name="name"' in rendered or 'id="name"' in rendered
        assert 'name="template"' in rendered or 'id="template"' in rendered
        assert 'name="variant_type"' in rendered or 'id="variant_type"' in rendered
        assert 'name="holdout"' in rendered or 'id="holdout"' in rendered
        assert 'name="traffic_allocation"' in rendered or 'id="traffic_allocation"' in rendered
        assert "variants" in rendered.lower()
        assert 'method="POST"' in rendered or 'hx-post' in rendered
        assert "/dashboard/experiments/create" in rendered


class TestOutcomesExperimentsPartial:
    """Test outcomes_experiments_partial.html with tabs."""

    @pytest.mark.asyncio
    async def test_experiments_partial_has_tabs(self, jinja_env):
        data = {"window_days": 7, "experiments": [], "bot_id": "test-bot"}
        template = jinja_env.get_template("outcomes_experiments_partial.html")
        rendered = await template.render_async(data)

        assert "Eksperimenti" in rendered
        assert "Bandit" in rendered
        assert "Sekvencijalni" in rendered
        assert "Guardrails" in rendered
        assert "Cross-Template" in rendered
        assert "+ Novo" in rendered or "Novo" in rendered
        assert "/dashboard/outcomes/" in rendered
        assert "/create" in rendered


class TestOutcomesDashboard:
    """Test outcomes_dashboard.html with SSE handlers."""

    @pytest.mark.asyncio
    async def test_dashboard_has_sse_handlers(self, jinja_env):
        data = {"bot_id": "test-bot"}
        template = jinja_env.get_template("outcomes_dashboard.html")
        rendered = await template.render_async(data)

        assert "EventSource" in rendered
        assert "bandit" in rendered.lower()
        assert "sequential" in rendered.lower()
        assert "guardrails" in rendered.lower()
        assert "cross-template" in rendered.lower() or "cross_template" in rendered.lower()
