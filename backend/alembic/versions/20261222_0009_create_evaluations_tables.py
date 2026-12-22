"""create evaluations and evaluation_items tables

AI-assisted assignment evaluations (docs/specs/grading.md section 5). Each
evaluation is an immutable record; reassessments are new rows that point to the
evaluation they replace. Foreign keys use RESTRICT (decision G10) so evaluations
are never erased by a cascade. New tables only; existing data is untouched.

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-22 16:00:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "evaluations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("submission_id", sa.String(length=36), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("basis_rubric", sa.Boolean(), nullable=False),
        sa.Column("basis_solution", sa.Boolean(), nullable=False),
        sa.Column("basis_independent", sa.Boolean(), nullable=False),
        sa.Column("provisional", sa.Boolean(), nullable=False),
        sa.Column("provisional_reasons_json", sa.JSON(), nullable=False),
        sa.Column("notes_json", sa.JSON(), nullable=False),
        sa.Column("source_confidence", sa.Text(), nullable=True),
        sa.Column("model_confidence", sa.Text(), nullable=True),
        sa.Column("confidence", sa.Text(), nullable=True),
        sa.Column("total_marks", sa.Float(), nullable=True),
        sa.Column("max_marks", sa.Float(), nullable=True),
        sa.Column("verdict_summary_json", sa.JSON(), nullable=True),
        sa.Column("summary_md", sa.Text(), nullable=True),
        sa.Column("strengths_json", sa.JSON(), nullable=False),
        sa.Column("improvements_json", sa.JSON(), nullable=False),
        sa.Column("structure_json", sa.JSON(), nullable=False),
        sa.Column("structure_source", sa.Text(), nullable=False),
        sa.Column("inputs_json", sa.JSON(), nullable=False),
        sa.Column("packet_hash", sa.Text(), nullable=True),
        sa.Column("context_note", sa.Text(), nullable=True),
        sa.Column("supersedes_evaluation_id", sa.String(length=36), nullable=True),
        sa.Column("reassessment_reason", sa.Text(), nullable=True),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column("provider_kind", sa.Text(), nullable=True),
        sa.Column("model", sa.Text(), nullable=True),
        sa.Column("operation_ids_json", sa.JSON(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("error_code", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("validation_errors_json", sa.JSON(), nullable=True),
        sa.Column("raw_output", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "mode IN ('rubric_based', 'provisional')", name=op.f("ck_evaluations_mode")
        ),
        sa.CheckConstraint("state IN ('completed', 'failed')", name=op.f("ck_evaluations_state")),
        sa.CheckConstraint(
            "total_marks IS NULL OR (total_marks >= 0 AND max_marks IS NOT NULL "
            "AND total_marks <= max_marks)",
            name=op.f("ck_evaluations_total_within_max"),
        ),
        sa.ForeignKeyConstraint(
            ["submission_id"],
            ["submissions.id"],
            name=op.f("fk_evaluations_submission_id_submissions"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["supersedes_evaluation_id"],
            ["evaluations.id"],
            name=op.f("fk_evaluations_supersedes_evaluation_id_evaluations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluations")),
    )
    with op.batch_alter_table("evaluations", schema=None) as batch_op:
        batch_op.create_index(
            "idx_evaluations_submission_created", ["submission_id", "created_at"], unique=False
        )

    op.create_table(
        "evaluation_items",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("evaluation_id", sa.String(length=36), nullable=False),
        sa.Column("sequence", sa.Integer(), nullable=False),
        sa.Column("key", sa.Text(), nullable=False),
        sa.Column("question_key", sa.Text(), nullable=False),
        sa.Column("part_key", sa.Text(), nullable=True),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("graded", sa.Boolean(), nullable=False),
        sa.Column("verdict", sa.Text(), nullable=True),
        sa.Column("marks", sa.Float(), nullable=True),
        sa.Column("max_marks", sa.Float(), nullable=True),
        sa.Column("answer_found", sa.Boolean(), nullable=True),
        sa.Column("rationale_md", sa.Text(), nullable=True),
        sa.Column("correct_aspects_json", sa.JSON(), nullable=False),
        sa.Column("issues_json", sa.JSON(), nullable=False),
        sa.Column("criteria_json", sa.JSON(), nullable=False),
        sa.Column("solution_comparison", sa.Text(), nullable=True),
        sa.Column("references_json", sa.JSON(), nullable=False),
        sa.Column("strengths_json", sa.JSON(), nullable=False),
        sa.Column("improvements_json", sa.JSON(), nullable=False),
        sa.Column("model_confidence", sa.Text(), nullable=True),
        sa.Column("uncertainty_md", sa.Text(), nullable=True),
        sa.Column("ambiguous_question", sa.Boolean(), nullable=False),
        sa.Column("suspected_instructions", sa.Boolean(), nullable=False),
        sa.Column("alternative_method", sa.Boolean(), nullable=False),
        sa.Column("operation_id", sa.String(length=36), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=True),
        sa.CheckConstraint("level IN ('question', 'part')", name=op.f("ck_evaluation_items_level")),
        sa.CheckConstraint(
            "marks IS NULL OR (marks >= 0 AND max_marks IS NOT NULL AND marks <= max_marks)",
            name=op.f("ck_evaluation_items_marks_within_max"),
        ),
        sa.ForeignKeyConstraint(
            ["evaluation_id"],
            ["evaluations.id"],
            name=op.f("fk_evaluation_items_evaluation_id_evaluations"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_evaluation_items")),
    )
    with op.batch_alter_table("evaluation_items", schema=None) as batch_op:
        batch_op.create_index(
            "idx_evaluation_items_evaluation", ["evaluation_id", "sequence"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("evaluation_items", schema=None) as batch_op:
        batch_op.drop_index("idx_evaluation_items_evaluation")

    op.drop_table("evaluation_items")
    with op.batch_alter_table("evaluations", schema=None) as batch_op:
        batch_op.drop_index("idx_evaluations_submission_created")

    op.drop_table("evaluations")
