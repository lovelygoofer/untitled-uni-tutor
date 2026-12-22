"""create resource_summaries table

Generated summaries of course resources, stored apart from the material itself
(the resource, its file and its extraction are never changed). Each regeneration
adds a row. A new table only; existing data is untouched.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-22 15:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "resource_summaries",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("resource_id", sa.String(length=36), nullable=False),
        sa.Column("extraction_id", sa.String(length=36), nullable=True),
        sa.Column("extraction_status", sa.Text(), nullable=False),
        sa.Column("source_partial", sa.Boolean(), nullable=False),
        sa.Column("source_char_count", sa.Integer(), nullable=False),
        sa.Column("chunk_count", sa.Integer(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("provider_kind", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("operation_ids_json", sa.JSON(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "chunk_count >= 1", name=op.f("ck_resource_summaries_chunk_count_positive")
        ),
        sa.CheckConstraint("length(text) > 0", name=op.f("ck_resource_summaries_text_not_empty")),
        sa.ForeignKeyConstraint(
            ["extraction_id"],
            ["extractions.id"],
            name=op.f("fk_resource_summaries_extraction_id_extractions"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["resource_id"],
            ["resources.id"],
            name=op.f("fk_resource_summaries_resource_id_resources"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resource_summaries")),
    )
    with op.batch_alter_table("resource_summaries", schema=None) as batch_op:
        batch_op.create_index(
            "idx_resource_summaries_resource_created", ["resource_id", "created_at"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("resource_summaries", schema=None) as batch_op:
        batch_op.drop_index("idx_resource_summaries_resource_created")

    op.drop_table("resource_summaries")
