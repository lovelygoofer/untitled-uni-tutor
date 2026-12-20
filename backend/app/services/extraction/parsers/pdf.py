"""Native PDF text extraction with pypdfium2 (decision F2). No OCR, nothing executed.

Text comes per page from PDFium's text layer. JavaScript, forms and attachments are
never run or extracted. A page without a text layer is reported, not guessed at.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw
from pypdfium2.version import PDFIUM_INFO, PYPDFIUM_INFO

from app.services.extraction.types import (
    FAILED,
    NEEDS_OCR,
    REJECTED,
    W_ENCRYPTED,
    W_LIMIT_EXCEEDED,
    W_MALFORMED,
    W_MATH_UNRELIABLE,
    W_NO_TEXT_LAYER,
    W_TRUNCATED,
    W_UNREADABLE_SECTION,
    Block,
    BlockCollector,
    ExtractionLimits,
    ExtractionWarning,
    OutputFull,
    ParseHints,
    ParseOutput,
    failure,
    finish,
)

PARSER_REVISION = "1"
_PARAGRAPH_BREAK = re.compile(r"\n[ \t]*\n+")
_METADATA_MAX_CHARS = 1000


def _is_mathy(char: str) -> bool:
    code = ord(char)
    return (
        0x2200 <= code <= 0x22FF  # mathematical operators
        or 0x2A00 <= code <= 0x2AFF  # supplemental operators
        or 0x0391 <= code <= 0x03C9  # Greek letters
        or 0x2190 <= code <= 0x21FF  # arrows
        or 0x1D400 <= code <= 0x1D7FF  # mathematical alphanumerics
        or code in (0xFFFD, 0xFFFE)  # glyphs PDFium could not map (common with math fonts)
    )


def math_looks_unreliable(text: str) -> bool:
    """Heuristic for math-heavy pages, whose native text is not trustworthy (spec 4)."""
    visible = [c for c in text if not c.isspace()]
    if not visible:
        return False
    symbols = sum(1 for c in visible if _is_mathy(c))
    return symbols >= 5 and symbols / len(visible) >= 0.02


class PdfParser:
    name = "pdf-native"
    kinds = frozenset({"pdf"})
    version = f"{PARSER_REVISION} (pypdfium2 {PYPDFIUM_INFO}; pdfium {PDFIUM_INFO})"

    def parse(
        self,
        path: Path,
        *,
        limits: ExtractionLimits,
        hints: ParseHints,
        ocr: object | None = None,
    ) -> ParseOutput:
        truncated_file = _missing_eof_marker(path)
        try:
            document = pdfium.PdfDocument(path)
        except pdfium.PdfiumError as exc:
            if exc.err_code == pdfium_raw.FPDF_ERR_PASSWORD:
                return failure(FAILED, W_ENCRYPTED, "The PDF is password-protected.")
            if truncated_file:
                return failure(FAILED, W_TRUNCATED, "The PDF ends unexpectedly.")
            return failure(FAILED, W_MALFORMED, "The PDF could not be opened.", error=str(exc))

        try:
            return self._extract(document, limits, truncated_file)
        finally:
            document.close()

    def _extract(
        self, document: pdfium.PdfDocument, limits: ExtractionLimits, truncated_file: bool
    ) -> ParseOutput:
        page_count = len(document)
        if page_count <= 0:
            return failure(FAILED, W_MALFORMED, "The PDF reports no pages.", page_count=page_count)
        if page_count > limits.pdf_max_pages:
            return failure(
                REJECTED,
                W_LIMIT_EXCEEDED,
                f"The PDF has {page_count} pages; the limit is {limits.pdf_max_pages}.",
                limit="pdf_max_pages",
                value=page_count,
                max=limits.pdf_max_pages,
            )

        metadata = _metadata(document, page_count)
        collector = BlockCollector(limits.max_chars)
        warnings: list[ExtractionWarning] = []
        pages_with_text = 0
        partial = False
        if truncated_file:
            warnings.append(
                ExtractionWarning(W_TRUNCATED, "The PDF ends unexpectedly; it may be incomplete.")
            )
            partial = True

        try:
            for index in range(page_count):
                number = index + 1
                if index:
                    collector.add(Block("page_break", "", {"page": number}))
                try:
                    text = _page_text(document, index)
                except pdfium.PdfiumError:
                    partial = True
                    warnings.append(
                        ExtractionWarning(
                            W_UNREADABLE_SECTION, "This page could not be read.", {"page": number}
                        )
                    )
                    continue
                if not text.strip():
                    partial = True
                    warnings.append(
                        ExtractionWarning(
                            W_NO_TEXT_LAYER,
                            "This page has no text layer (scanned or image-only); "
                            "OCR would be needed.",
                            {"page": number},
                        )
                    )
                    continue
                pages_with_text += 1
                if math_looks_unreliable(text):
                    warnings.append(
                        ExtractionWarning(
                            W_MATH_UNRELIABLE,
                            "This page looks math-heavy; extracted formulas may be wrong.",
                            {"page": number},
                        )
                    )
                for paragraph in _PARAGRAPH_BREAK.split(text):
                    if paragraph.strip():
                        collector.add(Block("paragraph", paragraph.strip(), {"page": number}))
        except OutputFull:
            pass

        output = finish(
            collector,
            warnings,
            partial=partial,
            page_count=page_count,
            pages_with_text=pages_with_text,
            metadata=metadata,
        )
        if pages_with_text == 0 and not collector.truncated:
            if any(w.code == W_NO_TEXT_LAYER for w in warnings):
                output.status = NEEDS_OCR  # no OCR engine in Tier 1
            elif any(w.code == W_UNREADABLE_SECTION for w in warnings):
                output.status = FAILED
        return output


def _page_text(document: pdfium.PdfDocument, index: int) -> str:
    page = document.get_page(index)
    try:
        textpage = page.get_textpage()
        try:
            text = textpage.get_text_range()
        finally:
            textpage.close()
    finally:
        page.close()
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _missing_eof_marker(path: Path) -> bool:
    size = path.stat().st_size
    with open(path, "rb") as handle:
        handle.seek(max(0, size - 2048))
        return b"%%EOF" not in handle.read()


def _metadata(document: pdfium.PdfDocument, page_count: int) -> dict[str, Any]:
    metadata: dict[str, Any] = {"page_count": page_count}
    try:
        version = document.get_version()
        if version:
            metadata["pdf_version"] = f"{version // 10}.{version % 10}"
        for key, value in document.get_metadata_dict(skip_empty=True).items():
            metadata[key.lower()] = str(value)[:_METADATA_MAX_CHARS]
        width, height = document.get_page_size(0)
        metadata["first_page_size_pt"] = [round(width, 2), round(height, 2)]
    except Exception:  # metadata is best effort and never fails an extraction
        pass
    return metadata
