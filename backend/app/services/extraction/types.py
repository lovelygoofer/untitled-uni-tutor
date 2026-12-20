"""Types shared by the extraction service, the parsers and the worker process.

Everything here is plain data (picklable) because parse results travel from the
worker process back to the parent through a pipe. Nothing here imports the database.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

# Extraction status (docs/specs/file-ingestion.md section 4).
SUCCEEDED = "succeeded"
PARTIAL = "partial"
NEEDS_OCR = "needs_ocr"
EMPTY = "empty"
UNSUPPORTED = "unsupported"
FAILED = "failed"
REJECTED = "rejected"
STATUSES = frozenset({SUCCEEDED, PARTIAL, NEEDS_OCR, EMPTY, UNSUPPORTED, FAILED, REJECTED})

# Warning codes. The first group is the spec's table; the rest are additions
# documented in docs/EXTRACTION.md.
W_ENCRYPTED = "encrypted"
W_MALFORMED = "malformed"
W_TRUNCATED = "truncated"
W_UNREADABLE_SECTION = "unreadable_section"
W_OUTPUT_TRUNCATED = "output_truncated"
W_LIMIT_EXCEEDED = "limit_exceeded"
W_MATH_UNRELIABLE = "math_extraction_unreliable"
W_UNRECOGNIZED = "unrecognized_format"
W_MACRO_ENABLED = "macro_enabled"
W_LINE_TRUNCATED = "line_truncated"
W_TIMEOUT = "timeout"
W_WORKER_CRASHED = "worker_crashed"
W_NO_TEXT_LAYER = "no_text_layer"
W_MEMORY_LIMIT_UNAVAILABLE = "memory_limit_unavailable"

BlockType = Literal[
    "heading", "paragraph", "list_item", "table", "code", "equation", "cue", "image", "page_break"
]
TextFormat = Literal["plain", "markdown", "code"]


@dataclass(frozen=True)
class ExtractionLimits:
    """Preflight and output limits; values come from ``Settings`` (all configurable)."""

    max_chars: int = 5_000_000
    pdf_max_pages: int = 1000
    docx_max_entries: int = 1000
    docx_max_uncompressed_bytes: int = 100 * 1024 * 1024
    docx_max_compression_ratio: int = 100
    html_max_bytes: int = 10 * 1024 * 1024
    html_max_elements: int = 200_000
    html_max_depth: int = 512
    text_max_line_chars: int = 100_000

    @classmethod
    def from_settings(cls, settings: Any) -> ExtractionLimits:
        return cls(
            max_chars=settings.extraction_max_chars,
            pdf_max_pages=settings.pdf_max_pages,
            docx_max_entries=settings.docx_max_entries,
            docx_max_uncompressed_bytes=settings.docx_max_uncompressed_bytes,
            docx_max_compression_ratio=settings.docx_max_compression_ratio,
            html_max_bytes=settings.html_max_bytes,
            html_max_elements=settings.html_max_elements,
            html_max_depth=settings.html_max_depth,
            text_max_line_chars=settings.text_max_line_chars,
        )

    def as_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass(frozen=True)
class ParseHints:
    """What the bytes cannot tell: for text files, plain vs Markdown vs code."""

    text_format: TextFormat = "plain"
    language: str | None = None


@dataclass
class Block:
    block_type: BlockType
    text: str
    location: dict[str, Any] = field(default_factory=dict)
    attrs: dict[str, Any] | None = None
    confidence: float | None = None  # OCR/vision only; None for native text


@dataclass
class ExtractionWarning:
    code: str
    message: str
    location: dict[str, Any] | None = None
    details: dict[str, Any] | None = None

    def as_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.location is not None:
            data["location"] = self.location
        if self.details is not None:
            data["details"] = self.details
        return data


@dataclass
class ParseOutput:
    status: str
    blocks: list[Block] = field(default_factory=list)
    warnings: list[ExtractionWarning] = field(default_factory=list)
    page_count: int | None = None
    pages_with_text: int | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def char_count(self) -> int:
        return sum(len(block.text) for block in self.blocks)


def failure(status: str, code: str, message: str, **details: Any) -> ParseOutput:
    """A result with no blocks and one warning (failed / rejected / unsupported)."""
    warning = ExtractionWarning(code=code, message=message, details=details or None)
    return ParseOutput(status=status, warnings=[warning])


class OutputFull(Exception):
    """Raised by ``BlockCollector`` when the character budget is used up."""


class BlockCollector:
    """Collects blocks and enforces the total character limit (spec section 7).

    When the budget runs out, the block that crosses it is cut at the limit, the
    ``output_truncated`` flag is set, and ``OutputFull`` stops the parser. Parsers
    catch it and return what they have as ``partial``.
    """

    def __init__(self, max_chars: int) -> None:
        self.blocks: list[Block] = []
        self.max_chars = max_chars
        self.chars = 0
        self.truncated = False

    def add(self, block: Block) -> None:
        if self.truncated:
            raise OutputFull
        remaining = self.max_chars - self.chars
        if len(block.text) > remaining:
            block.text = block.text[:remaining]
            self.truncated = True
        self.chars += len(block.text)
        if block.text or block.block_type == "page_break":
            self.blocks.append(block)
        if self.truncated:
            raise OutputFull

    def truncation_warning(self) -> ExtractionWarning:
        return ExtractionWarning(
            code=W_OUTPUT_TRUNCATED,
            message=f"Extraction stopped at the limit of {self.max_chars} characters.",
            details={"limit": "extraction_max_chars", "max_chars": self.max_chars},
        )


def finish(
    collector: BlockCollector,
    warnings: list[ExtractionWarning],
    *,
    partial: bool = False,
    page_count: int | None = None,
    pages_with_text: int | None = None,
    metadata: dict[str, Any] | None = None,
) -> ParseOutput:
    """Common status rule: no text is ``empty``; any loss is ``partial``."""
    if collector.truncated:
        warnings = [*warnings, collector.truncation_warning()]
        partial = True
    has_text = any(block.text.strip() for block in collector.blocks)
    if not has_text:
        status = EMPTY  # parsers report "failed" themselves when nothing could be read
    else:
        status = PARTIAL if partial else SUCCEEDED
    return ParseOutput(
        status=status,
        blocks=collector.blocks,
        warnings=warnings,
        page_count=page_count,
        pages_with_text=pages_with_text,
        metadata=metadata or {},
    )
