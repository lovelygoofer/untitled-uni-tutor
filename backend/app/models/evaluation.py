"""AI-assisted assignment evaluations (docs/specs/grading.md section 5).

An evaluation is an immutable academic record: it is written once and never
updated. A reassessment is a new row that points to the evaluation it replaces
(``supersedes_evaluation_id``). Failed attempts are kept with ``state = failed``
and their error, and never count as results.

Foreign keys use ``RESTRICT`` (decision G10): deleting a submission, assignment
or course that has evaluations fails at the database level instead of silently
erasing them. The course and assignment delete endpoints ask for explicit
confirmation and then remove evaluations themselves, with an audit event.

Totals, provisional status and confidence are computed by code, never taken
from the model. Prompts and documents are not stored here or in
``ai_operations``; only the resulting feedback and references to the inputs
(resource, file and extraction IDs) are.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime, utc_now


def _new_id() -> str:
    return str(uuid.uuid4())


class Evaluation(Base):
    __tablename__ = "evaluations"
    __table_args__ = (
        Index("idx_evaluations_submission_created", "submission_id", "created_at"),
        CheckConstraint("state IN ('completed', 'failed')", name="state"),
        CheckConstraint("mode IN ('rubric_based', 'provisional')", name="mode"),
        CheckConstraint(
            "total_marks IS NULL OR (total_marks >= 0 AND max_marks IS NOT NULL "
            "AND total_marks <= max_marks)",
            name="total_within_max",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    submission_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("submissions.id", ondelete="RESTRICT")
    )
    state: Mapped[str] = mapped_column(Text)  # completed / failed
    mode: Mapped[str] = mapped_column(Text)  # rubric_based / provisional
    # What the evaluation relied on (spec §5): an official rubric, an official
    # solution, and/or the model's independent reasoning.
    basis_rubric: Mapped[bool] = mapped_column(Boolean, default=False)
    basis_solution: Mapped[bool] = mapped_column(Boolean, default=False)
    basis_independent: Mapped[bool] = mapped_column(Boolean, default=True)
    provisional: Mapped[bool] = mapped_column(Boolean, default=True)
    provisional_reasons: Mapped[list[dict[str, Any]]] = mapped_column(
        "provisional_reasons_json", JSON, default=list
    )
    notes: Mapped[list[dict[str, Any]]] = mapped_column("notes_json", JSON, default=list)
    source_confidence: Mapped[str | None] = mapped_column(Text)  # high / medium / low
    model_confidence: Mapped[str | None] = mapped_column(Text)
    confidence: Mapped[str | None] = mapped_column(Text)  # the lower of the two
    total_marks: Mapped[float | None] = mapped_column(Float)
    max_marks: Mapped[float | None] = mapped_column(Float)
    verdict_summary: Mapped[dict[str, int] | None] = mapped_column("verdict_summary_json", JSON)
    summary_md: Mapped[str | None] = mapped_column(Text)
    strengths: Mapped[list[dict[str, Any]]] = mapped_column("strengths_json", JSON, default=list)
    improvements: Mapped[list[dict[str, Any]]] = mapped_column(
        "improvements_json", JSON, default=list
    )
    # The question structure graded against, and where it came from
    # (user / previous_evaluation / none).
    structure: Mapped[list[dict[str, Any]]] = mapped_column("structure_json", JSON, default=list)
    structure_source: Mapped[str] = mapped_column(Text, default="none")
    # References to the inputs: submission files and extractions, instructions,
    # rubric, solution and course resources used. IDs and labels only.
    inputs: Mapped[dict[str, Any]] = mapped_column("inputs_json", JSON, default=dict)
    packet_hash: Mapped[str | None] = mapped_column(Text)  # SHA-256 of the grading inputs
    context_note: Mapped[str | None] = mapped_column(Text)
    supersedes_evaluation_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("evaluations.id", ondelete="RESTRICT")
    )
    reassessment_reason: Mapped[str | None] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    provider_kind: Mapped[str | None] = mapped_column(Text)
    model: Mapped[str | None] = mapped_column(Text)
    operation_ids: Mapped[list[str]] = mapped_column("operation_ids_json", JSON, default=list)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    # Failed attempts only: the normalized error, validation errors and the
    # (truncated) model output that failed validation, for debugging.
    error_code: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)
    validation_errors: Mapped[list[str] | None] = mapped_column("validation_errors_json", JSON)
    raw_output: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class EvaluationItem(Base):
    """One graded question or part. Question rows of a question with parts hold
    the code-computed sum of their parts; part rows hold the model's grading."""

    __tablename__ = "evaluation_items"
    __table_args__ = (
        Index("idx_evaluation_items_evaluation", "evaluation_id", "sequence"),
        CheckConstraint("level IN ('question', 'part')", name="level"),
        CheckConstraint(
            "marks IS NULL OR (marks >= 0 AND max_marks IS NOT NULL AND marks <= max_marks)",
            name="marks_within_max",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    evaluation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("evaluations.id", ondelete="RESTRICT")
    )
    sequence: Mapped[int] = mapped_column(Integer)
    key: Mapped[str] = mapped_column(Text)  # "2" or "2.b"
    question_key: Mapped[str] = mapped_column(Text)
    part_key: Mapped[str | None] = mapped_column(Text)
    level: Mapped[str] = mapped_column(Text)
    graded: Mapped[bool] = mapped_column(Boolean, default=True)  # False: a sum of parts
    verdict: Mapped[str | None] = mapped_column(Text)
    marks: Mapped[float | None] = mapped_column(Float)
    max_marks: Mapped[float | None] = mapped_column(Float)
    answer_found: Mapped[bool | None] = mapped_column(Boolean)
    rationale_md: Mapped[str | None] = mapped_column(Text)
    correct_aspects: Mapped[list[str]] = mapped_column("correct_aspects_json", JSON, default=list)
    issues: Mapped[list[dict[str, Any]]] = mapped_column("issues_json", JSON, default=list)
    criteria: Mapped[list[dict[str, Any]]] = mapped_column("criteria_json", JSON, default=list)
    solution_comparison: Mapped[str | None] = mapped_column(Text)
    references: Mapped[list[dict[str, Any]]] = mapped_column("references_json", JSON, default=list)
    strengths: Mapped[list[str]] = mapped_column("strengths_json", JSON, default=list)
    improvements: Mapped[list[str]] = mapped_column("improvements_json", JSON, default=list)
    model_confidence: Mapped[str | None] = mapped_column(Text)
    uncertainty_md: Mapped[str | None] = mapped_column(Text)
    ambiguous_question: Mapped[bool] = mapped_column(Boolean, default=False)
    suspected_instructions: Mapped[bool] = mapped_column(Boolean, default=False)
    alternative_method: Mapped[bool] = mapped_column(Boolean, default=False)
    operation_id: Mapped[str | None] = mapped_column(String(36))
    attempts: Mapped[int | None] = mapped_column(Integer)


class EvaluationReview(Base):
    """What the user did with an evaluation (spec §5, §10). Append-only.

    The evaluation itself is never changed by a review: its review state is the
    action of its most recent review (``unreviewed`` when it has none).
    ``sequence`` orders all reviews (across evaluations) deterministically, which
    the latest-accepted rule relies on.
    """

    __tablename__ = "evaluation_reviews"
    __table_args__ = (
        Index("idx_evaluation_reviews_evaluation", "evaluation_id", "sequence"),
        UniqueConstraint("sequence", name="uq_evaluation_reviews_sequence"),
        CheckConstraint("action IN ('accepted', 'challenged', 'dismissed')", name="action"),
        CheckConstraint(
            "previous_state IN ('unreviewed', 'accepted', 'challenged', 'dismissed')",
            name="previous_state",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    evaluation_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("evaluations.id", ondelete="RESTRICT")
    )
    sequence: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(Text)
    previous_state: Mapped[str] = mapped_column(Text)
    comment: Mapped[str | None] = mapped_column(Text)
    # [{"item_key": "1.b", "argument": "..."}] for challenges of specific items.
    item_challenges: Mapped[list[dict[str, Any]]] = mapped_column(
        "item_challenges_json", JSON, default=list
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
