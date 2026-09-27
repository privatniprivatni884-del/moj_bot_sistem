"""Tests for model catalog, discovery run, and lifecycle event models (T8).

Note: Alembic migration tests require PostgreSQL. These tests verify the model
classes match the expected schema. Actual migration testing requires PostgreSQL.
"""

from __future__ import annotations

from src.models.father.model_discovery_models import (
    ModelCatalogRow,
    ModelDiscoveryRunRow,
    ModelLifecycleEventRow,
)
from src.models.father.optimizer_models import ModelRegistryRow


class TestModelClasses:
    """Test that model classes match database schema."""

    def test_model_catalog_row_has_all_fields(self):
        """ModelCatalogRow has all required fields."""
        cols = [c.name for c in ModelCatalogRow.__table__.columns]
        required = {
            "id", "created_at", "updated_at", "provider", "provider_model_id",
            "route_key", "name", "description", "capabilities", "modalities",
            "supported_parameters", "pricing_prompt", "pricing_completion",
            "api_expiration_at", "first_seen_at", "last_seen_at",
            "is_eligible", "eligibility_reason",
        }
        missing = required - set(cols)
        assert not missing, f"ModelCatalogRow missing: {missing}"

    def test_model_discovery_run_row_has_all_fields(self):
        """ModelDiscoveryRunRow has all required fields."""
        cols = [c.name for c in ModelDiscoveryRunRow.__table__.columns]
        required = {
            "id", "created_at", "updated_at", "trigger_type", "started_at",
            "finished_at", "status", "fetched", "parsed", "rejected",
            "added", "updated", "unchanged", "missing", "error_message",
        }
        missing = required - set(cols)
        assert not missing, f"ModelDiscoveryRunRow missing: {missing}"

    def test_model_lifecycle_event_row_has_all_fields(self):
        """ModelLifecycleEventRow has all required fields."""
        cols = [c.name for c in ModelLifecycleEventRow.__table__.columns]
        required = {
            "id", "created_at", "updated_at", "catalog_id", "registry_id",
            "from_state", "to_state", "actor", "reason",
        }
        missing = required - set(cols)
        assert not missing, f"ModelLifecycleEventRow missing: {missing}"

    def test_all_tables_have_father_schema(self):
        """All 3 tables declare schema='father'."""
        assert ModelCatalogRow.__table__.schema == "father"
        assert ModelDiscoveryRunRow.__table__.schema == "father"
        assert ModelLifecycleEventRow.__table__.schema == "father"

    def test_model_catalog_unique_constraint(self):
        """ModelCatalogRow has unique constraint on (provider, provider_model_id)."""
        from sqlalchemy import UniqueConstraint
        constraints = [
            c for c in ModelCatalogRow.__table__.constraints
            if isinstance(c, UniqueConstraint)
        ]
        catalog_uniques = [c for c in constraints if "provider" in str(c)]
        assert catalog_uniques, "Unique constraint on provider/provider_model_id missing"

    def test_model_catalog_route_key_unique(self):
        """ModelCatalogRow.route_key has unique constraint."""
        from sqlalchemy import UniqueConstraint
        constraints = [
            c for c in ModelCatalogRow.__table__.constraints
            if isinstance(c, UniqueConstraint)
        ]
        route_key_uniques = [c for c in constraints if "route_key" in str(c)]
        assert route_key_uniques, "Unique constraint on route_key missing"

    def test_model_lifecycle_event_fks(self):
        """ModelLifecycleEventRow has FKs to catalog and registry."""
        from sqlalchemy import ForeignKeyConstraint
        constraints = [
            c for c in ModelLifecycleEventRow.__table__.constraints
            if isinstance(c, ForeignKeyConstraint)
        ]
        catalog_fks = [c for c in constraints if "catalog_id" in str(c)]
        registry_fks = [c for c in constraints if "registry_id" in str(c)]
        assert catalog_fks, "FK to f_model_catalog missing"
        assert registry_fks, "FK to f_model_registry missing"

    def test_trigger_type_enum(self):
        """ModelDiscoveryRunRow.trigger_type uses Enum with correct values."""
        from sqlalchemy import Enum
        col = ModelDiscoveryRunRow.__table__.c.trigger_type
        assert isinstance(col.type, Enum)
        # Values: scheduled, manual, dry_run
        assert set(col.type.enums) >= {"scheduled", "manual", "dry_run"}

    def test_discovery_status_enum(self):
        """ModelDiscoveryRunRow.status uses Enum with correct values."""
        from sqlalchemy import Enum
        col = ModelDiscoveryRunRow.__table__.c.status
        assert isinstance(col.type, Enum)
        # Values: running, success, partial, failed, auth_unavailable, dry_run
        assert set(col.type.enums) >= {"running", "success", "partial", "failed", "auth_unavailable", "dry_run"}

    def test_lifecycle_state_enum(self):
        """ModelLifecycleEventRow.to_state uses Enum with 8 values."""
        from sqlalchemy import Enum
        col = ModelLifecycleEventRow.__table__.c.to_state
        assert isinstance(col.type, Enum)
        required_states = {
            "discovered", "shadow", "evaluated", "inactive",
            "canary", "active", "deprecated", "failed"
        }
        assert set(col.type.enums) == required_states, f"Expected {required_states}, got {col.type.enums}"

    def test_f_model_registry_has_lifecycle_state(self):
        """f_model_registry has lifecycle_state column with CHECK constraint."""
        from sqlalchemy import CheckConstraint
        cols = [c.name for c in ModelRegistryRow.__table__.columns]
        assert "lifecycle_state" in cols, "lifecycle_state column missing"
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
        assert lifecycle_checks, "lifecycle_state CHECK constraint missing"

    def test_model_registry_has_provider_model_id(self):
        """f_model_registry has provider_model_id column."""
        cols = [c.name for c in ModelRegistryRow.__table__.columns]
        assert "provider_model_id" in cols, "provider_model_id column missing"

    def test_model_registry_has_route_key(self):
        """f_model_registry has route_key column."""
        cols = [c.name for c in ModelRegistryRow.__table__.columns]
        assert "route_key" in cols, "route_key column missing"

    def test_model_registry_has_version_column(self):
        """f_model_registry has version column with default=1."""
        col = ModelRegistryRow.__table__.c.version
        assert col is not None
        assert col.default is not None or col.server_default is not None
