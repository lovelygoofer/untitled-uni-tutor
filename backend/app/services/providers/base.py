"""Provider-neutral data passed between a course provider and the import service.

A provider (only OpenCourseWare today) finds editions and turns a course website into
a :class:`ParsedCourse`. The import service persists that tree; it never talks HTTP
or parses provider pages itself.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class EditionCandidate:
    """One course edition, shown to the user before anything is imported."""

    provider: str
    provider_course_uid: str
    course_number: str
    title: str
    term: str | None
    year: str | None
    level: str | None
    instructors: list[str]
    resource_types: list[str]
    download_available: bool
    source_url: str
    match: str = "exact"  # exact / related / title / url
    extra_course_numbers: list[str] = field(default_factory=list)
    description: str | None = None
    license_url: str | None = None
    note: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ParsedPage:
    uid: str
    title: str
    url: str
    path: str  # path below /pages/, used for the hierarchy
    parent_uid: str | None = None
    description: str | None = None
    body_text: str | None = None
    blocks: list[dict[str, Any]] | None = None  # structured text, see html_to_blocks
    ocw_type: str | None = None
    item_type: str = "section"
    sequence_number: int | None = None
    sequence_source: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedResource:
    uid: str
    title: str
    kind: str
    category: str
    category_source: str
    original_url: str
    source_file_url: str | None
    learning_resource_types: list[str] = field(default_factory=list)
    parent_uid: str | None = None
    sequence_number: int | None = None
    sequence_source: str | None = None
    description: str | None = None
    expected_size_bytes: int | None = None
    expected_mime_type: str | None = None
    external_urls: dict[str, str] = field(default_factory=dict)
    rights_class: str = "unknown"
    rights_source: str | None = None
    license_name: str | None = None
    license_url: str | None = None
    license_raw: str | None = None
    attribution_text: str | None = None
    metadata_fetched: bool = True
    hide_download: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ParsedAssignment:
    provider_key: str
    title: str
    kind: str
    problem_uid: str
    solution_uid: str | None
    pairing_source: str | None
    parent_uid: str | None = None
    sequence_number: int | None = None


@dataclass
class ParsedCourse:
    provider: str
    provider_course_uid: str
    course_number: str
    title: str
    term: str | None
    year: str | None
    level: str | None
    instructors: list[str]
    description: str | None
    original_url: str
    license_url: str | None
    license_raw: str | None
    attribution_text: str
    hide_download: bool
    pages: list[ParsedPage] = field(default_factory=list)
    resources: list[ParsedResource] = field(default_factory=list)
    assignments: list[ParsedAssignment] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_metadata: dict[str, Any] = field(default_factory=dict)


class ImportCancelled(Exception):
    """Raised inside a provider when the user cancels the run."""


@dataclass
class ProgressSink:
    """Callbacks a provider uses to report progress and to notice cancellation."""

    report: Callable[[str, int, int], None] = lambda phase, done, total: None
    cancelled: Callable[[], bool] = lambda: False

    def check(self) -> None:
        if self.cancelled():
            raise ImportCancelled()
