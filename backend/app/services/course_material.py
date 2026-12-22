"""Extracted text of course resources, for AI features.

Reads only what the existing extraction pipeline produced (``ExtractionService``:
the active extraction and its blocks). Nothing is parsed here, and the stored file
and its extraction are never changed. A resource without usable text gets an
``AppError`` that says why, using the same outcome messages as the resource list.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.grounding import SourceBlock, blocks_to_sources
from app.core.errors import AppError
from app.models.course import Course, Resource
from app.services.extraction.outcome import error_of, latest_by_file, outcome_of
from app.services.extraction.service import ExtractionService

_PAGE = 5000  # ExtractionService.blocks returns at most this many per call


@dataclass(frozen=True)
class ResourceText:
    resource_id: str
    course_id: str
    title: str
    extraction_id: str
    extraction_status: str  # "succeeded" or "partial" (or a manual correction)
    blocks: list[SourceBlock]

    @property
    def char_count(self) -> int:
        return sum(len(b.text) for b in self.blocks)

    @property
    def partial(self) -> bool:
        return self.extraction_status != "succeeded"


def course_or_404(db: Session, course_id: str) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise AppError("Course not found.", code="not_found", status_code=404)
    return course


def resource_in_course_or_404(db: Session, course_id: str, resource_id: str) -> Resource:
    """The resource, only if it belongs to ``course_id`` (otherwise 404, never a leak)."""
    course_or_404(db, course_id)
    resource = db.get(Resource, resource_id)
    if resource is None or resource.course_id != course_id:
        raise AppError("Resource not found in this course.", code="not_found", status_code=404)
    return resource


def unusable_reason(
    db: Session, extraction: ExtractionService, resource: Resource
) -> AppError | None:
    """Why ``resource`` has no usable extracted text, or ``None`` if it has some."""
    if resource.file_id is None:
        return AppError(
            "This resource has no saved file, so there is no text to use.",
            code="no_file",
            status_code=409,
        )
    return file_unusable_reason(db, extraction, resource.file_id)


def file_unusable_reason(
    db: Session, extraction: ExtractionService, file_id: str
) -> AppError | None:
    """Why the stored file has no usable extracted text, or ``None`` if it has some.

    Shared by course resources and submission files (grading), so both explain a
    missing, pending, empty, unsupported or failed extraction the same way.
    """
    if extraction.active_extraction(file_id) is not None:
        return None
    latest = latest_by_file(db, {file_id}).get(file_id)
    if latest is None:
        return AppError(
            "The file has not been processed for text yet.", code="not_extracted", status_code=409
        )
    if outcome_of(latest.status) == "pending":
        return AppError(
            "Text extraction is still running; try again when it has finished.",
            code="extraction_pending",
            status_code=409,
        )
    reason = error_of(latest.status, latest) or {
        "code": latest.status,
        "message": "No usable text was extracted from this file.",
    }
    return AppError(
        f"No usable text is available: {reason['message']}",
        code="extraction_unavailable",
        status_code=422,
        details={
            "extraction_status": latest.status,
            "extraction_outcome": outcome_of(latest.status),
            "reason": reason["code"],
        },
    )


def active_blocks(extraction: ExtractionService, file_id: str) -> tuple[Any, list[SourceBlock]]:
    """The file's active extraction summary and its text blocks (may be empty)."""
    active = extraction.active_extraction(file_id)
    if active is None:
        raise LookupError(file_id)
    views = []
    offset = 0
    while True:
        page = extraction.blocks(active.id, offset=offset, limit=_PAGE)
        views.extend(page)
        if len(page) < _PAGE:
            break
        offset += _PAGE
    return active, blocks_to_sources(views)


def load_resource_text(
    db: Session, extraction: ExtractionService, resource: Resource
) -> ResourceText:
    """The resource's active extraction as blocks. Raises ``AppError`` if unusable."""
    problem = unusable_reason(db, extraction, resource)
    if problem is not None:
        raise problem
    assert resource.file_id is not None
    active, blocks = active_blocks(extraction, resource.file_id)
    if not blocks:
        raise AppError(
            "The extracted text of this resource is empty.",
            code="empty_source",
            status_code=422,
            details={"extraction_status": active.status},
        )
    return ResourceText(
        resource_id=resource.id,
        course_id=resource.course_id,
        title=resource.title,
        extraction_id=active.id,
        extraction_status=active.status,
        blocks=blocks,
    )


def course_texts(
    db: Session, extraction: ExtractionService, course_id: str
) -> tuple[list[ResourceText], int]:
    """Usable text of every resource in ``course_id`` and how many had none.

    Only this course's resources are read: the query is filtered by ``course_id``.
    """
    resources = db.scalars(
        select(Resource)
        .where(Resource.course_id == course_id, Resource.file_id.is_not(None))
        .order_by(Resource.title, Resource.id)
    ).all()
    texts: list[ResourceText] = []
    skipped = 0
    for resource in resources:
        try:
            texts.append(load_resource_text(db, extraction, resource))
        except AppError:
            skipped += 1
    return texts, skipped
