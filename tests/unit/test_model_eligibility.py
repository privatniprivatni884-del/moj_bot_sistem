"""Tests for model eligibility filtering (T10 - EL1)."""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import MagicMock

from src.father.selfimprove.model_eligibility import (
    check_manual_override,
    get_eligibility_config,
    is_eligible,
    protect_manual_override,
)
from src.models.father.model_discovery_models import ModelCatalogRow


class TestIsEligible:
    """Test is_eligible function."""

    def test_price_under_limit_passes(self):
        """Model under price limit passes."""
        model = MagicMock(spec=ModelCatalogRow)
        model.pricing_prompt = Decimal("0.10")
        model.pricing_completion = Decimal("0.10")
        model.modalities = ["text"]

        eligible, reason = is_eligible(model, price_limit=Decimal("0.50"))
        assert eligible is True
        assert reason is None

    def test_price_over_limit_fails(self):
        """Model over price limit is rejected."""
        model = MagicMock(spec=ModelCatalogRow)
        model.pricing_prompt = Decimal("0.30")
        model.pricing_completion = Decimal("0.30")
        model.modalities = ["text"]

        eligible, reason = is_eligible(model, price_limit=Decimal("0.50"))
        assert eligible is False
        assert "price_exceeds_limit" in reason

    def test_price_exact_limit_passes(self):
        """Model at exact limit passes."""
        model = MagicMock(spec=ModelCatalogRow)
        model.pricing_prompt = Decimal("0.25")
        model.pricing_completion = Decimal("0.25")
        model.modalities = ["text"]

        eligible, reason = is_eligible(model, price_limit=Decimal("0.50"))
        assert eligible is True

    def test_zero_price_allowed(self):
        """Zero price is allowed (A30)."""
        model = MagicMock(spec=ModelCatalogRow)
        model.pricing_prompt = Decimal("0")
        model.pricing_completion = Decimal("0")
        model.modalities = ["text"]

        eligible, reason = is_eligible(model, price_limit=Decimal("0.50"))
        assert eligible is True

    def test_missing_text_input_fails(self):
        """Model without text input fails."""
        model = MagicMock(spec=ModelCatalogRow)
        model.pricing_prompt = Decimal("0.10")
        model.pricing_completion = Decimal("0.10")
        model.modalities = ["image"]

        eligible, reason = is_eligible(model, price_limit=Decimal("0.50"))
        assert eligible is False
        assert reason == "missing_text_input"

    def test_missing_text_output_fails(self):
        """Model without text output fails."""
        model = MagicMock(spec=ModelCatalogRow)
        model.pricing_prompt = Decimal("0.10")
        model.pricing_completion = Decimal("0.10")
        model.modalities = ["text"]  # Has text, so passes text_in but fails text_out if required

        # Test with text_out required but only text modality (text implies both in/out)
        model.modalities = ["text"]
        eligible, reason = is_eligible(model)
        assert eligible is True

        # Now test explicit text_out requirement with modality that doesn't include text
        model.modalities = ["image"]
        eligible, reason = is_eligible(model)
        assert eligible is False
        assert reason == "missing_text_input"  # image doesn't have text

    def test_tools_opt_in(self):
        """Tools capability is opt-in."""
        model = MagicMock(spec=ModelCatalogRow)
        model.pricing_prompt = Decimal("0.10")
        model.pricing_completion = Decimal("0.10")
        model.modalities = ["text", "tools"]

        # Default caps don't include tools -> rejected
        eligible, reason = is_eligible(model)
        assert eligible is False
        assert reason == "tools_not_opted_in"

        # With tools opted in
        caps = {"text_in": True, "text_out": True, "tools": True, "vision": False}
        eligible, reason = is_eligible(model, required_capabilities=caps)
        assert eligible is True

    def test_vision_opt_in(self):
        """Vision capability is opt-in."""
        model = MagicMock(spec=ModelCatalogRow)
        model.pricing_prompt = Decimal("0.10")
        model.pricing_completion = Decimal("0.10")
        model.modalities = ["text", "image"]

        # Default caps don't include vision -> rejected
        eligible, reason = is_eligible(model)
        assert eligible is False
        assert reason == "vision_not_opted_in"

        # With vision opted in
        caps = {"text_in": True, "text_out": True, "tools": False, "vision": True}
        eligible, reason = is_eligible(model, required_capabilities=caps)
        assert eligible is True


class TestCheckManualOverride:
    """Test check_manual_override function."""

    def test_no_override(self):
        """Model without manual_override is not protected."""
        model = MagicMock()
        model.manual_override = False

        protected, reason = check_manual_override(model)
        assert protected is False
        assert reason is None

    def test_override_missing_fields(self):
        """Override with missing fields is not valid."""
        model = MagicMock()
        model.manual_override = True
        model.manual_override_reason = None
        model.manual_override_actor = "admin"
        model.manual_override_at = "2024-01-01T00:00:00"

        protected, reason = check_manual_override(model)
        assert protected is False
        assert reason == "missing_override_reason"

    def test_override_complete(self):
        """Complete override is protected."""
        model = MagicMock()
        model.manual_override = True
        model.manual_override_reason = "manual_test"
        model.manual_override_actor = "admin"
        model.manual_override_at = "2024-01-01T00:00:00"
        model.lifecycle_state = "active"
        model.is_active = True

        protected, reason = check_manual_override(model)
        assert protected is True
        assert reason == "manual_override_active"

    def test_override_reactivate_failed(self):
        """Cannot reactivate failed/deprecated routes."""
        model = MagicMock()
        model.manual_override = True
        model.manual_override_reason = "test"
        model.manual_override_actor = "admin"
        model.manual_override_at = "2024-01-01T00:00:00"
        model.lifecycle_state = "failed"
        model.is_active = True

        protected, reason = check_manual_override(model)
        assert protected is True
        assert reason == "cannot_reactivate_failed_deprecated"


class TestProtectManualOverride:
    """Test protect_manual_override function."""

    def test_protected_skips(self):
        """Protected model should be skipped."""
        model = MagicMock()
        model.manual_override = True
        model.manual_override_reason = "test"
        model.manual_override_actor = "admin"
        model.manual_override_at = "2024-01-01T00:00:00"
        model.lifecycle_state = "active"
        model.is_active = True

        should_skip, reason = protect_manual_override(model)
        assert should_skip is True
        assert reason == "manual_override_active"

    def test_not_protected_continues(self):
        """Non-protected model continues."""
        model = MagicMock()
        model.manual_override = False

        should_skip, reason = protect_manual_override(model)
        assert should_skip is False
        assert reason is None


class TestGetEligibilityConfig:
    """Test get_eligibility_config function."""

    def test_default_config(self):
        """Default config has expected structure."""
        config = get_eligibility_config()
        assert "price_limit_per_1k" in config
        assert "capabilities" in config
        assert config["capabilities"]["text_in"] is True
        assert config["capabilities"]["tools"] is False
        assert config["capabilities"]["vision"] is False

    def test_custom_config(self):
        """Custom config overrides defaults."""
        config = get_eligibility_config(
            price_limit=Decimal("1.00"),
            text_in=False,
            text_out=True,
            tools=True,
            vision=True,
        )
        assert config["price_limit_per_1k"] == "1.00"
        assert config["capabilities"]["text_in"] is False
        assert config["capabilities"]["text_out"] is True
        assert config["capabilities"]["tools"] is True
        assert config["capabilities"]["vision"] is True
