"""create extractions and extraction_blocks tables

Tier-1 document extraction (#30), docs/specs/file-ingestion.md section 4 and
docs/EXTRACTION.md. Two columns go beyond the spec's list: metadata_json
(document metadata) and fingerprint (reuse of identical work).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-19

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "extractions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("file_id", sa.String(length=36), nullable=False),
        sa.Column("parser", sa.Text(), nullable=False),
        sa.Column("parser_version", sa.Text(), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=True),
        sa.Column("pages_with_text", sa.Integer(), nullable=True),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column("completeness", sa.Float(), nullable=True),
        sa.Column("recognition_confidence_raw", sa.Float(), nullable=True),
        sa.Column("recognition_confidence_source", sa.Text(), nullable=True),
        sa.Column("warnings_json", sa.JSON(), nullable=False),
        sa.Column("settings_json", sa.JSON(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("external_processing_json", sa.JSON(), nullable=True),
        sa.Column("based_on_extraction_id", sa.String(length=36), nullable=True),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["based_on_extraction_id"],
            ["extractions.id"],
            name=op.f("fk_extractions_based_on_extraction_id_extractions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["stored_files.id"],
            name=op.f("fk_extractions_file_id_stored_files"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extractions")),
    )
    with op.batch_alter_table("extractions", schema=None) as batch_op:
        batch_op.create_index("idx_extractions_file_created", ["file_id", "created_at"], unique=False)
        batch_op.create_index(
            "idx_extractions_file_fingerprint", ["file_id", "fingerprint"], unique=False
        )

    op.create_table(
        "extraction_blocks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("extraction_id", sa.String(length=36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("block_type", sa.Text(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("location_json", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("attrs_json", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(
            ["extraction_id"],
            ["extractions.id"],
            name=op.f("fk_extraction_blocks_extraction_id_extractions"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_extraction_blocks")),
        sa.UniqueConstraint("extraction_id", "sequence", name="uq_extraction_blocks_sequence"),
    )


def downgrade() -> None:
    op.drop_table("extraction_blocks")
    with op.batch_alter_table("extractions", schema=None) as batch_op:
        batch_op.drop_index("idx_extractions_file_fingerprint")
        batch_op.drop_index("idx_extractions_file_created")
    op.drop_table("extractions")
