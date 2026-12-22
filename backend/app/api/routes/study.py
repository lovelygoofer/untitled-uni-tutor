"""AI study features: resource summaries and grounded course Q&A.

Both go through ``AIOrchestrator`` (task profiles, external-AI consent, operation
records, no fallback). AI failures reach the client as the standard error shape
with the normalized kind as ``code`` and the operation ID in ``details``.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends
from pydantic import Field, field_validator

from app.schemas.courses import StrictModel
from app.services.course_qa import MAX_QUESTION_CHARS, CourseQAService, get_course_qa_service
from app.services.summaries import SummaryService, get_summary_service

router = APIRouter(tags=["study"])

Summaries = Annotated[SummaryService, Depends(get_summary_service)]
QA = Annotated[CourseQAService, Depends(get_course_qa_service)]


class QuestionRequest(StrictModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)

    @field_validator("question")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("The question is empty.")
        return value


@router.post("/courses/{course_id}/resources/{resource_id}/summaries", status_code=201)
def create_summary(course_id: str, resource_id: str, service: Summaries) -> dict[str, Any]:
    """Summarize the resource's extracted text; earlier summaries are kept."""
    return service.generate(course_id, resource_id)


@router.get("/courses/{course_id}/resources/{resource_id}/summaries")
def list_summaries(course_id: str, resource_id: str, service: Summaries) -> dict[str, Any]:
    """All summaries of the resource, newest (current) first."""
    return {"summaries": service.list(course_id, resource_id)}


@router.post("/courses/{course_id}/questions")
def ask_question(course_id: str, body: QuestionRequest, service: QA) -> dict[str, Any]:
    """Answer from this course's materials, with sources, or say evidence is insufficient."""
    return service.ask(course_id, body.question)
