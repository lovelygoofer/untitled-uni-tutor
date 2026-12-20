"""Submission drafts, uploads, typed answers and extracted text."""

import base64
import binascii
from typing import Annotated, Any

import anyio
from fastapi import APIRouter, Depends, Request
from pydantic import Field, ValidationError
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


class FileUpload(StrictModel):
    filename: str = Field(min_length=1, max_length=255)
    content_base64: str
    declared_mime: str | None = Field(default=None, max_length=255)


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
async def upload_file(submission_id: str, request: Request, service: Service) -> dict[str, Any]:
    """Upload one file as JSON: ``{"filename", "content_base64", "declared_mime"}``.

    JSON keeps uploads inside the local API's JSON-only rule (U5). The raw body is
    capped before parsing so an oversized request is never held in memory whole.
    """
    limit = service.settings.upload_max_bytes
    body_limit = (limit + 2) // 3 * 4 + 64 * 1024
    too_large = AppError(
        f"The file is larger than the {max(1, limit // (1024 * 1024))} MiB upload limit.",
        code="too_large",
        status_code=413,
    )
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > body_limit:
        raise too_large
    received = bytearray()
    async for chunk in request.stream():
        received += chunk
        if len(received) > body_limit:
            raise too_large
    try:
        upload = FileUpload.model_validate_json(bytes(received))
        data = base64.b64decode(upload.content_base64, validate=True)
    except (ValidationError, binascii.Error, ValueError) as exc:
        raise AppError(
            "Send the file as JSON with a filename and base64 content.",
            code="validation_error",
            status_code=422,
        ) from exc
    del received
    if len(data) > limit:
        raise too_large
    try:
        row = await anyio.to_thread.run_sync(
            lambda: service.add_file(
                submission_id,
                [data],
                filename=upload.filename,
                declared_mime=upload.declared_mime or None,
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


@router.post("/submission-files/{file_row_id}/extraction")
def retry_extraction(file_row_id: str, service: Service) -> dict[str, Any]:
    """Run text extraction again after it was interrupted or failed."""
    try:
        return file_json(service.retry_extraction(file_row_id))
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
