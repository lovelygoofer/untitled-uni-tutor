"""Submission drafts, uploads and extraction (docs/specs/grading.md §4, file-ingestion §5).

Uploads go through the same intake as everything else: bytes are streamed into the
FileStore under the upload size limit, the declared name and type are checked against
the detected kind (mismatches, HTML, archives and executables are refused), and the
file's text is extracted in the background as soon as it is accepted.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.types import utc_now
from app.models.course import Assignment
from app.models.submission import Submission, SubmissionFile
from app.services.files.intake import check_declared_type, extension_of
from app.services.files.store import FileStore
from app.services.files.types import FileOwnerRef

logger = logging.getLogger(__name__)

# Extraction states the user can ask to run again.
RETRYABLE_EXTRACTION = {"interrupted", "failed"}

# Refused by name before anything is stored (file-ingestion §2).
REFUSED_EXTENSIONS = frozenset(
    {
        ".exe", ".dll", ".bat", ".cmd", ".ps1", ".msi", ".vbs", ".lnk", ".com", ".scr",
        ".docm", ".xlsm", ".pptm", ".zip", ".7z", ".rar", ".html", ".htm",
    }
)  # fmt: skip
MAX_FILES_PER_SUBMISSION = 50

REFUSAL_MESSAGES = {
    "unrecognized_format": "This file type is not supported. Upload a PDF, Word document, "
    "image or text file.",
    "html_upload_refused": "HTML files cannot be submitted.",
    "type_mismatch": "The file's contents do not match its name or type.",
    "refused_extension": "Executables, macro-enabled documents, archives and HTML files "
    "cannot be submitted.",
}


class SubmissionError(Exception):
    def __init__(self, message: str, *, code: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


def owner(file_row_id: str) -> FileOwnerRef:
    return FileOwnerRef("submission_file", file_row_id)


class SubmissionService:
    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: sessionmaker[Session],
        file_store: FileStore,
        extract: Callable[[str], Any] | None = None,
        inline: bool = False,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.file_store = file_store
        self.extract = extract
        self.inline = inline
        self._executor: ThreadPoolExecutor | None = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ drafts

    def open_draft(self, session: Session, assignment_id: str, notes: str | None) -> Submission:
        if session.get(Assignment, assignment_id) is None:
            raise SubmissionError("Assignment not found.", code="not_found", status_code=404)
        draft = session.scalars(
            select(Submission).where(
                Submission.assignment_id == assignment_id, Submission.status == "draft"
            )
        ).first()
        if draft is not None:
            if notes is not None:
                draft.notes = notes
            return draft
        last = session.scalar(
            select(func.max(Submission.attempt_number)).where(
                Submission.assignment_id == assignment_id
            )
        )
        draft = Submission(assignment_id=assignment_id, attempt_number=(last or 0) + 1, notes=notes)
        session.add(draft)
        session.flush()
        return draft

    def _draft_or_error(self, session: Session, submission_id: str) -> Submission:
        submission = session.get(Submission, submission_id)
        if submission is None:
            raise SubmissionError("Submission not found.", code="not_found", status_code=404)
        if submission.status != "draft":
            raise SubmissionError(
                "This submission was already submitted and can no longer change.",
                code="submission_frozen",
                status_code=409,
            )
        return submission

    # ------------------------------------------------------------------ files

    def add_file(
        self,
        submission_id: str,
        chunks: Iterable[bytes],
        *,
        filename: str,
        declared_mime: str | None,
    ) -> SubmissionFile:
        name = filename.replace("\\", "/").rsplit("/", 1)[-1].strip()[:255]
        if not name:
            raise SubmissionError("The file needs a name.", code="validation_error")
        if extension_of(name) in REFUSED_EXTENSIONS:
            raise SubmissionError(
                REFUSAL_MESSAGES["refused_extension"], code="file_refused", status_code=415
            )
        with self.session_factory() as session:
            submission = self._draft_or_error(session, submission_id)
            count = session.scalar(
                select(func.count()).where(SubmissionFile.submission_id == submission.id)
            )
            if (count or 0) >= MAX_FILES_PER_SUBMISSION:
                raise SubmissionError("Too many files in one submission.", code="too_many_files")

        ingested = self.file_store.ingest(chunks, max_bytes=self.settings.upload_max_bytes)
        info = ingested.file
        decision = check_declared_type(
            info, declared_name=name, declared_mime=declared_mime, purpose="upload"
        )
        if not decision.accepted:
            # The unreferenced bytes are removed by the FileStore's garbage collection.
            reason = decision.reason or "unrecognized_format"
            raise SubmissionError(
                REFUSAL_MESSAGES.get(reason, "This file was refused."),
                code="file_refused",
                status_code=415,
            )
        with self.session_factory() as session, session.begin():
            submission = self._draft_or_error(session, submission_id)
            last = session.scalar(
                select(func.max(SubmissionFile.sequence)).where(
                    SubmissionFile.submission_id == submission.id
                )
            )
            row = SubmissionFile(
                submission_id=submission.id,
                file_id=info.id,
                sequence=(last or 0) + 1,
                original_filename=name,
                declared_mime=declared_mime,
                size_bytes=info.size_bytes,
                detected_kind=info.detected_kind,
                extraction_status="pending" if self.extract else "not_requested",
            )
            session.add(row)
            session.flush()
            self.file_store.add_reference(
                session, info.id, owner(row.id), original_filename=name, declared_mime=declared_mime
            )
        if self.extract is not None:
            self._schedule(row.id, info.id)
            with self.session_factory() as session:
                return session.get(SubmissionFile, row.id) or row
        return row

    def add_text(self, submission_id: str, text: str, title: str | None) -> SubmissionFile:
        """Typed answers are stored as a Markdown file through the same intake."""
        name = (title or "typed-answer").strip()[:80] or "typed-answer"
        safe = "".join(c if c.isalnum() or c in "-_ " else "-" for c in name).strip() or "answer"
        return self.add_file(
            submission_id,
            [text.encode("utf-8")],
            filename=f"{safe}.md",
            declared_mime="text/markdown",
        )

    def remove_file(self, file_row_id: str) -> None:
        with self.session_factory() as session, session.begin():
            row = session.get(SubmissionFile, file_row_id)
            if row is None:
                raise SubmissionError("File not found.", code="not_found", status_code=404)
            self._draft_or_error(session, row.submission_id)
            file_id = row.file_id
            session.delete(row)
            session.flush()
            self.file_store.remove_reference(session, file_id, owner(file_row_id))

    # ------------------------------------------------------------------ submit

    def submit(self, submission_id: str) -> Submission:
        with self.session_factory() as session, session.begin():
            submission = self._draft_or_error(session, submission_id)
            count = session.scalar(
                select(func.count()).where(SubmissionFile.submission_id == submission.id)
            )
            if not count:
                raise SubmissionError(
                    "Add at least one file or typed answer before submitting.",
                    code="empty_submission",
                )
            submission.status = "submitted"
            submission.submitted_at = utc_now()
            assignment = session.get(Assignment, submission.assignment_id)
            if assignment is not None and assignment.completion_status in {
                "not_started",
                "in_progress",
            }:
                assignment.completion_status = "completed"
                assignment.completed_at = utc_now()
            return submission

    def delete_draft(self, submission_id: str) -> None:
        with self.session_factory() as session, session.begin():
            submission = self._draft_or_error(session, submission_id)
            for row in session.scalars(
                select(SubmissionFile).where(SubmissionFile.submission_id == submission.id)
            ):
                file_id = row.file_id
                session.delete(row)
                session.flush()
                self.file_store.remove_reference(session, file_id, owner(row.id))
            session.delete(submission)

    # ------------------------------------------------------------------ extraction

    def _schedule(self, row_id: str, file_id: str) -> None:
        if self.inline:
            self._run_extraction(row_id, file_id)
            return
        with self._lock:
            if self._executor is None:
                self._executor = ThreadPoolExecutor(
                    max_workers=1, thread_name_prefix="submission-extract"
                )
        self._executor.submit(self._run_extraction, row_id, file_id)

    def retry_extraction(self, file_row_id: str) -> SubmissionFile:
        """Run extraction again for a file whose extraction was interrupted or failed.

        Only the derived text is redone; the uploaded file is never changed.
        """
        if self.extract is None:
            raise SubmissionError("Text extraction is not available.", code="invalid_state")
        with self.session_factory() as session, session.begin():
            row = session.get(SubmissionFile, file_row_id)
            if row is None:
                raise SubmissionError("File not found.", code="not_found", status_code=404)
            if row.extraction_status not in RETRYABLE_EXTRACTION:
                raise SubmissionError(
                    f"Extraction is {row.extraction_status}; there is nothing to retry.",
                    code="invalid_state",
                    status_code=409,
                )
            row.extraction_status = "pending"
            row.extraction_id = None
            file_id = row.file_id
        self._schedule(file_row_id, file_id)
        with self.session_factory() as session:
            row = session.get(SubmissionFile, file_row_id)
            assert row is not None
            return row

    def _run_extraction(self, row_id: str, file_id: str) -> None:
        assert self.extract is not None
        try:
            summary = self.extract(file_id)
            status, extraction_id = summary.status, summary.id
        except Exception:  # noqa: BLE001 - recorded on the row
            logger.exception("Extraction of submission file %s failed", row_id)
            status, extraction_id = "failed", None
        with self.session_factory() as session, session.begin():
            row = session.get(SubmissionFile, row_id)
            if row is not None:
                row.extraction_status = status
                row.extraction_id = extraction_id


@lru_cache
def get_submission_service() -> SubmissionService:
    from app.core.config import get_settings
    from app.db.session import get_session_factory
    from app.services.extraction.service import get_extraction_service
    from app.services.files import get_file_store

    return SubmissionService(
        settings=get_settings(),
        session_factory=get_session_factory(),
        file_store=get_file_store(),
        extract=lambda file_id: get_extraction_service().extract(file_id),
    )


def mark_pending_extractions_interrupted(session_factory: sessionmaker[Session]) -> int:
    """At startup: extractions that were pending when the app stopped become interrupted.

    Extraction runs in this process only, so a pending row cannot finish after a
    restart. The uploaded file is untouched; the user can retry the extraction.
    """
    with session_factory() as session, session.begin():
        rows = list(
            session.scalars(
                select(SubmissionFile).where(SubmissionFile.extraction_status == "pending")
            )
        )
        for row in rows:
            row.extraction_status = "interrupted"
        return len(rows)


def recover_submissions_at_startup(settings: Settings) -> int:
    from app.db.session import create_db_engine

    try:
        engine = create_db_engine(settings.resolved_database_url)
    except Exception:  # noqa: BLE001
        logger.warning("Submission recovery skipped.", exc_info=True)
        return 0
    try:
        return mark_pending_extractions_interrupted(
            sessionmaker(bind=engine, expire_on_commit=False)
        )
    except Exception:  # noqa: BLE001 - e.g. a database that is not migrated yet
        logger.warning("Submission recovery failed; the app continues.", exc_info=True)
        return 0
    finally:
        engine.dispose()
