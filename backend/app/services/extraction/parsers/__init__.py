"""Tier-1 parsers and their registry (docs/specs/file-ingestion.md section 7)."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from app.services.extraction.types import ExtractionLimits, ParseHints, ParseOutput


class Parser(Protocol):
    name: str
    version: str
    kinds: frozenset[str]  # detected_kind values it handles

    def parse(
        self,
        path: Path,
        *,
        limits: ExtractionLimits,
        hints: ParseHints,
        ocr: object | None = None,
    ) -> ParseOutput: ...


def get_parser(kind: str) -> Parser | None:
    """The parser for a detected kind, or None (imports are lazy to keep startup light)."""
    if kind == "pdf":
        from app.services.extraction.parsers.pdf import PdfParser

        return PdfParser()
    if kind == "docx":
        from app.services.extraction.parsers.docx import DocxParser

        return DocxParser()
    if kind == "html":
        from app.services.extraction.parsers.html import HtmlParser

        return HtmlParser()
    if kind == "text":
        from app.services.extraction.parsers.text import TextParser

        return TextParser()
    if kind == "captions":
        from app.services.extraction.parsers.captions import CaptionsParser

        return CaptionsParser()
    return None
