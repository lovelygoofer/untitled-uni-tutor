"""add sequence columns to resources

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-21 08:36:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("resources", schema=None) as batch_op:
        batch_op.add_column(sa.Column("sequence_number", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("sequence_source", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("resources", schema=None) as batch_op:
        batch_op.drop_column("sequence_source")
        batch_op.drop_column("sequence_number")
