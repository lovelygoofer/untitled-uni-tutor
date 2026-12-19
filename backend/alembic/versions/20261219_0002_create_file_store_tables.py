"""create stored_files and file_references tables

Shared content-addressed FileStore (#29), as described in
docs/specs/file-ingestion.md sections 4.1 and 4.2 and docs/STORAGE.md.

Downgrading drops the tables but leaves blob files under the storage folder
untouched; delete that folder by hand if you really want them gone.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-19

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "stored_files",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("detected_mime", sa.Text(), nullable=True),
        sa.Column("detected_kind", sa.Text(), nullable=False),
        sa.Column("storage_relpath", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "size_bytes >= 0", name=op.f("ck_stored_files_size_bytes_non_negative")
        ),
        sa.CheckConstraint("length(sha256) = 64", name=op.f("ck_stored_files_sha256_length")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_stored_files")),
        sa.UniqueConstraint("sha256", name=op.f("uq_stored_files_sha256")),
    )
    op.create_table(
        "file_references",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("file_id", sa.String(length=36), nullable=False),
        sa.Column("owner_type", sa.Text(), nullable=False),
        sa.Column("owner_id", sa.Text(), nullable=False),
        sa.Column("original_filename", sa.Text(), nullable=True),
        sa.Column("declared_mime", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["stored_files.id"],
            name=op.f("fk_file_references_file_id_stored_files"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_file_references")),
        sa.UniqueConstraint(
            "file_id", "owner_type", "owner_id", name="uq_file_references_owner"
        ),
    )
    with op.batch_alter_table("file_references", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_file_references_file_id"), ["file_id"], unique=False
        )
        batch_op.create_index(
            "idx_file_references_owner", ["owner_type", "owner_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("file_references", schema=None) as batch_op:
        batch_op.drop_index("idx_file_references_owner")
        batch_op.drop_index(batch_op.f("ix_file_references_file_id"))
    op.drop_table("file_references")
    op.drop_table("stored_files")
