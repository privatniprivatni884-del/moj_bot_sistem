"""extend f_model_registry for v1-4 + add catalog tables

Revision ID: edb5c5cffbe3
Revises: 4d04c089a8c7
Create Date: 2026-09-26 10:14:44.864353

"""
from typing import Sequence, Union

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

# revision identifiers, used by Alembic.
revision: str = 'edb5c5cffbe3'
down_revision: Union[str, Sequence[str], None] = '4d04c089a8c7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _enum_exists(conn, enum_name: str) -> bool:
    """Check if an enum type exists in PostgreSQL."""
    result = conn.execute(sa.text("""
        SELECT 1 FROM pg_type t
        JOIN pg_namespace n ON t.typnamespace = n.oid
        WHERE t.typname = :name AND n.nspname = 'father'
    """), {"name": enum_name})
    return result.scalar() is not None


def _create_enum_if_not_exists(conn, enum_name: str, *values: str) -> None:
    """Create enum type if it doesn't exist."""
    if not _enum_exists(conn, enum_name):
        enum_values = ", ".join(f"'{v}'" for v in values)
        conn.execute(sa.text(f"CREATE TYPE {enum_name} AS ENUM ({enum_values})"))


def upgrade() -> None:
    """Upgrade schema for SI-6/7-v1-4 Phase 1."""
    conn = op.get_bind()
    is_sqlite = conn.dialect.name == "sqlite"
    
    # SI-6/7 tables use PostgreSQL-specific types (Enum, Numeric, JSONB)
    # and are not part of core father/godfather schema.
    # Skip entirely on SQLite.
    if is_sqlite:
        return
    
    # Use PostgreSQL-specific types
    numeric_type = sa.Numeric(20, 10)
    json_type = postgresql.JSONB(astext_type=sa.Text()).with_variant(sa.JSON(), 'sqlite')
    
    # Create enum types if they don't exist
    _create_enum_if_not_exists(conn, 'trigger_type_enum', 'scheduled', 'manual', 'dry_run')
    _create_enum_if_not_exists(conn, 'discovery_status_enum', 'running', 'success', 'partial', 'failed', 'auth_unavailable', 'dry_run')
    _create_enum_if_not_exists(conn, 'lifecycle_state_enum', 'discovered', 'shadow', 'evaluated', 'inactive', 'canary', 'active', 'deprecated', 'failed')
    
    # Use PostgreSQL-specific types (now using existing enum types)
    trigger_type_enum = postgresql.ENUM('scheduled', 'manual', 'dry_run', name='trigger_type_enum', create_type=False)
    discovery_status_enum = postgresql.ENUM('running', 'success', 'partial', 'failed', 'auth_unavailable', 'dry_run', name='discovery_status_enum', create_type=False)
    lifecycle_state_enum = postgresql.ENUM('discovered', 'shadow', 'evaluated', 'inactive', 'canary', 'active', 'deprecated', 'failed', name='lifecycle_state_enum', create_type=False)
    
    # 1. Create new tables FIRST (before adding FKs that reference them)
    # 7. Create f_model_catalog table
    op.create_table('f_model_catalog',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('provider', sa.String(50), nullable=False),
        sa.Column('provider_model_id', sa.String(255), nullable=False),
        sa.Column('route_key', sa.String(64), nullable=False),
        sa.Column('name', sa.String(255), nullable=True),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('capabilities', json_type, nullable=True),
        sa.Column('modalities', json_type, nullable=True),
        sa.Column('supported_parameters', json_type, nullable=True),
        sa.Column('pricing_prompt', numeric_type, nullable=True),
        sa.Column('pricing_completion', numeric_type, nullable=True),
        sa.Column('api_expiration_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('first_seen_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('last_seen_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('is_eligible', sa.Boolean(), nullable=False, server_default='false'),
        sa.Column('eligibility_reason', sa.String(255), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider', 'provider_model_id', name='uq_f_model_catalog_provider_model'),
        schema='father'
    )
    op.create_index('ix_f_model_catalog_provider', 'f_model_catalog', ['provider'], unique=False, schema='father')
    op.create_index('ix_f_model_catalog_eligibility', 'f_model_catalog', ['is_eligible'], unique=False, schema='father')

    # 8. Create f_model_discovery_run table
    op.create_table('f_model_discovery_run',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('trigger_type', trigger_type_enum, nullable=False),
        sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('status', discovery_status_enum, nullable=False, server_default='running'),
        sa.Column('fetched', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('parsed', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('rejected', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('added', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('updated', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('unchanged', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('missing', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        schema='father'
    )
    op.create_index('ix_f_model_discovery_run_status', 'f_model_discovery_run', ['status'], unique=False, schema='father')
    op.create_index('ix_f_model_discovery_run_started', 'f_model_discovery_run', ['started_at'], unique=False, schema='father')

    # 9. Create f_model_lifecycle_event table
    op.create_table('f_model_lifecycle_event',
        sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('catalog_id', sa.Integer(), nullable=True),
        sa.Column('registry_id', sa.Integer(), nullable=True),
        sa.Column('from_state', lifecycle_state_enum, nullable=True),
        sa.Column('to_state', lifecycle_state_enum, nullable=False),
        sa.Column('actor', sa.String(100), nullable=True),
        sa.Column('reason', sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.ForeignKeyConstraint(['catalog_id'], ['father.f_model_catalog.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['registry_id'], ['father.f_model_registry.id'], ondelete='SET NULL'),
        schema='father'
    )
    op.create_index('ix_f_model_lifecycle_event_catalog', 'f_model_lifecycle_event', ['catalog_id'], unique=False, schema='father')
    op.create_index('ix_f_model_lifecycle_event_registry', 'f_model_lifecycle_event', ['registry_id'], unique=False, schema='father')
    op.create_index('ix_f_model_lifecycle_event_created', 'f_model_lifecycle_event', ['created_at'], unique=False, schema='father')

    # 1. Add new columns to f_model_registry
    op.add_column('f_model_registry',
        sa.Column('provider_model_id', sa.String(255), nullable=True),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('route_key', sa.String(64), nullable=True),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('catalog_id', sa.Integer(), nullable=True),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('lifecycle_state', sa.String(20), nullable=False, server_default='inactive'),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('source', sa.String(20), nullable=True),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('manual_override', sa.Boolean(), nullable=False, server_default='false'),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('manual_override_reason', sa.Text(), nullable=True),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('manual_override_actor', sa.String(100), nullable=True),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('manual_override_at', sa.DateTime(timezone=True), nullable=True),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('metadata_hash', sa.String(64), nullable=True),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('last_seen_at', sa.DateTime(timezone=True), nullable=True),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('version', sa.Integer(), nullable=False, server_default='1'),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('observed_latency_ms', sa.Integer(), nullable=True),
        schema='father')
    op.add_column('f_model_registry',
        sa.Column('observed_latency_source', sa.String(50), nullable=True),
        schema='father')

    # 2. Widen model_name from VARCHAR(100) to VARCHAR(255) (A37)
    op.alter_column('f_model_registry', 'model_name',
        existing_type=sa.String(100),
        type_=sa.String(255),
        schema='father')

    # 3. Add CHECK constraint for lifecycle_state (A15)
    op.create_check_constraint(
        'ck_f_model_registry_lifecycle_state',
        'f_model_registry',
        "lifecycle_state IN ('discovered','shadow','evaluated','inactive','canary','active','deprecated','failed')",
        schema='father'
    )

    # 4. Add unique constraint on route_key
    op.create_unique_constraint('uq_f_model_registry_route_key', 'f_model_registry', ['route_key'], schema='father')

    # 5. Add ForeignKey for catalog_id (references new f_model_catalog table)
    op.create_foreign_key(
        'fk_f_model_registry_catalog_id',
        'f_model_registry', 'f_model_catalog',
        ['catalog_id'], ['id'],
        source_schema='father', referent_schema='father',
        ondelete='SET NULL'
    )

    # 6. Add indexes for f_model_registry
    op.create_index('ix_f_model_registry_provider', 'f_model_registry', ['provider'], unique=False, schema='father')
    op.create_index('ix_f_model_registry_lifecycle', 'f_model_registry', ['lifecycle_state'], unique=False, schema='father')
    op.create_index('ix_f_model_registry_active_lifecycle', 'f_model_registry', ['is_active', 'lifecycle_state'], unique=False, schema='father')

    # 10. Backfill existing rows: provider='groq', provider_model_id=model_name, lifecycle_state='active' for is_active=true
    # Use md5 (built-in) for route_key generation since pgcrypto may not be available
    op.execute("""
        UPDATE father.f_model_registry
        SET provider = 'groq',
            provider_model_id = model_name,
            lifecycle_state = CASE WHEN is_active THEN 'active' ELSE 'inactive' END,
            source = 'manual',
            route_key = md5('groq:' || model_name)
        WHERE provider IS NULL
    """)


def downgrade() -> None:
    """Downgrade schema."""
    # Drop indexes
    op.drop_index('ix_f_model_lifecycle_event_created', table_name='f_model_lifecycle_event', schema='father')
    op.drop_index('ix_f_model_lifecycle_event_registry', table_name='f_model_lifecycle_event', schema='father')
    op.drop_index('ix_f_model_lifecycle_event_catalog', table_name='f_model_lifecycle_event', schema='father')
    op.drop_index('ix_f_model_discovery_run_started', table_name='f_model_discovery_run', schema='father')
    op.drop_index('ix_f_model_discovery_run_status', table_name='f_model_discovery_run', schema='father')
    op.drop_index('ix_f_model_catalog_eligibility', table_name='f_model_catalog', schema='father')
    op.drop_index('ix_f_model_catalog_provider', table_name='f_model_catalog', schema='father')
    op.drop_index('ix_f_model_registry_active_lifecycle', table_name='f_model_registry', schema='father')
    op.drop_index('ix_f_model_registry_lifecycle', table_name='f_model_registry', schema='father')
    op.drop_index('ix_f_model_registry_provider', table_name='f_model_registry', schema='father')

    # Drop tables
    op.drop_table('f_model_lifecycle_event', schema='father')
    op.drop_table('f_model_discovery_run', schema='father')
    op.drop_table('f_model_catalog', schema='father')

    # Drop constraints and columns from f_model_registry
    op.drop_constraint('fk_f_model_registry_catalog_id', 'f_model_registry', schema='father', type_='foreignkey')
    op.drop_constraint('uq_f_model_registry_route_key', 'f_model_registry', schema='father', type_='unique')
    op.drop_constraint('ck_f_model_registry_lifecycle_state', 'f_model_registry', schema='father', type_='check')

    op.drop_column('f_model_registry', 'observed_latency_source', schema='father')
    op.drop_column('f_model_registry', 'observed_latency_ms', schema='father')
    op.drop_column('f_model_registry', 'version', schema='father')
    op.drop_column('f_model_registry', 'last_seen_at', schema='father')
    op.drop_column('f_model_registry', 'metadata_hash', schema='father')
    op.drop_column('f_model_registry', 'manual_override_at', schema='father')
    op.drop_column('f_model_registry', 'manual_override_actor', schema='father')
    op.drop_column('f_model_registry', 'manual_override_reason', schema='father')
    op.drop_column('f_model_registry', 'manual_override', schema='father')
    op.drop_column('f_model_registry', 'source', schema='father')
    op.drop_column('f_model_registry', 'lifecycle_state', schema='father')
    op.drop_column('f_model_registry', 'catalog_id', schema='father')
    op.drop_column('f_model_registry', 'route_key', schema='father')
    op.drop_column('f_model_registry', 'provider_model_id', schema='father')

    # Widen model_name back to VARCHAR(100)
    op.alter_column('f_model_registry', 'model_name',
        existing_type=sa.String(255),
        type_=sa.String(100),
        schema='father')