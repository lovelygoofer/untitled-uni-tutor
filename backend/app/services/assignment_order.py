"""Chronological ordering of coursework across assignment types (issue #58).

Assignment kind is never a sort key: an exam and a problem set are placed by when
they happen, as far as the data can tell, and otherwise by where the source puts
them. Nothing here invents a date or a sequence number.

Course view, ``sort_course_assignments``:

1. **Official date.** Work whose ``original_deadline`` is an ISO 8601 date or
   date-time comes first, earliest first. Free-text values ("Week 5", "TBA") are
   not dates and do not count.
2. **Verified source position.** Then undated work in the order the source gives:
   the syllabus page's position, then the problem file's position on that page
   when it comes from navigation or page links (the same rule resource lists use).
3. **Title.** Work with no position at all comes last, by natural title order
   (``Problem Set 2`` before ``Problem Set 10``), then creation time and id.

Personal queue, ``sort_assignment_queue``: personal deadline first (earliest
first, unscheduled last); ties and unscheduled work keep their course together
(course number, then course id) and follow the course order above.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, time
from typing import Any

from app.models.course import Assignment, Course, Resource, SyllabusItem
from app.services.ordering import VERIFIED_SEQUENCE_SOURCES, natural_title_key

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")


def official_date(value: str | None) -> tuple[date, time] | None:
    """The instant an official deadline names, or None when it is not a real date.

    A date-only value sorts at the start of its day; a date-time with an offset is
    compared in UTC. Anything that does not parse is ignored rather than guessed.
    """
    if not value:
        return None
    text = value.strip()
    try:
        if _ISO_DATE.match(text):
            return date.fromisoformat(text), time.min
        if _ISO_DATETIME.match(text):
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                parsed = parsed.astimezone(UTC).replace(tzinfo=None)
            return parsed.date(), parsed.time()
    except ValueError:
        return None
    return None


def _source_position(
    asg: Assignment,
    pages: dict[str, int | None],
    pages_by_uid: dict[tuple[str, str], str],
    problems: dict[str, Resource],
) -> tuple[int, int] | None:
    """(page position, position on the page) from verified source order, if known."""
    problem = problems.get(asg.problem_resource_id or "")
    page_id = asg.syllabus_item_id or (problem.syllabus_item_id if problem else None)
    if page_id is None and problem is not None:
        fallback = (problem.source_metadata or {}).get("sequence_page_uid")
        if isinstance(fallback, str):
            page_id = pages_by_uid.get((problem.course_id, fallback))
    page_seq = pages.get(page_id) if page_id else None
    if page_seq is None:
        return None
    on_page = 0
    if (
        problem is not None
        and problem.sequence_number is not None
        and problem.sequence_source in VERIFIED_SEQUENCE_SOURCES
    ):
        on_page = problem.sequence_number
    return page_seq, on_page


def course_order_key(
    asg: Assignment,
    pages: dict[str, int | None],
    pages_by_uid: dict[tuple[str, str], str],
    problems: dict[str, Resource],
) -> tuple[Any, ...]:
    when = official_date(asg.original_deadline)
    position = _source_position(asg, pages, pages_by_uid, problems)
    if when is not None:
        bucket: tuple[Any, ...] = (0, when, position or (2**31, 0))
    elif position is not None:
        bucket = (1, position)
    else:
        bucket = (2,)
    created = asg.created_at.isoformat() if asg.created_at else ""
    return (bucket, natural_title_key(asg.title or ""), created, asg.id)


class CourseOrder:
    """Ordering data for the assignments of one or more courses."""

    def __init__(self, syllabus: Iterable[SyllabusItem], problems: Iterable[Resource]) -> None:
        self.pages: dict[str, int | None] = {}
        self.pages_by_uid: dict[tuple[str, str], str] = {}
        for item in syllabus:
            # A page removed upstream no longer has a meaningful source position.
            self.pages[item.id] = None if item.removed_upstream else item.sequence_number
            # Keyed by course: page uids are only unique within one course.
            self.pages_by_uid[(item.course_id, item.provider_uid)] = item.id
        self.problems = {r.id: r for r in problems}

    def key(self, asg: Assignment) -> tuple[Any, ...]:
        return course_order_key(asg, self.pages, self.pages_by_uid, self.problems)


def sort_course_assignments(
    assignments: Iterable[Assignment], order: CourseOrder
) -> list[Assignment]:
    return sorted(assignments, key=order.key)


def sort_assignment_queue(
    rows: Sequence[tuple[Assignment, Course]], order: CourseOrder
) -> list[tuple[Assignment, Course]]:
    def key(row: tuple[Assignment, Course]) -> tuple[Any, ...]:
        asg, course = row
        deadline = asg.personal_deadline
        if deadline is not None and deadline.tzinfo is None:
            deadline = deadline.replace(tzinfo=UTC)
        scheduled = (0, deadline) if deadline is not None else (1, datetime.min.replace(tzinfo=UTC))
        return (scheduled, course.course_number or "", course.id, order.key(asg))

    return sorted(rows, key=key)
