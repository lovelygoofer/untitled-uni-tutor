"""Plain text, Markdown and code (stdlib only). Markdown is never rendered to HTML;
code is never executed. Which of the three applies comes from ``ParseHints``
(derived from the file's extension), because the bytes cannot tell them apart.
"""

from __future__ import annotations

import codecs
import re
from pathlib import Path

from app.services.extraction.types import (
    FAILED,
    W_LINE_TRUNCATED,
    W_MALFORMED,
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
_ATX_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$")
_LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+(.*)$")
_FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})[ \t]*([\w+#.-]*)")


def read_text(path: Path) -> str | None:
    """Decode UTF-8 (BOM optional) or UTF-16 with a BOM; None if invalid or contains NUL."""
    raw = path.read_bytes()
    encoding = (
        "utf-16" if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"
    )
    try:
        text = raw.decode(encoding)
    except UnicodeDecodeError:
        return None
    if "\x00" in text:
        return None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def cap_lines(text: str, limits: ExtractionLimits) -> tuple[list[str], list[ExtractionWarning]]:
    """Split into lines, cutting any line over the limit (with a warning per line)."""
    lines = text.split("\n")
    warnings: list[ExtractionWarning] = []
    for index, line in enumerate(lines):
        if len(line) > limits.text_max_line_chars:
            lines[index] = line[: limits.text_max_line_chars]
            warnings.append(
                ExtractionWarning(
                    W_LINE_TRUNCATED,
                    f"Line cut at {limits.text_max_line_chars} characters.",
                    {"line_start": index + 1, "line_end": index + 1},
                    {"length": len(line), "limit": "text_max_line_chars"},
                )
            )
    return lines, warnings


class TextParser:
    name = "text"
    kinds = frozenset({"text"})
    version = f"{PARSER_REVISION} (stdlib)"

    def parse(
        self,
        path: Path,
        *,
        limits: ExtractionLimits,
        hints: ParseHints,
        ocr: object | None = None,
    ) -> ParseOutput:
        text = read_text(path)
        if text is None:
            return failure(FAILED, W_MALFORMED, "The file is not valid UTF-8 or UTF-16 text.")
        lines, warnings = cap_lines(text, limits)
        collector = BlockCollector(limits.max_chars)
        try:
            if hints.text_format == "code":
                _code(lines, hints, collector)
            elif hints.text_format == "markdown":
                _markdown(lines, collector)
            else:
                _plain(lines, collector)
        except OutputFull:
            pass
        partial = bool(warnings)
        return finish(
            collector,
            warnings,
            partial=partial,
            metadata={"line_count": len(lines), "text_format": hints.text_format},
        )


def _code(lines: list[str], hints: ParseHints, collector: BlockCollector) -> None:
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    if lines:
        collector.add(
            Block(
                "code",
                "\n".join(lines),
                {"line_start": 1, "line_end": len(lines)},
                {"language": hints.language},
            )
        )


def _plain(lines: list[str], collector: BlockCollector) -> None:
    start: int | None = None
    for number, line in enumerate([*lines, ""], start=1):
        if line.strip():
            start = number if start is None else start
        elif start is not None:
            chunk = "\n".join(lines[start - 1 : number - 1]).strip()
            collector.add(Block("paragraph", chunk, {"line_start": start, "line_end": number - 1}))
            start = None


def _markdown(lines: list[str], collector: BlockCollector) -> None:
    paragraph_start: int | None = None
    fence: tuple[str, str, int] | None = None  # marker, language, start line

    def flush(end: int) -> None:
        nonlocal paragraph_start
        if paragraph_start is not None:
            chunk = "\n".join(lines[paragraph_start - 1 : end]).strip()
            location = {"line_start": paragraph_start, "line_end": end}
            collector.add(Block("paragraph", chunk, location))
            paragraph_start = None

    for number, line in enumerate(lines, start=1):
        if fence is not None:
            marker, language, start = fence
            if line.strip().startswith(marker):
                body = "\n".join(lines[start : number - 1])
                location = {"line_start": start, "line_end": number}
                collector.add(Block("code", body, location, {"language": language or None}))
                fence = None
            continue
        if opening := _FENCE.match(line):
            flush(number - 1)
            fence = (opening.group(1), opening.group(2), number)
            continue
        if heading := _ATX_HEADING.match(line):
            flush(number - 1)
            location = {"line_start": number, "line_end": number}
            level = len(heading.group(1))
            collector.add(Block("heading", heading.group(2).strip(), location, {"level": level}))
            continue
        if item := _LIST_ITEM.match(line):
            flush(number - 1)
            location = {"line_start": number, "line_end": number}
            collector.add(Block("list_item", item.group(1).strip(), location))
            continue
        if line.strip():
            paragraph_start = number if paragraph_start is None else paragraph_start
        else:
            flush(number - 1)
    if fence is not None:  # unterminated fence: keep the rest as code
        marker, language, start = fence
        body = "\n".join(lines[start:])
        location = {"line_start": start, "line_end": len(lines)}
        collector.add(Block("code", body, location, {"language": language or None}))
    flush(len(lines))
