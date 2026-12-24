"""Pure helpers that turn OCW metadata into categories, rights and plain text."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterable
from typing import Any

from bs4 import BeautifulSoup

from app.services.providers.base import ParsedAssignment, ParsedResource

# OCW "learning resource types" → our category (§5, resources.category).
CATEGORY_BY_LRT: dict[str, str] = {
    "lecture notes": "lecture_notes",
    "lecture videos": "lecture_video",
    "lecture audio": "lecture_audio",
    "problem sets": "problem_set",
    "problem set solutions": "problem_set_solution",
    "assignments": "problem_set",
    "programming assignments": "problem_set",
    "written assignments": "problem_set",
    "exams": "exam",
    "exam solutions": "exam_solution",
    "supplemental exam materials": "exam_supplement",
    "readings": "reading",
    "online textbook": "reading",
    "recitation notes": "recitation_notes",
    "recitation videos": "recitation_video",
    "problem-solving videos": "worked_example",
    "worked examples": "worked_example",
    "projects": "project",
    "projects with examples": "project",
    "lecture slides": "lecture_notes",
    "tools": "tool",
    "instructor insights": "instructor_insights",
}

SOLUTION_CATEGORIES = {"problem_set_solution", "exam_solution"}
ASSIGNMENT_CATEGORIES = {"problem_set": "problem_set", "exam": "exam"}
SOLUTION_FOR = {"problem_set": "problem_set_solution", "exam": "exam_solution"}

# Categories ticked for download by default when the rights allow it.
DEFAULT_SELECTED = {
    "lecture_notes",
    "problem_set",
    "problem_set_solution",
    "exam",
    "exam_solution",
    "exam_supplement",
    "reading",
    "recitation_notes",
    "project",
    "syllabus",
}

COURSE_FALLBACK_LICENSE = "https://creativecommons.org/licenses/by-nc-sa/4.0/"


def parse_python_literal(value: Any) -> Any:
    """OCW stores some fields as the ``repr`` of a Python value; decode them safely."""
    if isinstance(value, str) and value[:1] in "[{":
        try:
            return ast.literal_eval(value)
        except (ValueError, SyntaxError, MemoryError, RecursionError):
            return None
    return value


def parse_instructors(value: Any) -> list[str]:
    data = parse_python_literal(value)
    names: list[str] = []
    if isinstance(data, list):
        for entry in data:
            if isinstance(entry, dict):
                name = entry.get("title") or " ".join(
                    str(entry.get(k, "")).strip()
                    for k in ("salutation", "first_name", "last_name")
                    if entry.get(k)
                )
                if name:
                    names.append(str(name).strip())
            elif isinstance(entry, str) and entry.strip():
                names.append(entry.strip())
    elif isinstance(data, str) and data.strip():
        names.append(data.strip())
    return names


def string_list(value: Any) -> list[str]:
    data = parse_python_literal(value)
    if isinstance(data, list):
        return [str(v) for v in data if isinstance(v, str | int | float)]
    if isinstance(data, str) and data:
        return [data]
    return []


_NAV_NOISE = re.compile(
    r"^\s*«?\s*\[?\s*Previous\s*\]?\s*\|\s*\[?\s*Next\s*\]?\s*»?\s*$", re.IGNORECASE
)


_BLOCKS = [
    "p",
    "div",
    "li",
    "ul",
    "ol",
    "tr",
    "table",
    "section",
    "article",
    "pre",
    "blockquote",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "dt",
    "dd",
]


def html_to_text(html: str | None, *, limit: int = 20000) -> str | None:
    """Plain text from untrusted HTML, one line per block. Nothing is executed or rendered."""
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "iframe", "object", "embed", "noscript", "template"]):
        tag.decompose()
    for br in soup.find_all("br"):
        br.replace_with("\n")
    for tag in soup.find_all(_BLOCKS):
        tag.append("\n")
    lines = []
    for line in soup.get_text().splitlines():
        line = " ".join(line.split())
        if line and not _NAV_NOISE.match(line):
            lines.append(line)
    text = "\n".join(lines).strip()
    return text[:limit] or None


_SPACE_BEFORE_PUNCT = re.compile(r"\s+([,.;:!?)\]])")
_SPACE_AFTER_OPEN = re.compile(r"([(\[])\s+")
_STRUCTURE = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "tr", "pre", "blockquote", "dt", "dd"]


def html_to_blocks(
    html: str | None, *, limit: int = 20000, max_blocks: int = 600
) -> list[dict[str, Any]] | None:
    """The page's structure as plain-text blocks, in source order (#80).

    Each block is ``{"kind": "heading", "level": 1-6, "text"}``, ``{"kind":
    "paragraph" | "list_item", "text"}`` or ``{"kind": "table_row", "cells": [...],
    "header": bool}``. Only text is kept: the untrusted HTML is never rendered or run.
    """
    if not html:
        return None
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "iframe", "object", "embed", "noscript", "template"]):
        tag.decompose()
    blocks: list[dict[str, Any]] = []
    used = 0

    def clean(text: str) -> str:
        # Inline elements are joined with spaces; drop the ones before punctuation.
        text = " ".join(text.split())
        return _SPACE_BEFORE_PUNCT.sub(r"\1", _SPACE_AFTER_OPEN.sub(r"\1", text))

    def wraps_rows(el: Any) -> bool:
        # OCW sometimes wraps a whole table in <p>; such a wrapper is not a block.
        return el.name != "tr" and el.find("tr") is not None

    for el in soup.find_all(_STRUCTURE):
        if wraps_rows(el):
            continue
        # A block inside another block (a <p> in an <li> or a cell) is part of it.
        if any(not wraps_rows(parent) for parent in el.find_parents(_STRUCTURE)):
            continue
        if el.name == "tr":
            cells = [clean(c.get_text(" ")) for c in el.find_all(["th", "td"])]
            if not any(cells):
                continue
            block: dict[str, Any] = {
                "kind": "table_row",
                "cells": cells,
                "header": all(c.name == "th" for c in el.find_all(["th", "td"])),
            }
            size = sum(len(c) for c in cells)
        else:
            text = clean(el.get_text(" "))
            if not text or _NAV_NOISE.match(text):
                continue
            if el.name[0] == "h" and el.name[1:].isdigit():
                block = {"kind": "heading", "level": int(el.name[1:]), "text": text}
            elif el.name == "li":
                block = {"kind": "list_item", "text": text}
            else:
                block = {"kind": "paragraph", "text": text}
            size = len(text)
        if used + size > limit or len(blocks) >= max_blocks:
            break
        used += size
        blocks.append(block)
    return blocks or None


_SOLUTION_WORD = re.compile(r"\bsol(ution)?s?\b|\banswers?\b|sol\.pdf$|sol$", re.IGNORECASE)


def category_for(lrts: Iterable[str], title: str, filename: str) -> tuple[str, str]:
    """Return ``(category, source)``; source is ``provider`` or ``heuristic``.

    OCW often tags a solution with both "Exams" and "Exam Solutions", so a solution
    type wins over its problem type, and a title that says "solutions" turns a
    problem category into the matching solution category.
    """
    mapped = [CATEGORY_BY_LRT.get(lrt.strip().lower()) for lrt in lrts]
    mapped = [c for c in mapped if c]
    if mapped:
        for c in mapped:
            if c in SOLUTION_CATEGORIES:
                return c, "provider"
        category = mapped[0]
        if category in SOLUTION_FOR and _SOLUTION_WORD.search(f"{title} {filename}"):
            return SOLUTION_FOR[category], "heuristic"
        return category, "provider"
    hay = f"{title} {filename}".lower()
    if re.search(r"syllabus", hay):
        return "syllabus", "heuristic"
    if re.search(r"exam|quiz|midterm|final", hay):
        return ("exam_solution" if re.search(r"sol", hay) else "exam"), "heuristic"
    if re.search(r"\b(ps|pset|problem ?set|hw|homework|assignment)|_ps\d|prb", hay):
        return ("problem_set_solution" if re.search(r"sol", hay) else "problem_set"), "heuristic"
    if re.search(r"lec(ture)?[\s_-]*\d|notes", hay):
        return "lecture_notes", "heuristic"
    if re.search(r"reading|chapter|ch\d", hay):
        return "reading", "heuristic"
    return "other", "heuristic"


CAPTION_MIME = frozenset({"application/x-subrip", "text/vtt", "text/srt", "application/srt"})
# Types that say nothing about the content; only then may a file name decide.
GENERIC_MIME = frozenset({"", "text/plain", "application/octet-stream", "binary/octet-stream"})
CAPTION_EXTENSIONS = (".vtt", ".srt")


def kind_for(resourcetype: str | None, mime: str | None, title: str, filename: str = "") -> str:
    """The resource kind from its metadata, with a conservative file-name fallback.

    A specific MIME type or resource type always wins. A ``.vtt``/``.srt`` file name
    only marks captions when the MIME type is missing or generic and the resource
    type is not video or image, so inherited tags such as "Lecture Notes" on a
    caption file do not turn it into notes, and a PDF is never called captions.
    """
    rt = (resourcetype or "").lower()
    mime = (mime or "").lower().split(";", 1)[0].strip()
    t = title.lower()
    if mime in CAPTION_MIME or "caption" in t:
        return "captions"
    if "transcript" in t:
        return "transcript"
    if rt == "video" or mime.startswith("video/"):
        return "video"
    if rt == "image" or mime.startswith("image/"):
        return "image"
    if filename.lower().endswith(CAPTION_EXTENSIONS) and mime in GENERIC_MIME:
        return "captions"
    if rt == "document" or mime in {"application/pdf"}:
        return "document"
    if mime.startswith("audio/"):
        return "audio"
    return "other"


_CC = re.compile(r"creativecommons\.org/(licenses|publicdomain)/([a-z0-9.\-]+)(?:/([\d.]+))?")


def classify_rights(license_raw: str | None) -> tuple[str, str | None]:
    """Return ``(rights_class, license_name)`` for a licence URL or text (§7.2)."""
    if not license_raw:
        return "unknown", None
    raw = license_raw.strip()
    low = raw.lower()
    if "all rights reserved" in low:
        return "restricted", "All rights reserved"
    match = _CC.search(low)
    if match:
        kind, code, version = match.groups()
        if kind == "publicdomain":
            return "open_license", "Public domain (CC0)" if code == "zero" else "Public domain"
        name = "CC " + code.upper()
        if version:
            name += " " + version
        return "open_license", name
    return "unknown", None


def attribution(
    instructors: list[str],
    number: str,
    title: str,
    term: str | None,
    year: str | None,
    license_name: str | None,
) -> str:
    parts = []
    if instructors:
        parts.append(", ".join(instructors) + ".")
    parts.append(f"{number} {title}.")
    when = " ".join(p for p in (term, year) if p)
    if when:
        parts.append(when + ".")
    parts.append("Massachusetts Institute of Technology: MIT OpenCourseWare, https://ocw.mit.edu.")
    parts.append(f"License: {license_name or 'see source'}.")
    return " ".join(parts)


_SOL = re.compile(r"[_\-\s]*(sol(ution)?s?|answers?|key)(?=$|[_\-\s.])", re.IGNORECASE)
_PRB = re.compile(r"[_\-\s]*(prb|prob(lem)?s?)(?=$|[_\-\s.])", re.IGNORECASE)


def _stem(resource: ParsedResource) -> str:
    name = (resource.source_file_url or resource.original_url).rstrip("/").rsplit("/", 1)[-1]
    name = re.sub(r"^[0-9a-f]{32}_", "", name)  # OCW prefixes files with a hash
    name = re.sub(r"\.[a-z0-9]{1,5}$", "", name.lower())
    name = _SOL.sub("", name)
    return _PRB.sub("", name)


_TITLE_SOL = re.compile(r"\b(sol(ution)?s?|answers?|answer key|key)\b(\s*\d+)?", re.IGNORECASE)


def _title_stem(title: str) -> str:
    return " ".join(_TITLE_SOL.sub(" ", title.lower()).replace("problems", " ").split())


def _natural_key(text: str) -> list[Any]:
    return [int(t) if t.isdigit() else t for t in re.split(r"(\d+)", text.lower())]


def pair_assignments(resources: list[ParsedResource]) -> list[ParsedAssignment]:
    """Suggest assignments from problem sets and exams, paired with their solutions.

    Pairing prefers resources on the same OCW page (``parent_uid``) and then matching
    file names (``ps1``/``ps1sol``, ``exam2``/``exam2sol``). Everything is flagged for
    review; deadlines are never invented.

    ``sequence_number`` is the ordinal within its kind (Problem Set 1, 2, … and
    Exam 1, 2, … each start at 1). It is not a chronology across kinds: views order
    mixed coursework by official dates and verified source position instead
    (app/services/assignment_order.py).
    """
    assignments: list[ParsedAssignment] = []
    for category, kind in ASSIGNMENT_CATEGORIES.items():
        problems = sorted(
            (r for r in resources if r.category == category and r.kind == "document"),
            key=lambda r: _natural_key(r.title),
        )
        solutions = [r for r in resources if r.category == SOLUTION_FOR[category]]
        used: set[str] = set()
        for index, problem in enumerate(problems, start=1):
            solution: ParsedResource | None = None
            source: str | None = None
            if problem.parent_uid:
                same_page = [
                    s for s in solutions if s.parent_uid == problem.parent_uid and s.uid not in used
                ]
                same_page_problems = [p for p in problems if p.parent_uid == problem.parent_uid]
                if len(same_page) == 1 and len(same_page_problems) == 1:
                    solution, source = same_page[0], "source"
            if solution is None:
                stem = _stem(problem)
                by_name = [s for s in solutions if s.uid not in used and _stem(s) == stem]
                if len(by_name) == 1:
                    solution, source = by_name[0], "heuristic"
            if solution is None:
                title = _title_stem(problem.title)
                by_title = [
                    s for s in solutions if s.uid not in used and _title_stem(s.title) == title
                ]
                if by_title:
                    solution, source = by_title[0], "heuristic"
            if solution is not None:
                used.add(solution.uid)
            assignments.append(
                ParsedAssignment(
                    provider_key=problem.uid,
                    title=problem.title,
                    kind=kind,
                    problem_uid=problem.uid,
                    solution_uid=solution.uid if solution else None,
                    pairing_source=source,
                    parent_uid=problem.parent_uid,
                    sequence_number=index,
                )
            )
    return assignments
