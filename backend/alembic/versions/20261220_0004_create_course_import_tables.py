"""create course import tables

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-20 09:57:25.863244

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "assignments",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=False),
        sa.Column("syllabus_item_id", sa.String(length=36), nullable=True),
        sa.Column("provider_key", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=True),
        sa.Column("sequence_number", sa.Integer(), nullable=True),
        sa.Column("original_deadline", sa.Text(), nullable=True),
        sa.Column("personal_deadline", sa.DateTime(), nullable=True),
        sa.Column("problem_resource_id", sa.String(length=36), nullable=True),
        sa.Column("solution_resource_id", sa.String(length=36), nullable=True),
        sa.Column("pairing_source", sa.Text(), nullable=True),
        sa.Column("needs_review", sa.Boolean(), nullable=False),
        sa.Column("completion_status", sa.Text(), nullable=False),
        sa.Column("completed_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["course_id"],
            ["courses.id"],
            name=op.f("fk_assignments_course_id_courses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["problem_resource_id"],
            ["resources.id"],
            name=op.f("fk_assignments_problem_resource_id_resources"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["solution_resource_id"],
            ["resources.id"],
            name=op.f("fk_assignments_solution_resource_id_resources"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["syllabus_item_id"],
            ["syllabus_items.id"],
            name=op.f("fk_assignments_syllabus_item_id_syllabus_items"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_assignments")),
        sa.UniqueConstraint("course_id", "provider_key", name="uq_assignments_course_key"),
    )
    with op.batch_alter_table("assignments", schema=None) as batch_op:
        batch_op.create_index("idx_assignments_course", ["course_id"], unique=False)

    op.create_table(
        "courses",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("provider_course_uid", sa.Text(), nullable=False),
        sa.Column("course_number", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("term", sa.Text(), nullable=True),
        sa.Column("year", sa.Text(), nullable=True),
        sa.Column("level", sa.Text(), nullable=True),
        sa.Column("instructors_json", sa.JSON(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("original_url", sa.Text(), nullable=False),
        sa.Column("license_url", sa.Text(), nullable=True),
        sa.Column("license_raw", sa.Text(), nullable=True),
        sa.Column("attribution_text", sa.Text(), nullable=True),
        sa.Column("source_metadata_json", sa.JSON(), nullable=False),
        sa.Column("imported_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_courses")),
        sa.UniqueConstraint("provider", "provider_course_uid", name="uq_courses_provider_uid"),
    )
    op.create_table(
        "resources",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=False),
        sa.Column("syllabus_item_id", sa.String(length=36), nullable=True),
        sa.Column("assignment_id", sa.String(length=36), nullable=True),
        sa.Column("provider_uid", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("category_source", sa.Text(), nullable=False),
        sa.Column("learning_resource_types_json", sa.JSON(), nullable=False),
        sa.Column("original_url", sa.Text(), nullable=True),
        sa.Column("source_file_url", sa.Text(), nullable=True),
        sa.Column("external_urls_json", sa.JSON(), nullable=False),
        sa.Column("expected_size_bytes", sa.Integer(), nullable=True),
        sa.Column("expected_mime_type", sa.Text(), nullable=True),
        sa.Column("size_bytes", sa.Integer(), nullable=True),
        sa.Column("sha256", sa.String(length=64), nullable=True),
        sa.Column("download_status", sa.Text(), nullable=False),
        sa.Column("download_error", sa.Text(), nullable=True),
        sa.Column("rights_class", sa.Text(), nullable=False),
        sa.Column("rights_source", sa.Text(), nullable=True),
        sa.Column("license_name", sa.Text(), nullable=True),
        sa.Column("license_url", sa.Text(), nullable=True),
        sa.Column("license_raw", sa.Text(), nullable=True),
        sa.Column("attribution_raw", sa.Text(), nullable=True),
        sa.Column("attribution_text", sa.Text(), nullable=True),
        sa.Column("file_id", sa.String(length=36), nullable=True),
        sa.Column("source_metadata_json", sa.JSON(), nullable=False),
        sa.Column("source_hash", sa.String(length=64), nullable=True),
        sa.Column("overrides_json", sa.JSON(), nullable=False),
        sa.Column("needs_review", sa.Boolean(), nullable=False),
        sa.Column("removed_upstream", sa.Boolean(), nullable=False),
        sa.Column("last_seen_run_id", sa.String(length=36), nullable=True),
        sa.Column("retrieved_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["assignment_id"],
            ["assignments.id"],
            name=op.f("fk_resources_assignment_id_assignments"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["course_id"],
            ["courses.id"],
            name=op.f("fk_resources_course_id_courses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["file_id"],
            ["stored_files.id"],
            name=op.f("fk_resources_file_id_stored_files"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["syllabus_item_id"],
            ["syllabus_items.id"],
            name=op.f("fk_resources_syllabus_item_id_syllabus_items"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_resources")),
        sa.UniqueConstraint("course_id", "provider_uid", name="uq_resources_course_uid"),
    )
    with op.batch_alter_table("resources", schema=None) as batch_op:
        batch_op.create_index(
            "idx_resources_course_category", ["course_id", "category"], unique=False
        )

    op.create_table(
        "import_runs",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=True),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("source_ref", sa.Text(), nullable=False),
        sa.Column("provider_course_uid", sa.Text(), nullable=True),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("progress_json", sa.JSON(), nullable=False),
        sa.Column("source_etag", sa.Text(), nullable=True),
        sa.Column("source_last_modified", sa.Text(), nullable=True),
        sa.Column("report_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(
            ["course_id"],
            ["courses.id"],
            name=op.f("fk_import_runs_course_id_courses"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_import_runs")),
    )
    with op.batch_alter_table("import_runs", schema=None) as batch_op:
        batch_op.create_index(
            "idx_import_runs_course_started", ["course_id", "started_at"], unique=False
        )

    op.create_table(
        "syllabus_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("course_id", sa.String(length=36), nullable=False),
        sa.Column("parent_id", sa.String(length=36), nullable=True),
        sa.Column("provider_uid", sa.Text(), nullable=False),
        sa.Column("item_type", sa.Text(), nullable=False),
        sa.Column("ocw_type", sa.Text(), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("sequence_number", sa.Integer(), nullable=True),
        sa.Column("sequence_source", sa.Text(), nullable=True),
        sa.Column("source_url", sa.Text(), nullable=True),
        sa.Column("original_deadline", sa.Text(), nullable=True),
        sa.Column("original_due_text", sa.Text(), nullable=True),
        sa.Column("original_due_session", sa.Text(), nullable=True),
        sa.Column("personal_scheduled_date", sa.Text(), nullable=True),
        sa.Column("completion_status", sa.Text(), nullable=False),
        sa.Column("source_metadata_json", sa.JSON(), nullable=False),
        sa.Column("source_hash", sa.String(length=64), nullable=True),
        sa.Column("overrides_json", sa.JSON(), nullable=False),
        sa.Column("needs_review", sa.Boolean(), nullable=False),
        sa.Column("removed_upstream", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["course_id"],
            ["courses.id"],
            name=op.f("fk_syllabus_items_course_id_courses"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["parent_id"],
            ["syllabus_items.id"],
            name=op.f("fk_syllabus_items_parent_id_syllabus_items"),
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_syllabus_items")),
        sa.UniqueConstraint("course_id", "provider_uid", name="uq_syllabus_items_course_uid"),
    )
    with op.batch_alter_table("syllabus_items", schema=None) as batch_op:
        batch_op.create_index(
            "idx_syllabus_course_sequence", ["course_id", "sequence_number"], unique=False
        )



def downgrade() -> None:
    # Children first; assignments and resources reference each other, and SQLite
    # only checks references on DELETE, which is a no-op for the tables dropped here.
    op.drop_index("idx_assignments_course", table_name="assignments")
    op.drop_table("assignments")
    op.drop_index("idx_resources_course_category", table_name="resources")
    op.drop_table("resources")
    op.drop_index("idx_syllabus_course_sequence", table_name="syllabus_items")
    op.drop_table("syllabus_items")
    op.drop_index("idx_import_runs_course_started", table_name="import_runs")
    op.drop_table("import_runs")
    op.drop_table("courses")
