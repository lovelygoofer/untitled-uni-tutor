"""Evaluations are academic records and are never erased by a cascade (G10).

Their foreign keys use RESTRICT, so deleting a course or a user-created
assignment that has evaluations would fail in the database. The delete
endpoints call ``remove_evaluations`` first: without explicit confirmation it
refuses with ``has_evaluations`` (409); with it, the evaluations are deleted on
purpose, together with their items and reviews, and an audit event records how
many (without their content).
"""

from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.audit_event import AuditEvent
from app.models.course import Assignment
from app.models.evaluation import Evaluation, EvaluationItem, EvaluationReview
from app.models.submission import Submission


def remove_evaluations(
    db: Session, *, assignment_ids: list[str], confirmed: bool, entity_type: str, entity_id: str
) -> int:
    """Delete the evaluations of these assignments' submissions if ``confirmed``;
    otherwise refuse when there are any. Returns how many were deleted."""
    rows = db.scalars(
        select(Evaluation)
        .join(Submission, Submission.id == Evaluation.submission_id)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .where(Assignment.id.in_(assignment_ids))
        # Newest first: a reassessment is always newer than the evaluation it
        # supersedes, so no row is deleted while another still points to it.
        .order_by(Evaluation.created_at.desc(), Evaluation.id.desc())
    ).all()
    if not rows:
        return 0
    if not confirmed:
        raise AppError(
            f"This {entity_type} has {len(rows)} AI evaluation(s), which are kept as "
            "academic records. Repeat the request with delete_evaluations=true to delete "
            "them as well.",
            code="has_evaluations",
            status_code=409,
            details={"evaluation_count": len(rows)},
        )
    reviews = 0
    for row in rows:
        reviews += db.execute(
            delete(EvaluationReview).where(EvaluationReview.evaluation_id == row.id)
        ).rowcount
        db.execute(delete(EvaluationItem).where(EvaluationItem.evaluation_id == row.id))
        db.delete(row)
        db.flush()
    db.add(
        AuditEvent(
            event_type="evaluations_deleted",
            entity_type=entity_type,
            entity_id=entity_id,
            event_data={"count": len(rows), "review_count": reviews},
        )
    )
    db.flush()
    return len(rows)
