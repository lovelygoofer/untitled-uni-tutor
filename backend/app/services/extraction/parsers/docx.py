"""DOCX extraction with python-docx: paragraphs, headings, list items and tables.

The zip container is checked *before* any XML is parsed (spec section 7): entry count,
duplicate names, encrypted entries, declared uncompressed size, compression ratio,
and the actual inflated size of every entry. Macro-enabled documents are refused.
python-docx parses XML with entity resolution off (``resolve_entities=False``); a
test keeps it that way. Headers, footers, footnotes, comments and text boxes are not
extracted in Tier 1.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any

import docx
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.services.extraction.types import (
    FAILED,
    REJECTED,
    W_ENCRYPTED,
    W_LIMIT_EXCEEDED,
    W_MACRO_ENABLED,
    W_MALFORMED,
    W_TRUNCATED,
    Block,
    BlockCollector,
    ExtractionLimits,
    OutputFull,
    ParseHints,
    ParseOutput,
    failure,
    finish,
)

PARSER_REVISION = "1"
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_HEADING_STYLE = re.compile(r"^heading\s+(\d)$", re.IGNORECASE)
_INFLATE_CHUNK = 64 * 1024
_METADATA_MAX_CHARS = 1000


class DocxParser:
    name = "docx"
    kinds = frozenset({"docx"})
    version = f"{PARSER_REVISION} (python-docx {docx.__version__})"

    def parse(
        self,
        path: Path,
        *,
        limits: ExtractionLimits,
        hints: ParseHints,
        ocr: object | None = None,
    ) -> ParseOutput:
        with open(path, "rb") as handle:
            head = handle.read(8)
        if head.startswith(_OLE_MAGIC):
            return failure(FAILED, W_ENCRYPTED, "The document is password-protected.")

        problem = _check_container(path, head, limits)
        if problem is not None:
            return problem

        try:
            document = docx.Document(str(path))
        except Exception as exc:  # python-docx raises many types for broken packages
            return failure(
                FAILED, W_MALFORMED, "The document could not be parsed.", error=type(exc).__name__
            )
        return _extract(document, limits)


def _check_container(path: Path, head: bytes, limits: ExtractionLimits) -> ParseOutput | None:
    try:
        archive = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError):
        if head.startswith(b"PK\x03\x04"):
            return failure(FAILED, W_TRUNCATED, "The document ends unexpectedly.")
        return failure(FAILED, W_MALFORMED, "The document is not a valid DOCX package.")

    with archive:
        infos = archive.infolist()
        if len(infos) > limits.docx_max_entries:
            return failure(
                REJECTED,
                W_LIMIT_EXCEEDED,
                f"The package has {len(infos)} entries; the limit is {limits.docx_max_entries}.",
                limit="docx_max_entries",
                value=len(infos),
                max=limits.docx_max_entries,
            )
        names = [info.filename for info in infos]
        if len(set(names)) != len(names):
            return failure(REJECTED, W_MALFORMED, "The package has duplicate entry names.")
        if any(info.flag_bits & 0x1 for info in infos):
            return failure(FAILED, W_ENCRYPTED, "The package contains encrypted entries.")
        if "word/vbaProject.bin" in names:
            return failure(REJECTED, W_MACRO_ENABLED, "Macro-enabled documents are refused.")

        declared_total = sum(info.file_size for info in infos)
        if declared_total > limits.docx_max_uncompressed_bytes:
            return _too_big(declared_total, limits)
        for info in infos:
            if info.file_size and (
                info.compress_size == 0
                or info.file_size / info.compress_size > limits.docx_max_compression_ratio
            ):
                return failure(
                    REJECTED,
                    W_LIMIT_EXCEEDED,
                    "An entry is compressed more than the allowed ratio (possible zip bomb).",
                    limit="docx_max_compression_ratio",
                    max=limits.docx_max_compression_ratio,
                )

        # Count the real bytes while inflating; never trust the declared sizes alone.
        actual_total = 0
        try:
            for info in infos:
                actual = 0
                with archive.open(info) as entry:
                    while chunk := entry.read(_INFLATE_CHUNK):
                        actual += len(chunk)
                        actual_total += len(chunk)
                        if actual > info.file_size or (
                            actual_total > limits.docx_max_uncompressed_bytes
                        ):
                            return _too_big(actual_total, limits)
        except (zipfile.BadZipFile, EOFError, OSError, ValueError):
            return failure(FAILED, W_TRUNCATED, "Part of the document is damaged or cut off.")
        except (NotImplementedError, RuntimeError):
            return failure(FAILED, W_MALFORMED, "The package uses an unsupported zip feature.")
    return None


def _too_big(size: int, limits: ExtractionLimits) -> ParseOutput:
    return failure(
        REJECTED,
        W_LIMIT_EXCEEDED,
        "The document is larger than the allowed uncompressed size.",
        limit="docx_max_uncompressed_bytes",
        value=size,
        max=limits.docx_max_uncompressed_bytes,
    )


def _style_name(paragraph: Paragraph) -> str:
    try:
        style = paragraph.style
        return (style.name or "") if style is not None else ""
    except Exception:
        return ""


def _extract(document: Any, limits: ExtractionLimits) -> ParseOutput:
    collector = BlockCollector(limits.max_chars)
    paragraph_index = 0
    table_index = 0
    try:
        for item in document.iter_inner_content():
            if isinstance(item, Paragraph):
                paragraph_index += 1
                text = item.text.strip()
                if not text:
                    continue
                style = _style_name(item)
                location = {"paragraph": paragraph_index}
                heading = _HEADING_STYLE.match(style)
                if heading or style.lower() == "title":
                    level = int(heading.group(1)) if heading else 1
                    collector.add(Block("heading", text, location, {"level": level}))
                elif style.lower().startswith("list") or _has_numbering(item):
                    collector.add(Block("list_item", text, location))
                else:
                    collector.add(Block("paragraph", text, location))
            elif isinstance(item, Table):
                table_index += 1
                rows = [[cell.text.strip() for cell in row.cells] for row in item.rows]
                fallback = "\n".join(" | ".join(row) for row in rows)
                collector.add(
                    Block("table", fallback, {"table_index": table_index}, {"rows": rows})
                )
    except OutputFull:
        pass

    metadata = _metadata(document)
    metadata.update({"paragraph_count": paragraph_index, "table_count": table_index})
    return finish(collector, [], metadata=metadata)


def _has_numbering(paragraph: Paragraph) -> bool:
    properties = paragraph._p.pPr
    return properties is not None and properties.numPr is not None


def _metadata(document: Any) -> dict[str, Any]:
    # Author fields are deliberately left out: not needed, and personal data.
    metadata: dict[str, Any] = {}
    try:
        props = document.core_properties
        for key in ("title", "subject", "keywords", "language", "category"):
            value = getattr(props, key, None)
            if value:
                metadata[key] = str(value)[:_METADATA_MAX_CHARS]
        for key in ("created", "modified"):
            value = getattr(props, key, None)
            if value is not None:
                metadata[key] = value.isoformat()
    except Exception:  # best effort
        pass
    return metadata
