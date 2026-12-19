"""Content sniffing for stored files (docs/specs/file-ingestion.md section 5, step 2).

The detected kind comes from the bytes only: magic numbers (``filetype``) plus
format-specific checks. Filenames and declared MIME types are never consulted here;
comparing them with the result is the job of ``intake.check_declared_type``.

Kinds: ``pdf``, ``docx``, ``html``, ``text``, ``captions``, ``image``, ``unknown``.
Text and code share the kind ``text``; the extension later decides the language label.
"""

from __future__ import annotations

import codecs
import logging
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import filetype

logger = logging.getLogger(__name__)

HEAD_BYTES = 64 * 1024
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
DOCM_MIME = "application/vnd.ms-word.document.macroEnabled.12"
# Non-standard label: a password-protected Office Open XML package (Word, Excel or
# PowerPoint) is an OLE container holding an "EncryptedPackage" stream.
ENCRYPTED_OOXML_MIME = "application/x-encrypted-ooxml"
OLE_MIME = "application/x-ole-storage"

_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_ENCRYPTED_PACKAGE = "EncryptedPackage".encode("utf-16-le")
_SRT_START = re.compile(r"^\d+[ \t]*\r?\n\d{1,2}:\d{2}:\d{2}[,.]\d{3}[ \t]*-->")
_HTML_START = re.compile(
    r"^(<!--.*?-->\s*)*<(!doctype\s+html|html[\s>])", re.IGNORECASE | re.DOTALL
)
_HTML_TAGS = re.compile(r"<(head|body)[\s>]", re.IGNORECASE)
_MAX_CONTENT_TYPES_BYTES = 1024 * 1024
_TEXT_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class Detection:
    kind: str
    mime: str | None


UNKNOWN = Detection("unknown", None)


def detect(path: Path) -> Detection:
    """Classify a file by its content. Never raises: failures yield ``unknown``."""
    try:
        return _detect(path)
    except Exception:  # detection must never break ingest
        logger.warning("Content sniffing failed; file marked unknown.", exc_info=True)
        return UNKNOWN


def _detect(path: Path) -> Detection:
    with open(path, "rb") as handle:
        head = handle.read(HEAD_BYTES)

    if b"%PDF-" in head[:1024]:
        return Detection("pdf", "application/pdf")
    if head.startswith(_OLE_MAGIC):
        if _ENCRYPTED_PACKAGE in head:
            return Detection("docx", ENCRYPTED_OOXML_MIME)
        return Detection("unknown", OLE_MIME)
    if head.startswith((b"PK\x03\x04", b"PK\x05\x06")):
        return _detect_zip(path, head)

    guess = filetype.guess(head) if head else None
    if guess is not None:
        if guess.mime.startswith("image/"):
            return Detection("image", guess.mime)
        return Detection("unknown", guess.mime)

    text = _decode_start(path, head)
    if text is None:
        return UNKNOWN
    start = text.lstrip("\ufeff \t\r\n")
    if start.startswith("WEBVTT"):
        return Detection("captions", "text/vtt")
    if _SRT_START.match(start):
        return Detection("captions", "application/x-subrip")
    if _HTML_START.match(start) or _HTML_TAGS.search(start[:4096]):
        return Detection("html", "text/html")
    return Detection("text", "text/plain")


def _detect_zip(path: Path, head: bytes) -> Detection:
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            if "word/document.xml" not in names:
                return Detection("unknown", "application/zip")
            if "word/vbaProject.bin" in names:
                return Detection("unknown", DOCM_MIME)
            if "[Content_Types].xml" in names:
                info = archive.getinfo("[Content_Types].xml")
                if info.file_size <= _MAX_CONTENT_TYPES_BYTES:
                    with archive.open(info) as entry:
                        content_types = entry.read(_MAX_CONTENT_TYPES_BYTES)
                    if b"macroEnabled" in content_types:
                        return Detection("unknown", DOCM_MIME)
            return Detection("docx", DOCX_MIME)
    except (zipfile.BadZipFile, OSError, KeyError, RuntimeError, NotImplementedError):
        # Unreadable directory (often a truncated download). Keep it recognizable as a
        # Word file when the local headers say so, so extraction reports "truncated".
        if b"word/" in head:
            return Detection("docx", DOCX_MIME)
        return Detection("unknown", "application/zip")


def _decode_start(path: Path, head: bytes) -> str | None:
    """Return the decoded start of a valid text file, or None if it is not text.

    Valid means UTF-8 (optionally with BOM), or UTF-16 with a BOM, with no NUL
    characters anywhere in the file.
    """
    if head.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        encoding = "utf-16"
    else:
        encoding = "utf-8-sig"
    decoder = codecs.getincrementaldecoder(encoding)(errors="strict")
    start = ""
    try:
        with open(path, "rb") as handle:
            while chunk := handle.read(_TEXT_CHUNK):
                decoded = decoder.decode(chunk)
                if "\x00" in decoded:
                    return None
                if len(start) < 8192:
                    start += decoded[: 8192 - len(start)]
            tail = decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return None
    if "\x00" in tail:
        return None
    return start
