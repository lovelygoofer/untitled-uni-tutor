"""The review lifecycle of AI-assisted evaluations (docs/specs/grading.md §5.3, §10).

The user can **accept**, **challenge** or **dismiss** a completed evaluation.
Each action is a new, append-only ``evaluation_reviews`` row; the evaluation and
its items are never changed. An evaluation's review state is the action of its
most recent review, or ``unreviewed`` when it has none.

Allowed transitions (anything else is ``invalid_review_transition``, 409):

=============  =================================================
from           to
=============  =================================================
unreviewed     accepted, challenged, dismissed
accepted       challenged, dismissed (the acceptance is withdrawn)
challenged     accepted, dismissed, challenged (a further argument)
dismissed      accepted (reconsidered)
=============  =================================================

Failed evaluations are never results, so they cannot be reviewed.

**Latest accepted rule** (§5.3, decision G3): the assignment's result is the
accepted evaluation whose acceptance is the most recent, among every evaluation
of every attempt of the assignment, reassessments included. An evaluation only
counts while its current state is ``accepted``: challenging or dismissing it
withdraws it, and the previous acceptance (if still standing) counts again. A
newer evaluation, such as a reassessment, never replaces an accepted one until
the user accepts it; nothing is accepted automatically.

Each review also writes an ``evaluation_reviewed`` audit event with IDs, the
action and counts only; comments and arguments stay in the review row.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models.audit_event import AuditEvent
from app.models.course import Assignment
from app.models.evaluation import Evaluation, EvaluationItem, EvaluationReview
from app.models.submission import Submission
from app.schemas.courses import iso
from app.services.grading.service import NOT_OFFICIAL, history_json

ACTIONS = ("accepted", "challenged", "dismissed")
UNREVIEWED = "unreviewed"
TRANSITIONS: dict[str, frozenset[str]] = {
    UNREVIEWED: frozenset({"accepted", "challenged", "dismissed"}),
    "accepted": frozenset({"challenged", "dismissed"}),
    "challenged": frozenset({"accepted", "dismissed", "challenged"}),
    "dismissed": frozenset({"accepted"}),
}
ACCEPTED_LABEL = "Accepted by you (AI-assisted, not an official grade)"
MAX_COMMENT = 2000
MAX_CHALLENGES = 50


# ---------------------------------------------------------------- lookups


def evaluation_in_submission_or_404(
    db: Session, submission_id: str, evaluation_id: str
) -> tuple[Evaluation, Submission]:
    """The evaluation, if it belongs to this submission (404 otherwise)."""
    submission = db.get(Submission, submission_id)
    if submission is None:
        raise AppError("Submission not found.", code="not_found", status_code=404)
    evaluation = db.get(Evaluation, evaluation_id)
    if evaluation is None or evaluation.submission_id != submission.id:
        raise AppError(
            "Evaluation not found for this submission.", code="not_found", status_code=404
        )
    return evaluation, submission


def assignment_or_404(db: Session, assignment_id: str) -> Assignment:
    assignment = db.get(Assignment, assignment_id)
    if assignment is None:
        raise AppError("Assignment not found.", code="not_found", status_code=404)
    return assignment


def latest_reviews(db: Session, evaluation_ids: list[str]) -> dict[str, EvaluationReview]:
    """Each evaluation's most recent review (evaluations without one are absent)."""
    if not evaluation_ids:
        return {}
    newest = (
        select(EvaluationReview.evaluation_id, func.max(EvaluationReview.sequence).label("seq"))
        .where(EvaluationReview.evaluation_id.in_(evaluation_ids))
        .group_by(EvaluationReview.evaluation_id)
        .subquery()
    )
    rows = db.scalars(
        select(EvaluationReview).join(
            newest,
            (EvaluationReview.evaluation_id == newest.c.evaluation_id)
            & (EvaluationReview.sequence == newest.c.seq),
        )
    ).all()
    return {row.evaluation_id: row for row in rows}


def review_state(db: Session, evaluation_id: str) -> str:
    latest = latest_reviews(db, [evaluation_id]).get(evaluation_id)
    return latest.action if latest else UNREVIEWED


def review_states(db: Session, evaluation_ids: list[str]) -> dict[str, str]:
    latest = latest_reviews(db, evaluation_ids)
    return {i: latest[i].action if i in latest else UNREVIEWED for i in evaluation_ids}


# ---------------------------------------------------------------- JSON


def review_json(row: EvaluationReview) -> dict[str, Any]:
    return {
        "id": row.id,
        "evaluation_id": row.evaluation_id,
        "action": row.action,
        "previous_state": row.previous_state,
        "comment": row.comment,
        "item_challenges": row.item_challenges or [],
        "sequence": row.sequence,
        "created_at": iso(row.created_at),
    }


# ---------------------------------------------------------------- actions


def _clean_challenges(
    db: Session, evaluation: Evaluation, raw: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    keys = set(
        db.scalars(select(EvaluationItem.key).where(EvaluationItem.evaluation_id == evaluation.id))
    )
    errors: list[str] = []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for n, entry in enumerate(raw, start=1):
        key = (entry.get("item_key") or "").strip()
        argument = (entry.get("argument") or "").strip()
        if key not in keys:
            errors.append(f"challenge {n}: {key[:30]!r} is not an item of this evaluation")
        elif key in seen:
            errors.append(f"challenge {n}: item {key} is challenged twice")
        if not argument:
            errors.append(f"challenge {n}: give an argument for the challenge")
        seen.add(key)
        out.append({"item_key": key, "argument": argument})
    if errors:
        raise AppError(
            "The challenge cannot be recorded: " + "; ".join(errors[:5]),
            code="invalid_review",
            status_code=422,
            details={"errors": errors},
        )
    return out


def create_review(
    db: Session,
    submission_id: str,
    evaluation_id: str,
    *,
    action: str,
    comment: str | None,
    item_challenges: list[dict[str, Any]],
) -> dict[str, Any]:
    """Record a review action as a new row and an audit event. Commits."""
    evaluation, submission = evaluation_in_submission_or_404(db, submission_id, evaluation_id)
    if action not in ACTIONS:
        raise AppError(
            f"The action must be one of {', '.join(ACTIONS)}.",
            code="invalid_review",
            status_code=422,
        )
    if evaluation.state != "completed":
        raise AppError(
            "Only a completed evaluation can be reviewed; a failed attempt is never a result. "
            "Request a new evaluation instead.",
            code="evaluation_not_reviewable",
            status_code=409,
            details={"evaluation_state": evaluation.state},
        )
    comment = (comment or "").strip() or None
    if item_challenges and action != "challenged":
        raise AppError(
            "Item challenges can only be given with the action 'challenged'.",
            code="invalid_review",
            status_code=422,
        )
    challenges = _clean_challenges(db, evaluation, item_challenges) if item_challenges else []
    if action == "challenged" and not comment and not challenges:
        raise AppError(
            "A challenge needs an argument: a comment or at least one item challenge.",
            code="invalid_review",
            status_code=422,
        )
    current = review_state(db, evaluation.id)
    if action not in TRANSITIONS[current]:
        allowed = sorted(TRANSITIONS[current])
        raise AppError(
            f"This evaluation is {current}; it cannot be {action} now "
            f"(allowed: {', '.join(allowed)}).",
            code="invalid_review_transition",
            status_code=409,
            details={"current_state": current, "allowed_actions": allowed},
        )
    sequence = (db.scalar(select(func.max(EvaluationReview.sequence))) or 0) + 1
    review = EvaluationReview(
        id=str(uuid.uuid4()),
        evaluation_id=evaluation.id,
        sequence=sequence,
        action=action,
        previous_state=current,
        comment=comment,
        item_challenges=challenges,
    )
    db.add(review)
    db.add(
        AuditEvent(
            event_type="evaluation_reviewed",
            entity_type="evaluation",
            entity_id=evaluation.id,
            event_data={
                "review_id": review.id,
                "action": action,
                "previous_state": current,
                "submission_id": submission.id,
                "assignment_id": submission.assignment_id,
                "has_comment": comment is not None,
                "item_challenge_count": len(challenges),
            },
        )
    )
    try:
        db.flush()
        db.commit()
    except IntegrityError:
        db.rollback()
        raise AppError(
            "Another review was recorded at the same time; reload and try again.",
            code="review_conflict",
            status_code=409,
        ) from None
    return {**review_json(review), "review_state": action}


def review_history(db: Session, submission_id: str, evaluation_id: str) -> dict[str, Any]:
    evaluation, _submission = evaluation_in_submission_or_404(db, submission_id, evaluation_id)
    rows = db.scalars(
        select(EvaluationReview)
        .where(EvaluationReview.evaluation_id == evaluation.id)
        .order_by(EvaluationReview.sequence)
    ).all()
    state = rows[-1].action if rows else UNREVIEWED
    return {
        "evaluation_id": evaluation.id,
        "review_state": state,
        "allowed_actions": sorted(TRANSITIONS[state]) if evaluation.state == "completed" else [],
        "reviews": [review_json(r) for r in rows],
    }


# ---------------------------------------------------------------- assignment result


def assignment_result(db: Session, assignment_id: str) -> dict[str, Any]:
    """The assignment's result under the latest-accepted rule (§5.3).

    ``status`` is ``accepted`` (the user accepted an evaluation), ``not_accepted``
    (no evaluation is accepted; the latest completed one that is not dismissed is
    shown with its review state, e.g. an "Unreviewed" badge) or ``none``.
    """
    assignment = assignment_or_404(db, assignment_id)
    evaluations = db.scalars(
        select(Evaluation)
        .join(Submission, Submission.id == Evaluation.submission_id)
        .where(Submission.assignment_id == assignment.id, Evaluation.state == "completed")
        .order_by(Evaluation.created_at.desc(), Evaluation.id.desc())
    ).all()
    latest = latest_reviews(db, [e.id for e in evaluations])
    attempts = dict(
        db.execute(
            select(Submission.id, Submission.attempt_number).where(
                Submission.assignment_id == assignment.id
            )
        ).all()
    )

    def entry(evaluation: Evaluation) -> dict[str, Any]:
        review = latest.get(evaluation.id)
        return {
            **history_json(evaluation, latest=False),
            "attempt_number": attempts.get(evaluation.submission_id),
            "review_state": review.action if review else UNREVIEWED,
        }

    accepted = [e for e in evaluations if e.id in latest and latest[e.id].action == "accepted"]
    base = {"assignment_id": assignment.id, "evaluations_considered": len(evaluations)}
    if accepted:
        chosen = max(accepted, key=lambda e: latest[e.id].sequence)
        review = latest[chosen.id]
        data = entry(chosen)
        data.pop("is_latest", None)
        return {
            **base,
            "status": "accepted",
            "label": ACCEPTED_LABEL,
            "evaluation": data,
            "accepted_review": review_json(review),
        }
    shown = next(
        (
            e
            for e in evaluations
            if latest.get(e.id, None) is None or latest[e.id].action != "dismissed"
        ),
        None,
    )
    if shown is None:
        return {
            **base,
            "status": "none",
            "label": None,
            "evaluation": None,
            "accepted_review": None,
        }
    data = entry(shown)
    data.pop("is_latest", None)
    return {
        **base,
        "status": "not_accepted",
        "label": NOT_OFFICIAL,
        "evaluation": data,
        "accepted_review": None,
    }
