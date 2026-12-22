"""create ai_operations table

One metadata row per AI request (docs/specs/ai-integrations.md section 8): task,
provider, model, limits, outcome and normalized error kind, token counts, timing
and an optional cost estimate. Prompts, documents, generated text and API keys are
never stored. A new table only; existing data is untouched.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-22 13:40:00.000000

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "ai_operations",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("task", sa.Text(), nullable=False),
        sa.Column("feature_ref", sa.Text(), nullable=True),
        sa.Column("provider_kind", sa.Text(), nullable=True),
        sa.Column("is_local", sa.Boolean(), nullable=True),
        sa.Column("model_requested", sa.Text(), nullable=True),
        sa.Column("model_served", sa.Text(), nullable=True),
        sa.Column("settings_json", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("finished_at", sa.DateTime(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("outcome", sa.Text(), nullable=False),
        sa.Column("error_kind", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("stop_reason", sa.Text(), nullable=True),
        sa.Column("stop_reason_raw", sa.Text(), nullable=True),
        sa.Column("provider_request_id", sa.Text(), nullable=True),
        sa.Column("input_tokens", sa.Integer(), nullable=True),
        sa.Column("output_tokens", sa.Integer(), nullable=True),
        sa.Column("usage_json", sa.JSON(), nullable=True),
        sa.Column("cost_estimate", sa.Float(), nullable=True),
        sa.Column("cost_currency", sa.Text(), nullable=True),
        sa.Column("price_table_version", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "(outcome = 'failed') = (error_kind IS NOT NULL)",
            name=op.f("ck_ai_operations_error_kind_iff_failed"),
        ),
        sa.CheckConstraint(
            "outcome IN ('succeeded', 'failed')", name=op.f("ck_ai_operations_outcome_valid")
        ),
        sa.CheckConstraint(
            "(cost_estimate IS NULL) = (cost_currency IS NULL)",
            name=op.f("ck_ai_operations_cost_has_currency"),
        ),
        sa.CheckConstraint(
            "input_tokens IS NULL OR input_tokens >= 0",
            name=op.f("ck_ai_operations_input_tokens_valid"),
        ),
        sa.CheckConstraint(
            "latency_ms IS NULL OR latency_ms >= 0",
            name=op.f("ck_ai_operations_latency_non_negative"),
        ),
        sa.CheckConstraint(
            "output_tokens IS NULL OR output_tokens >= 0",
            name=op.f("ck_ai_operations_output_tokens_valid"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_ai_operations")),
    )
    with op.batch_alter_table("ai_operations", schema=None) as batch_op:
        batch_op.create_index("idx_ai_operations_started", ["started_at"], unique=False)
        batch_op.create_index(
            "idx_ai_operations_task_started", ["task", "started_at"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("ai_operations", schema=None) as batch_op:
        batch_op.drop_index("idx_ai_operations_task_started")
        batch_op.drop_index("idx_ai_operations_started")

    op.drop_table("ai_operations")
