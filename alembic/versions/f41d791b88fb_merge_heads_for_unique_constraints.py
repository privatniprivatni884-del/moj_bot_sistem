"""merge heads for unique constraints

Revision ID: f41d791b88fb
Revises: 0f89748b85a3, a61f2fa09481
Create Date: 2026-10-06 22:37:34.964762

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f41d791b88fb'
down_revision: Union[str, Sequence[str], None] = ('0f89748b85a3', 'a61f2fa09481')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
