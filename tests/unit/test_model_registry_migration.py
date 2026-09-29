"""Tests for model_registry schema migration (T1 - Phase 1)."""

from __future__ import annotations

from sqlalchemy import CheckConstraint

from src.models.father.model_discovery_models import (
    ModelCatalogRow,
    ModelDiscoveryRunRow,
    ModelLifecycleEventRow,
)
from src.models.father.optimizer_models import ModelRegistryRow


class TestModelRegistryMigration:
    """Test that model_registry has all required columns after migration."""

    def test_model_registry_has_all_new_columns(self):
        """T1.1: All required columns exist on f_model_registry."""
        cols = {c.name for c in ModelRegistryRow.__table__.columns}
        required = {
            "provider_model_id",
            "route_key",
            "catalog_id",
            "lifecycle_state",
            "source",
            "manual_override",
            "manual_override_reason",
            "manual_override_actor",
            "manual_override_at",
            "metadata_hash",
            "last_seen_at",
            "version",
            "observed_latency_ms",
            "observed_latency_source",
        }
        missing = required - cols
        assert not missing, f"Missing columns: {missing}"

    def test_model_name_widened_to_255(self):
        """A37: model_name VARCHAR(255)."""
        from sqlalchemy import String
        col = ModelRegistryRow.__table__.c.model_name
        assert isinstance(col.type, String), f"Expected String, got {type(col.type)}"
        assert col.type.length == 255, f"Expected VARCHAR(255), got VARCHAR({col.type.length})"

    def test_lifecycle_state_check_constraint_exists(self):
        """A15: lifecycle_state CHECK constraint with 8 values."""
        constraints = [
            c for c in ModelRegistryRow.__table__.constraints
            if isinstance(c, CheckConstraint)
        ]
        # Match by name: str(constraint) renders the table's full column list,
        # so a substring test for "lifecycle_state" matches every CHECK here.
        lifecycle_checks = [
            c for c in constraints
            if c.name == "ck_f_model_registry_lifecycle_state"
        ]
        assert lifecycle_checks, "No lifecycle_state CHECK constraint found"
        check_sql = lifecycle_checks[0].sqltext.text.lower()
        required_states = [
            "discovered", "shadow", "evaluated", "inactive",
            "canary", "active", "deprecated", "failed"
        ]
        for state in required_states:
            assert state in check_sql, f"State '{state}' not in CHECK constraint"

    def test_version_column_default(self):
        """version column has default=1."""
        col = ModelRegistryRow.__table__.c.version
        assert col.default is not None or col.server_default is not None, "version missing default"

    def test_provider_column_exists_and_is_string_50(self):
        """provider column exists (already present, nullable String(50))."""
        from sqlalchemy import String
        col = ModelRegistryRow.__table__.c.provider
        assert isinstance(col.type, String)
        assert col.type.length == 50


class TestNewCatalogTables:
    """Test that 3 new catalog tables exist on father schema."""

    def test_f_model_catalog_exists(self):
        """T1.3: f_model_catalog table exists with correct schema."""
        cols = {c.name for c in ModelCatalogRow.__table__.columns}
        required = {
            "id", "provider", "provider_model_id", "route_key",
            "name", "description", "capabilities", "modalities",
            "supported_parameters", "pricing_prompt", "pricing_completion",
            "api_expiration_at", "first_seen_at", "last_seen_at",
            "is_eligible", "eligibility_reason",
        }
        missing = required - cols
        assert not missing, f"f_model_catalog missing: {missing}"
        assert ModelCatalogRow.__table__.schema == "father"

    def test_f_model_discovery_run_exists(self):
        """T1.3: f_model_discovery_run table exists with correct schema."""
        cols = {c.name for c in ModelDiscoveryRunRow.__table__.columns}
        required = {
            "id", "trigger_type", "started_at", "finished_at",
            "status", "fetched", "parsed", "rejected",
            "added", "updated", "unchanged", "missing",
            "error_message",
        }
        missing = required - cols
        assert not missing, f"f_model_discovery_run missing: {missing}"
        assert ModelDiscoveryRunRow.__table__.schema == "father"

    def test_f_model_lifecycle_event_exists(self):
        """T1.3: f_model_lifecycle_event table exists with correct schema."""
        cols = {c.name for c in ModelLifecycleEventRow.__table__.columns}
        required = {
            "id", "catalog_id", "registry_id", "from_state",
            "to_state", "actor", "reason", "created_at",
        }
        missing = required - cols
        assert not missing, f"f_model_lifecycle_event missing: {missing}"
        assert ModelLifecycleEventRow.__table__.schema == "father"

    def test_route_key_unique_constraint(self):
        """route_key has unique constraint on f_model_registry."""
        from sqlalchemy import UniqueConstraint
        constraints = [
            c for c in ModelRegistryRow.__table__.constraints
            if isinstance(c, UniqueConstraint)
        ]
        route_key_uniques = [
            c for c in constraints if "route_key" in str(c)
        ]
        assert route_key_uniques, "route_key missing unique constraint"


class TestModelRegistryWriterRules:
    """Test writer rules (A17) - will be implemented in T2."""
    pass


class TestSelectableRoutes:
    """Test selectable routes rule (A16) - will be implemented in T2."""
    pass
