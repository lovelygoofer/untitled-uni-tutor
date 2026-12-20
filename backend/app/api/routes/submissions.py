"""Submission drafts, uploads, typed answers and extracted text."""

from typing import Annotated, Any

import anyio
from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_db
from app.models.submission import Submission, SubmissionFile
from app.schemas.courses import StrictModel, iso
from app.services.extraction.service import ExtractionService, get_extraction_service
from app.services.submissions import SubmissionError, SubmissionService, get_submission_service

router = APIRouter(tags=["submissions"])

Db = Annotated[Session, Depends(get_db)]
Service = Annotated[SubmissionService, Depends(get_submission_service)]
Extraction = Annotated[ExtractionService, Depends(get_extraction_service)]


class DraftRequest(StrictModel):
    notes: str | None = Field(default=None, max_length=20000)


class TypedAnswer(StrictModel):
    text: str = Field(min_length=1, max_length=1_000_000)
    title: str | None = Field(default=None, max_length=80)


def _error(exc: SubmissionError) -> AppError:
    return AppError(exc.message, code=exc.code, status_code=exc.status_code)


def file_json(row: SubmissionFile) -> dict[str, Any]:
    return {
        "id": row.id,
        "sequence": row.sequence,
        "original_filename": row.original_filename,
        "size_bytes": row.size_bytes,
        "detected_kind": row.detected_kind,
        "extraction_status": row.extraction_status,
        "extraction_id": row.extraction_id,
        "created_at": iso(row.created_at),
    }


def submission_json(db: Session, submission: Submission) -> dict[str, Any]:
    files = db.scalars(
        select(SubmissionFile)
        .where(SubmissionFile.submission_id == submission.id)
        .order_by(SubmissionFile.sequence)
    )
    return {
        "id": submission.id,
        "assignment_id": submission.assignment_id,
        "attempt_number": submission.attempt_number,
        "status": submission.status,
        "notes": submission.notes,
        "submitted_at": iso(submission.submitted_at),
        "created_at": iso(submission.created_at),
        "files": [file_json(f) for f in files],
    }


@router.get("/assignments/{assignment_id}/submissions")
def list_submissions(assignment_id: str, db: Db) -> dict[str, Any]:
    rows = db.scalars(
        select(Submission)
        .where(Submission.assignment_id == assignment_id)
        .order_by(Submission.attempt_number.desc())
    )
    return {"submissions": [submission_json(db, s) for s in rows]}


@router.post("/assignments/{assignment_id}/submissions", status_code=201)
def open_draft(assignment_id: str, body: DraftRequest, db: Db, service: Service) -> dict[str, Any]:
    """Return the assignment's open draft, creating the next attempt if there is none."""
    try:
        draft = service.open_draft(db, assignment_id, body.notes)
    except SubmissionError as exc:
        raise _error(exc) from exc
    db.commit()
    return submission_json(db, draft)


@router.post("/submissions/{submission_id}/files", status_code=201)
async def upload_file(
    submission_id: str,
    request: Request,
    service: Service,
    filename: Annotated[str, Query(min_length=1, max_length=255)],
) -> dict[str, Any]:
    """Upload one file as the raw request body (``application/octet-stream``)."""
    limit = service.settings.upload_max_bytes
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise AppError(
            f"The file is larger than the {limit // (1024 * 1024)} MiB upload limit.",
            code="too_large",
            status_code=413,
        )
    received: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise AppError(
                "The file is larger than the upload limit.", code="too_large", status_code=413
            )
        received.append(chunk)
    declared_mime = request.headers.get("x-file-type") or None
    try:
        row = await anyio.to_thread.run_sync(
            lambda: service.add_file(
                submission_id, received, filename=filename, declared_mime=declared_mime
            )
        )
    except SubmissionError as exc:
        raise _error(exc) from exc
    return file_json(row)


@router.post("/submissions/{submission_id}/text", status_code=201)
def add_typed_answer(submission_id: str, body: TypedAnswer, service: Service) -> dict[str, Any]:
    try:
        return file_json(service.add_text(submission_id, body.text, body.title))
    except SubmissionError as exc:
        raise _error(exc) from exc


@router.delete("/submission-files/{file_row_id}", status_code=204)
def delete_file(file_row_id: str, service: Service) -> None:
    try:
        service.remove_file(file_row_id)
    except SubmissionError as exc:
        raise _error(exc) from exc


@router.post("/submissions/{submission_id}/submit")
def submit(submission_id: str, db: Db, service: Service) -> dict[str, Any]:
    try:
        service.submit(submission_id)
    except SubmissionError as exc:
        raise _error(exc) from exc
    submission = db.get(Submission, submission_id)
    assert submission is not None
    db.refresh(submission)
    return submission_json(db, submission)


@router.delete("/submissions/{submission_id}", status_code=204)
def delete_draft(submission_id: str, service: Service) -> None:
    try:
        service.delete_draft(submission_id)
    except SubmissionError as exc:
        raise _error(exc) from exc


@router.get("/submission-files/{file_row_id}/text")
def get_extracted_text(file_row_id: str, db: Db, extraction: Extraction) -> dict[str, Any]:
    """The text extracted from a submitted file, block by block."""
    row = db.get(SubmissionFile, file_row_id)
    if row is None:
        raise AppError("File not found.", code="not_found", status_code=404)
    if not row.extraction_id:
        return {"status": row.extraction_status, "blocks": []}
    blocks = extraction.blocks(row.extraction_id, limit=2000)
    return {
        "status": row.extraction_status,
        "blocks": [{"type": b.block_type, "text": b.text, "location": b.location} for b in blocks],
    }
