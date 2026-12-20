"""Declared-versus-detected type checks (docs/specs/file-ingestion.md section 5, step 3).

Callers (uploads, the importer) run this after ``FileStore.ingest`` and before
``add_reference``. Uploads with a mismatch are refused. Course resources are kept but
marked so that parsing is refused, with the reason recorded by the caller.
HTML is accepted only from the importer (decision F10).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath, PureWindowsPath
from typing import Literal

from app.services.files.types import StoredFileInfo

Purpose = Literal["upload", "course_resource"]

# Extensions whose content is plain text. Code is text; the extension picks the label.
MARKDOWN_EXTENSIONS = frozenset({".md", ".markdown"})
CODE_LANGUAGES: dict[str, str] = {
    ".py": "python",
    ".ipynb": "json",
    ".m": "matlab",
    ".r": "r",
    ".jl": "julia",
    ".c": "c",
    ".h": "c",
    ".cpp": "cpp",
    ".cc": "cpp",
    ".hpp": "cpp",
    ".java": "java",
    ".js": "javascript",
    ".ts": "typescript",
    ".rs": "rust",
    ".go": "go",
    ".sh": "shell",
    ".sql": "sql",
    ".tex": "latex",
    ".json": "json",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".csv": "csv",
}
_TEXT_EXTENSIONS = frozenset({".txt", ".text", ".log"}) | MARKDOWN_EXTENSIONS | set(CODE_LANGUAGES)

EXTENSION_KINDS: dict[str, str] = {
    ".pdf": "pdf",
    ".docx": "docx",
    ".html": "html",
    ".htm": "html",
    ".vtt": "captions",
    ".srt": "captions",
    **{ext: "text" for ext in _TEXT_EXTENSIONS},
}
MIME_KINDS: dict[str, str] = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "text/html": "html",
    "text/plain": "text",
    "text/markdown": "text",
    "text/x-python": "text",
    "text/vtt": "captions",
    "application/x-subrip": "captions",
}
# Kinds that are all "plain text underneath" and may stand in for each other.
_TEXT_FAMILY = frozenset({"text", "captions"})


@dataclass(frozen=True)
class IntakeDecision:
    accepted: bool  # False: refuse the upload (only ever False for uploads)
    parse_allowed: bool  # False: keep the file but do not extract it
    reason: str | None  # machine-readable code when something is off


def extension_of(name: str | None) -> str:
    """Lower-case extension of a user/website-supplied name, '' if none. Pure string work."""
    if not name:
        return ""
    base = PureWindowsPath(PurePosixPath(name).name).name
    return PurePosixPath(base).suffix.lower()


def _compatible(declared: str, detected: str) -> bool:
    return declared == detected or (declared in _TEXT_FAMILY and detected in _TEXT_FAMILY)


def check_declared_type(
    file: StoredFileInfo,
    *,
    declared_name: str | None,
    declared_mime: str | None,
    purpose: Purpose,
) -> IntakeDecision:
    """Compare declared name/MIME with the detected kind; the more restrictive outcome wins."""
    detected = file.detected_kind
    reason: str | None = None

    if detected == "unknown":
        reason = "unrecognized_format"
    elif detected == "html" and purpose == "upload":
        reason = "html_upload_refused"
    else:
        declared_kind = EXTENSION_KINDS.get(extension_of(declared_name))
        mime = (declared_mime or "").split(";")[0].strip().lower()
        mime_kind = MIME_KINDS.get(mime)
        if declared_kind is not None and not _compatible(declared_kind, detected):
            reason = "type_mismatch"
        elif mime_kind is not None and not _compatible(mime_kind, detected):
            reason = "type_mismatch"

    if reason is None:
        return IntakeDecision(accepted=True, parse_allowed=True, reason=None)
    if purpose == "upload":
        return IntakeDecision(accepted=False, parse_allowed=False, reason=reason)
    return IntakeDecision(accepted=True, parse_allowed=False, reason=reason)
