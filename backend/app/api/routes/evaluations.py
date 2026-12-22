"""AI-assisted assignment evaluations (docs/specs/grading.md section 11).

``POST /api/submissions/{id}/evaluations`` grades a submitted attempt through
``AIOrchestrator`` (task ``assignment_evaluation``) and stores a new evaluation;
earlier evaluations are never changed. Pass ``supersedes_evaluation_id`` (with an
optional reason or note) to request a reassessment. AI failures use the standard
error shape with the normalized kind as ``code``; when anything was sent, the
failed attempt is stored and ``details.evaluation_id`` names it.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import Field

from app.schemas.courses import StrictModel
from app.services.grading.service import (
    EvaluationRequest,
    EvaluationService,
    get_evaluation_service,
)
from app.services.grading.structure import MAX_PARTS, MAX_PROMPT_CHARS, MAX_QUESTIONS

router = APIRouter(tags=["evaluations"])

Service = Annotated[EvaluationService, Depends(get_evaluation_service)]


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
