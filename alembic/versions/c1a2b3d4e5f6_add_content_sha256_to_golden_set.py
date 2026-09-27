"""add content_sha256 to f_golden_set_metadata

Revision ID: c1a2b3d4e5f6
Revises: edb5c5cffbe3
Create Date: 2026-09-26 22:05:00.000000

SI-6/7-v1-4 §7.2 / A21: every shadow and evaluation run records the resolved
golden_set_version_id together with the SHA-256 of the exact case set that was
loaded. Promotion is blocked unless the recomputed hash matches the stored one.
"""
from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c1a2b3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "edb5c5cffbe3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Store the SHA-256 of the exact case set on the version row."""
    op.add_column(
        "f_golden_set_metadata",
        sa.Column(
            "content_sha256",
            sa.String(64),
            nullable=True,
            comment="SHA-256 over the canonical UTF-8 serialization of the case set",
        ),
    )
    op.create_index(
        "ix_f_golden_set_metadata_content_sha256",
        "f_golden_set_metadata",
        ["content_sha256"],
    )


def downgrade() -> None:
    """Drop the content hash column and its index."""
    op.drop_index("ix_f_golden_set_metadata_content_sha256", "f_golden_set_metadata")
    op.drop_column("f_golden_set_metadata", "content_sha256")
