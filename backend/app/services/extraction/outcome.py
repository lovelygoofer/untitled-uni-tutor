"""What an extraction status means to someone looking at a file (issue #49).

``extraction_status`` keeps its stored values. ``extraction_outcome`` groups them so
every view can tell processing apart from success, from "no text" and from failure,
and ``extraction_error`` says why, using the extraction's own first warning when
there is one. Nothing here reports success for a failed or unfinished extraction.
"""

from __future__ import annotations

from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.extraction import Extraction

Outcome = Literal["pending", "processed", "partial", "no_text", "failed", "not_requested"]

OUTCOMES: dict[str, Outcome] = {
    "pending": "pending",
    "succeeded": "processed",
    "partial": "partial",
    "needs_ocr": "no_text",
    "empty": "no_text",
    "unsupported": "no_text",
    "rejected": "failed",
    "failed": "failed",
    "interrupted": "failed",
    "not_requested": "not_requested",
}

# Shown when the extraction left no warning that explains itself.
FALLBACK_MESSAGES: dict[str, tuple[str, str]] = {
    "failed": (
        "extraction_failed",
        "Text could not be extracted. The file itself is saved; you can retry.",
    ),
    "interrupted": (
        "interrupted",
        "Text extraction was interrupted when the app stopped. The file is saved; retry it.",
    ),
    "rejected": ("rejected", "This file was refused for text extraction."),
    "needs_ocr": (
        "needs_ocr",
        "No text layer was found (it looks scanned); OCR is not available yet.",
    ),
    "empty": ("empty", "The file contains no extractable text."),
    "unsupported": ("unsupported", "Text extraction does not support this file type."),
}


def outcome_of(status: str | None) -> Outcome | None:
    if status is None:
        return None
    return OUTCOMES.get(status, "failed")  # an unknown status is never shown as success


def error_of(status: str | None, extraction: Extraction | None) -> dict[str, Any] | None:
    """``{code, message}`` for a status that did not produce full text, else None."""
    if status is None or outcome_of(status) in {"pending", "processed", "not_requested"}:
        return None
    if outcome_of(status) == "partial":
        if extraction and extraction.warnings:
            first = extraction.warnings[0]
            return {"code": first.get("code"), "message": first.get("message")}
        return None
    if extraction is not None and extraction.warnings and status != "interrupted":
        first = extraction.warnings[0]
        if first.get("message"):
            return {"code": first.get("code") or status, "message": first["message"]}
    code, message = FALLBACK_MESSAGES.get(status, FALLBACK_MESSAGES["failed"])
    return {"code": code, "message": message}


def latest_by_file(db: Session, file_ids: set[str]) -> dict[str, Extraction]:
    """The newest extraction of each file."""
    if not file_ids:
        return {}
    rows = db.scalars(
        select(Extraction)
        .where(Extraction.file_id.in_(file_ids))
        .order_by(Extraction.created_at, Extraction.id)
    )
    return {row.file_id: row for row in rows}  # later rows replace earlier ones
