"""WebVTT and SRT captions (stdlib only): one ``cue`` block per caption, with times.

Formatting tags are removed; a WebVTT voice tag (``<v Name>``) becomes the speaker.
"""

from __future__ import annotations

import re
from pathlib import Path

from app.services.extraction.parsers.text import cap_lines, read_text
from app.services.extraction.types import (
    FAILED,
    W_MALFORMED,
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
_TIMING = re.compile(
    r"^\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{3})\s*-->\s*((?:\d+:)?\d{1,2}:\d{2}[.,]\d{3})"
)
_VOICE = re.compile(r"<v(?:\.[^ >]*)?\s+([^>]+)>")
_TAG = re.compile(r"<[^>]*>")


def _to_ms(stamp: str) -> int:
    parts = stamp.replace(",", ".").split(":")
    seconds = float(parts[-1])
    minutes = int(parts[-2])
    hours = int(parts[-3]) if len(parts) == 3 else 0
    return int(round(((hours * 60 + minutes) * 60 + seconds) * 1000))


class CaptionsParser:
    name = "captions"
    kinds = frozenset({"captions"})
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
            return failure(FAILED, W_MALFORMED, "The captions file is not valid text.")
        lines, warnings = cap_lines(text, limits)
        is_vtt = text.lstrip("\ufeff \n").startswith("WEBVTT")
        collector = BlockCollector(limits.max_chars)
        cues = 0
        broken = 0

        groups: list[tuple[int, list[str]]] = []
        current: list[str] = []
        start_line = 1
        for number, line in enumerate([*lines, ""], start=1):
            if line.strip():
                if not current:
                    start_line = number
                current.append(line)
            elif current:
                groups.append((start_line, current))
                current = []

        try:
            for start_line, group in groups:
                timing_index = next((i for i, line in enumerate(group) if "-->" in line), None)
                if timing_index is None:
                    continue  # WEBVTT header, NOTE/STYLE blocks, SRT noise
                match = _TIMING.match(group[timing_index])
                if not match:
                    broken += 1
                    warnings.append(
                        ExtractionWarning(
                            W_UNREADABLE_SECTION,
                            "A caption has an unreadable timestamp.",
                            {"line_start": start_line + timing_index},
                        )
                    )
                    continue
                raw = " ".join(group[timing_index + 1 :])
                voice = _VOICE.search(raw)
                spoken = " ".join(_TAG.sub("", raw).split())
                if not spoken:
                    continue
                cues += 1
                attrs = {"speaker": voice.group(1).strip()} if voice else None
                location = {"start_ms": _to_ms(match.group(1)), "end_ms": _to_ms(match.group(2))}
                collector.add(Block("cue", spoken, location, attrs))
        except OutputFull:
            pass

        if cues == 0 and broken:
            output = failure(FAILED, W_MALFORMED, "No caption could be read.")
            output.warnings.extend(warnings)
            return output
        return finish(
            collector,
            warnings,
            partial=bool(warnings),
            metadata={"format": "webvtt" if is_vtt else "srt", "cue_count": cues},
        )
