"""AI-assisted assignment evaluations (docs/specs/grading.md section 11).

``POST /api/submissions/{id}/evaluations`` grades a submitted attempt through
``AIOrchestrator`` (task ``assignment_evaluation``) and stores a new evaluation;
earlier evaluations are never changed. Pass ``supersedes_evaluation_id`` (with an
optional reason or note) to request a reassessment. AI failures use the standard
error shape with the normalized kind as ``code``; when anything was sent, the
failed attempt is stored and ``details.evaluation_id`` names it.
"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import Field
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.courses import StrictModel
from app.services.grading import reviews
from app.services.grading.service import (
    EvaluationRequest,
    EvaluationService,
    get_evaluation_service,
)
from app.services.grading.structure import MAX_PARTS, MAX_PROMPT_CHARS, MAX_QUESTIONS

router = APIRouter(tags=["evaluations"])

Service = Annotated[EvaluationService, Depends(get_evaluation_service)]
Db = Annotated[Session, Depends(get_db)]


class PartIn(StrictModel):
    key: str = Field(min_length=1, max_length=20)
    prompt: str | None = Field(default=None, max_length=MAX_PROMPT_CHARS)
    max_marks: float | None = None


class QuestionIn(StrictModel):
    key: str = Field(min_length=1, max_length=20)
    prompt: str | None = Field(default=None, max_length=MAX_PROMPT_CHARS)
    max_marks: float | None = None
    parts: list[PartIn] = Field(default_factory=list, max_length=MAX_PARTS)


class EvaluationIn(StrictModel):
    questions: list[QuestionIn] | None = Field(default=None, min_length=1, max_length=MAX_QUESTIONS)
    rubric_resource_id: str | None = Field(default=None, min_length=1, max_length=36)
    solution_resource_id: str | None = Field(default=None, min_length=1, max_length=36)
    use_course_materials: bool = True
    context_note: str | None = Field(default=None, max_length=4000)
    supersedes_evaluation_id: str | None = Field(default=None, min_length=1, max_length=36)
    reassessment_reason: str | None = Field(default=None, max_length=2000)


@router.post("/submissions/{submission_id}/evaluations", status_code=201)
def create_evaluation(
    submission_id: str, service: Service, body: EvaluationIn | None = None
) -> dict[str, Any]:
    """Evaluate a submitted attempt; the result is a new evaluation record."""
    body = body or EvaluationIn()
    request = EvaluationRequest(
        questions=[q.model_dump() for q in body.questions] if body.questions else None,
        rubric_resource_id=body.rubric_resource_id,
        solution_resource_id=body.solution_resource_id,
        use_course_materials=body.use_course_materials,
        context_note=(body.context_note or "").strip() or None,
        supersedes_evaluation_id=body.supersedes_evaluation_id,
        reassessment_reason=(body.reassessment_reason or "").strip() or None,
    )
    return service.evaluate(submission_id, request)


@router.get("/submissions/{submission_id}/evaluations")
def list_evaluations(submission_id: str, service: Service) -> dict[str, Any]:
    """The submission's evaluation history, newest first, failed attempts included."""
    return {"evaluations": service.history(submission_id)}


@router.get("/evaluations/{evaluation_id}")
def get_evaluation(evaluation_id: str, service: Service) -> dict[str, Any]:
    """One evaluation with its items, evidence, references and provenance."""
    return service.get(evaluation_id)


# ---------------------------------------------------------------- reviews


class ItemChallengeIn(StrictModel):
    item_key: str = Field(min_length=1, max_length=41)
    argument: str = Field(min_length=1, max_length=reviews.MAX_COMMENT)


class ReviewIn(StrictModel):
    action: Literal["accepted", "challenged", "dismissed"]
    comment: str | None = Field(default=None, max_length=reviews.MAX_COMMENT)
    item_challenges: list[ItemChallengeIn] = Field(
        default_factory=list, max_length=reviews.MAX_CHALLENGES
    )


@router.post("/submissions/{submission_id}/evaluations/{evaluation_id}/reviews", status_code=201)
def create_review(submission_id: str, evaluation_id: str, body: ReviewIn, db: Db) -> dict[str, Any]:
    """Accept, challenge or dismiss an evaluation. The evaluation is never changed;
    the action is a new review record (and an audit event)."""
    return reviews.create_review(
        db,
        submission_id,
        evaluation_id,
        action=body.action,
        comment=body.comment,
        item_challenges=[c.model_dump() for c in body.item_challenges],
    )


@router.get("/submissions/{submission_id}/evaluations/{evaluation_id}/reviews")
def list_reviews(submission_id: str, evaluation_id: str, db: Db) -> dict[str, Any]:
    """The evaluation's review history, oldest first, with its current review state."""
    return reviews.review_history(db, submission_id, evaluation_id)


@router.get("/assignments/{assignment_id}/accepted-evaluation")
def accepted_evaluation(assignment_id: str, db: Db) -> dict[str, Any]:
    """The assignment's result under the latest-accepted rule, across all attempts."""
    return reviews.assignment_result(db, assignment_id)
