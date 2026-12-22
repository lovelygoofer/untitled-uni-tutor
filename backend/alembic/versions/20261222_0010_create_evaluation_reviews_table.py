"""create evaluation_reviews table

Append-only review actions on AI-assisted evaluations (accepted, challenged,
dismissed; docs/specs/grading.md sections 5 and 10). The evaluation itself is
never changed by a review. RESTRICT foreign key (decision G10) so reviews are
never erased by a cascade. A new table only; existing data is untouched.

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-22 18:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "evaluation_reviews",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("evaluation_id", sa.String(length=36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("previous_state", sa.Text(), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("item_challenges_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "action IN ('accepted', 'challenged', 'dismissed')",
            name=op.f("ck_evaluation_reviews_action"),
        ),
        sa.CheckConstraint(
            "previous_state IN ('unreviewed', 'accepted', 'challenged', 'dismissed')",
            name=op.f("ck_evaluation_reviews_previous_state"),
        ),
        sa.ForeignKeyConstraint(
            ["evaluation_id"],
            ["evaluations.id"],
            name=op.f("fk_evaluation_reviews_evaluation_id_evaluations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluation_reviews")),
        sa.UniqueConstraint("sequence", name="uq_evaluation_reviews_sequence"),
    )
    with op.batch_alter_table("evaluation_reviews", schema=None) as batch_op:
        batch_op.create_index(
            "idx_evaluation_reviews_evaluation", ["evaluation_id", "sequence"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("evaluation_reviews", schema=None) as batch_op:
        batch_op.drop_index("idx_evaluation_reviews_evaluation")

    op.drop_table("evaluation_reviews")
