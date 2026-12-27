"""Tier-1 extraction service: one contract for PDF, DOCX, HTML, text, code and captions.

Flow for ``extract(file_id)``:

1. Look up the stored file (FileStore). Its ``detected_kind`` comes from content
   sniffing at ingest, never from names.
2. Choose a parser, and for text files the format hint (plain / Markdown / code) from
   the file's name.
3. Compute a fingerprint of parser, version and settings. Unless ``force`` is given,
   an earlier non-``failed`` extraction with the same fingerprint is reused.
4. Preflight checks that need no parsing (overall size, HTML size, unsupported kinds).
5. Parse in a separate worker process (``worker.py``), reading the blob read-only.
6. Store one ``extractions`` row and its blocks in one transaction. The original file
   is never modified; ``extractions.file_id`` is the provenance link.

No AI, OCR or network calls. No API routes (decision U5).
"""

from __future__ import annotations

import hashlib
import json
import logging
import shutil
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.types import utc_now
from app.models import Extraction, ExtractionBlock, FileReference
from app.services.extraction.parsers import get_parser
from app.services.extraction.types import (
    FAILED,
    NEEDS_OCR,
    PARTIAL,
    REJECTED,
    SUCCEEDED,
    UNSUPPORTED,
    W_LIMIT_EXCEEDED,
    W_MACRO_ENABLED,
    W_UNRECOGNIZED,
    ExtractionLimits,
    ExtractionWarning,
    ParseHints,
    ParseOutput,
    failure,
)
from app.services.extraction.worker import WorkerJob, run_in_worker, run_parser
from app.services.files import FileStore, StoredFileInfo
from app.services.files.intake import CODE_LANGUAGES, MARKDOWN_EXTENSIONS, extension_of
from app.services.files.sniff import DOCM_MIME

logger = logging.getLogger(__name__)

Isolation = Literal["process", "inline"]
INTAKE_PARSER = "intake"
INTAKE_PARSER_VERSION = "1"
METHOD_NATIVE = "native"


@dataclass(frozen=True)
class ExtractionSummary:
    id: str
    file_id: str
    parser: str
    parser_version: str
    method: str
    status: str
    page_count: int | None
    pages_with_text: int | None
    char_count: int
    completeness: float | None
    recognition_confidence_raw: float | None
    warnings: list[dict[str, Any]]
    settings: dict[str, Any]
    metadata: dict[str, Any]
    created_at: datetime
    finished_at: datetime | None
    reused: bool = False


@dataclass(frozen=True)
class BlockView:
    sequence: int
    block_type: str
    text: str
    location: dict[str, Any]
    attrs: dict[str, Any] | None
    confidence: float | None


def _summary(row: Extraction, *, reused: bool = False) -> ExtractionSummary:
    return ExtractionSummary(
        id=row.id,
        file_id=row.file_id,
        parser=row.parser,
        parser_version=row.parser_version,
        method=row.method,
        status=row.status,
        page_count=row.page_count,
        pages_with_text=row.pages_with_text,
        char_count=row.char_count,
        completeness=row.completeness,
        recognition_confidence_raw=row.recognition_confidence_raw,
        warnings=list(row.warnings or []),
        settings=dict(row.settings or {}),
        metadata=dict(row.document_metadata or {}),
        created_at=row.created_at,
        finished_at=row.finished_at,
        reused=reused,
    )


def hints_for_name(name: str | None) -> ParseHints:
    """Plain / Markdown / code, from a filename's extension (metadata only)."""
    extension = extension_of(name)
    if extension in MARKDOWN_EXTENSIONS:
        return ParseHints(text_format="markdown")
    if extension in CODE_LANGUAGES:
        return ParseHints(text_format="code", language=CODE_LANGUAGES[extension])
    return ParseHints()


def fingerprint_of(settings: dict[str, Any]) -> str:
    canonical = json.dumps(settings, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def completeness_of(output: ParseOutput) -> float | None:
    """Spec section 6: share of the file that produced text; None when not measurable."""
    if output.page_count:
        return round((output.pages_with_text or 0) / output.page_count, 4)
    if output.status == SUCCEEDED:
        return 1.0
    return None


class ExtractionService:
    def __init__(
        self,
        file_store: FileStore,
        session_factory: sessionmaker[Session],
        settings: Settings,
        *,
        isolation: Isolation = "process",
    ) -> None:
        """``isolation="inline"`` parses in the calling process with none of the worker's
        protections (memory limit, timeout, network block). It exists for tests only; the
        app always uses the default ``"process"``.
        """
        self._store = file_store
        self._session_factory = session_factory
        self._settings = settings
        self._limits = ExtractionLimits.from_settings(settings)
        self._isolation = isolation
        self._locks: dict[tuple[str, str], threading.Lock] = {}
        self._locks_guard = threading.Lock()

    # ----------------------------------------------------------------- extract

    def extract(
        self,
        file_id: str,
        *,
        source_name: str | None = None,
        force: bool = False,
        cancel_check: Callable[[], None] | None = None,
    ) -> ExtractionSummary:
        """Extract a stored file, or return an identical earlier result.

        ``source_name`` only matters for text files (it picks plain/Markdown/code);
        when omitted, the name on the file's oldest reference is used. With
        ``force=True`` a new extraction row is always created (reprocessing).
        """
        info = self._store.get(file_id)  # raises StoredFileNotFoundError
        if info.detected_kind == "text":
            hints = hints_for_name(source_name or self._first_reference_name(file_id))
        else:
            hints = ParseHints()
        parser_name, parser_version, run = self._plan(info, hints, cancel_check)

        settings: dict[str, Any] = {
            "parser": parser_name,
            "parser_version": parser_version,
            "method": METHOD_NATIVE,
            "limits": self._limits.as_dict(),
            "max_file_bytes": self._max_file_bytes(),
        }
        if info.detected_kind == "text":
            settings["hints"] = {"text_format": hints.text_format, "language": hints.language}
        fingerprint = fingerprint_of(settings)

        with self._lock_for(file_id, fingerprint):
            if cancel_check is not None:
                cancel_check()
            if not force:
                existing = self._reusable(file_id, fingerprint)
                if existing is not None:
                    return existing
            started = utc_now()
            output = run()
            return self._record(info, parser_name, parser_version, settings, fingerprint,
                                output, started)  # fmt: skip

    def _plan(
        self,
        info: StoredFileInfo,
        hints: ParseHints,
        cancel_check: Callable[[], None] | None = None,
    ) -> tuple[str, str, Callable[[], ParseOutput]]:
        """Pick the parser, or a parse-free outcome for files that cannot be parsed."""
        kind = info.detected_kind

        def intake(output: ParseOutput) -> tuple[str, str, Callable[[], ParseOutput]]:
            return INTAKE_PARSER, INTAKE_PARSER_VERSION, lambda: output

        if info.size_bytes > self._max_file_bytes():
            return intake(
                failure(
                    REJECTED,
                    W_LIMIT_EXCEEDED,
                    "The file is larger than the largest file extraction accepts.",
                    limit="max_file_bytes",
                    value=info.size_bytes,
                    max=self._max_file_bytes(),
                )
            )
        if kind == "html" and info.size_bytes > self._limits.html_max_bytes:
            return intake(
                failure(
                    REJECTED,
                    W_LIMIT_EXCEEDED,
                    "The HTML file is larger than the HTML limit.",
                    limit="html_max_bytes",
                    value=info.size_bytes,
                    max=self._limits.html_max_bytes,
                )
            )
        if kind == "image":
            return intake(
                ParseOutput(
                    status=NEEDS_OCR,
                    warnings=[ExtractionWarning("no_text_layer", "Images need OCR (not enabled).")],
                )
            )
        if kind == "unknown":
            if info.detected_mime == DOCM_MIME:
                return intake(
                    failure(REJECTED, W_MACRO_ENABLED, "Macro-enabled documents are refused.")
                )
            if info.detected_mime:
                return intake(
                    failure(
                        UNSUPPORTED,
                        "unsupported_format",
                        "This file type is recognized but has no parser yet.",
                        detected_mime=info.detected_mime,
                    )
                )
            return intake(failure(REJECTED, W_UNRECOGNIZED, "The file type is not recognized."))

        parser = get_parser(kind)
        if parser is None:
            return intake(failure(UNSUPPORTED, "unsupported_format", "No parser for this kind."))
        return (
            parser.name,
            parser.version,
            lambda: self._run_parser(info, kind, hints, cancel_check),
        )

    def _run_parser(
        self,
        info: StoredFileInfo,
        kind: str,
        hints: ParseHints,
        cancel_check: Callable[[], None] | None = None,
    ) -> ParseOutput:
        job_dir = self._settings.resolved_work_dir / "parse" / uuid.uuid4().hex
        job_dir.mkdir(parents=True, exist_ok=False)
        try:
            job = WorkerJob(
                kind=kind,
                path=str(self._store.local_path(info.id)),
                limits=self._limits,
                hints=hints,
                memory_limit_mb=self._settings.extraction_memory_limit_mb,
                work_dir=str(job_dir),
            )
            if self._isolation == "inline":
                return run_parser(job)
            return run_in_worker(
                job,
                timeout_seconds=self._settings.extraction_timeout_seconds,
                cancel_check=cancel_check,
            )
        finally:
            shutil.rmtree(job_dir, ignore_errors=True)

    def _max_file_bytes(self) -> int:
        return max(self._settings.upload_max_bytes, self._settings.course_resource_max_bytes)

    def _lock_for(self, file_id: str, fingerprint: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault((file_id, fingerprint), threading.Lock())

    def _first_reference_name(self, file_id: str) -> str | None:
        with self._session_factory() as session:
            return session.scalar(
                select(FileReference.original_filename)
                .where(FileReference.file_id == file_id)
                .order_by(FileReference.created_at, FileReference.id)
                .limit(1)
            )

    def _reusable(self, file_id: str, fingerprint: str) -> ExtractionSummary | None:
        with self._session_factory() as session:
            row = session.scalar(
                select(Extraction)
                .where(
                    Extraction.file_id == file_id,
                    Extraction.fingerprint == fingerprint,
                    Extraction.status != FAILED,  # failures may be transient: retry them
                )
                .order_by(Extraction.created_at.desc())
                .limit(1)
            )
            return _summary(row, reused=True) if row is not None else None

    def _record(
        self,
        info: StoredFileInfo,
        parser_name: str,
        parser_version: str,
        settings: dict[str, Any],
        fingerprint: str,
        output: ParseOutput,
        started: datetime,
    ) -> ExtractionSummary:
        row = Extraction(
            file_id=info.id,
            parser=parser_name,
            parser_version=parser_version,
            method=METHOD_NATIVE,
            status=output.status,
            page_count=output.page_count,
            pages_with_text=output.pages_with_text,
            char_count=output.char_count,
            completeness=completeness_of(output),
            recognition_confidence_raw=None,  # native extraction has no recognition confidence
            recognition_confidence_source=None,
            warnings=[warning.as_dict() for warning in output.warnings],
            settings=settings,
            document_metadata=output.metadata,
            fingerprint=fingerprint,
            created_at=started,
            finished_at=utc_now(),
        )
        with self._session_factory() as session:
            session.add(row)
            session.flush()
            session.add_all(
                ExtractionBlock(
                    extraction_id=row.id,
                    sequence=sequence,
                    block_type=block.block_type,
                    text=block.text,
                    location=block.location,
                    attrs=block.attrs,
                    confidence=block.confidence,
                )
                for sequence, block in enumerate(output.blocks)
            )
            session.commit()
        # File ids, kinds, statuses and warning codes only: never document text.
        logger.info(
            "Extraction %s of file %s (%s): %s, %d chars, warnings=%s",
            row.id,
            info.id,
            info.detected_kind,
            row.status,
            row.char_count,
            sorted({w.code for w in output.warnings}),
        )
        return _summary(row)

    # ------------------------------------------------------------------ reading

    def get(self, extraction_id: str) -> ExtractionSummary | None:
        with self._session_factory() as session:
            row = session.get(Extraction, extraction_id)
            return _summary(row) if row is not None else None

    def list_for_file(self, file_id: str) -> list[ExtractionSummary]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(Extraction)
                .where(Extraction.file_id == file_id)
                .order_by(Extraction.created_at, Extraction.id)
            ).all()
            return [_summary(row) for row in rows]

    def blocks(self, extraction_id: str, *, offset: int = 0, limit: int = 500) -> list[BlockView]:
        with self._session_factory() as session:
            rows = session.scalars(
                select(ExtractionBlock)
                .where(ExtractionBlock.extraction_id == extraction_id)
                .order_by(ExtractionBlock.sequence)
                .offset(max(0, offset))
                .limit(max(1, min(limit, 5000)))
            ).all()
            return [
                BlockView(
                    sequence=row.sequence,
                    block_type=row.block_type,
                    text=row.text,
                    location=dict(row.location or {}),
                    attrs=dict(row.attrs) if row.attrs is not None else None,
                    confidence=row.confidence,
                )
                for row in rows
            ]

    def active_extraction(self, file_id: str) -> ExtractionSummary | None:
        """Spec section 4.3, without pinning (no pin column yet).

        The newest ``manual`` extraction wins; otherwise the best ``succeeded`` or
        ``partial`` one by status, then completeness, then recency. None if no usable
        text exists.
        """
        extractions = self.list_for_file(file_id)
        manual = [e for e in extractions if e.method == "manual"]
        if manual:
            return max(manual, key=lambda e: e.created_at)
        usable = [e for e in extractions if e.status in (SUCCEEDED, PARTIAL)]
        if not usable:
            return None
        return max(
            usable,
            key=lambda e: (
                e.status == SUCCEEDED,
                e.completeness if e.completeness is not None else -1.0,
                e.created_at,
            ),
        )


def sweep_parse_workspaces(settings: Settings, *, min_age_seconds: float = 3600) -> int:
    """Remove leftover parser job folders (crash or kill); spec section 8. Returns a count."""
    root = settings.resolved_work_dir / "parse"
    if not root.is_dir():
        return 0
    cutoff = time.time() - min_age_seconds
    removed = 0
    for entry in root.iterdir():
        try:
            if entry.is_symlink() or not entry.is_dir():
                continue
            if entry.stat().st_mtime > cutoff:
                continue
        except OSError:
            continue
        shutil.rmtree(entry, ignore_errors=True)
        removed += 1
    return removed


@lru_cache
def get_extraction_service() -> ExtractionService:
    """The process-wide service (shares the FileStore and its lock)."""
    from app.core.config import get_settings
    from app.db.session import get_session_factory
    from app.services.files import get_file_store

    return ExtractionService(get_file_store(), get_session_factory(), get_settings())
