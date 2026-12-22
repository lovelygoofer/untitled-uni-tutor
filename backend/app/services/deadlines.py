"""One policy for dates and deadlines (issue #47).

There are three different things, and they are never mixed:

* **Official deadlines** (``original_deadline`` on assignments and syllabus items)
  come from the course source. They are stored exactly as the source gave them and
  are read-only. OCW publishes none, so for imported courses they are always empty;
  nothing here invents one. ``describe_official`` says what a stored value means:

  - ``date``: a calendar date (``YYYY-MM-DD``). It has no time zone and is never
    converted through UTC, so it shows the same day everywhere.
  - ``datetime``: a date-time with an explicit offset (``Z``/``+01:00``). It names an
    instant, reported in UTC.
  - ``floating``: a date-time without an offset. The source did not say which time
    zone it meant, so it is shown as written and never converted.
  - ``text``: anything else ("Week 5", "TBA", an impossible date). Kept as written,
    never parsed into a guess.

* **Personal deadlines** (``personal_deadline`` on assignments) are the student's own
  instants. They are stored in UTC (``UTCDateTime``) and must arrive either with an
  explicit offset, or as a local wall-clock time plus an IANA time zone. For the
  latter, a time that does not exist (the spring-forward gap) is rejected, and a
  time that happens twice (the autumn fall-back hour) must say which occurrence is
  meant; nothing is shifted silently. The frontend shows them in the browser's time
  zone, labelled with that zone.

* **Planned dates** (``personal_scheduled_date`` on syllabus items) are calendar
  dates, stored and returned as ``YYYY-MM-DD`` and never treated as instants.

Deadline status (``deadline_status``) comes only from the personal deadline,
compared with the server clock at response time:

* ``closed``: completed or skipped, whatever the deadline;
* ``unscheduled``: no personal deadline;
* ``overdue``: the personal deadline has been reached (``deadline <= now``);
* ``upcoming``: the personal deadline is in the future.

Official dates never make work overdue: OCW courses are archived editions, and a
date-only value has no time zone to decide when its day ends.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

OfficialKind = Literal["date", "datetime", "floating", "text"]
DeadlineStatus = Literal["closed", "unscheduled", "overdue", "upcoming"]
CLOSED_COMPLETION = frozenset({"completed", "skipped"})

ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}")
_LOCAL_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$")


class DeadlineError(ValueError):
    """A deadline value that cannot be used as given."""

    def __init__(self, message: str, *, code: str, details: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.details = details


# ------------------------------------------------------------------ official


@dataclass(frozen=True)
class OfficialDeadline:
    kind: OfficialKind
    raw: str
    date: date | None = None
    instant: datetime | None = None  # aware, UTC; only for kind == "datetime"
    floating: datetime | None = None  # naive; only for kind == "floating"

    def as_json(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "raw": self.raw,
            "date": self.date.isoformat() if self.date else None,
            "datetime_utc": self.instant.isoformat() if self.instant else None,
            "time_zone": "UTC" if self.kind == "datetime" else None,
        }


def parse_official(value: str | None) -> OfficialDeadline | None:
    """Describe a stored official deadline without guessing anything."""
    if value is None or not value.strip():
        return None
    text = value.strip()
    try:
        if ISO_DATE.match(text):
            return OfficialDeadline("date", value, date=date.fromisoformat(text))
        if _ISO_DATETIME.match(text):
            parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                return OfficialDeadline("floating", value, date=parsed.date(), floating=parsed)
            instant = parsed.astimezone(UTC)
            return OfficialDeadline("datetime", value, date=instant.date(), instant=instant)
    except ValueError:
        pass
    return OfficialDeadline("text", value)


def describe_official(value: str | None) -> dict[str, Any] | None:
    parsed = parse_official(value)
    return parsed.as_json() if parsed else None


def official_sort_point(value: str | None) -> tuple[date, time] | None:
    """A comparable point for ordering: dates at the start of their day.

    Offset date-times are compared in UTC; floating ones as written. Free text and
    impossible dates give None.
    """
    parsed = parse_official(value)
    if parsed is None or parsed.kind == "text":
        return None
    if parsed.instant is not None:
        return parsed.instant.date(), parsed.instant.replace(tzinfo=None).time()
    if parsed.floating is not None:
        return parsed.floating.date(), parsed.floating.time()
    assert parsed.date is not None
    return parsed.date, time.min


# ------------------------------------------------------------------ calendar dates


def parse_calendar_date(value: Any) -> date:
    """A ``YYYY-MM-DD`` string and nothing else: no timestamps, numbers or times."""
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if not isinstance(value, str) or not ISO_DATE.match(value):
        raise ValueError("Use a calendar date written as YYYY-MM-DD.")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"{value} is not a real calendar date.") from exc


# ------------------------------------------------------------------ personal


def time_zone(name: str) -> ZoneInfo:
    try:
        if not name or name != name.strip() or ".." in name or name.startswith("/"):
            raise ValueError(name)
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise DeadlineError(
            f"{name!r} is not a known IANA time zone (for example Europe/Berlin).",
            code="invalid_time_zone",
        ) from exc


def require_aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise DeadlineError(
            "Deadlines need a time zone: send an offset (2027-01-02T04:45:00Z) or a "
            "local time with time_zone.",
            code="validation_error",
        )
    return value.astimezone(UTC)


def resolve_local(
    local: str, zone_name: str, occurrence: Literal["earlier", "later"] | None = None
) -> datetime:
    """Turn a wall-clock time in a named zone into a UTC instant, refusing guesses.

    * A time in a spring-forward gap does not exist: ``nonexistent_local_time``.
    * A time in a fall-back hour happens twice: without ``occurrence`` it is
      ``ambiguous_local_time``, and the details list both instants to choose from.
    """
    if not _LOCAL_DATETIME.match(local):
        raise DeadlineError(
            "Send the local time as YYYY-MM-DDTHH:MM (no offset) with time_zone.",
            code="validation_error",
        )
    try:
        wall = datetime.fromisoformat(local)
    except ValueError as exc:
        raise DeadlineError(
            f"{local} is not a real date and time.", code="validation_error"
        ) from exc
    zone = time_zone(zone_name)
    first = wall.replace(tzinfo=zone, fold=0)
    second = wall.replace(tzinfo=zone, fold=1)
    exists = [
        candidate
        for candidate in (first, second)
        if candidate.astimezone(UTC).astimezone(zone).replace(tzinfo=None) == wall
    ]
    if not exists:
        # Both folds round-trip to another wall time: the clock skipped this one.
        raise DeadlineError(
            f"{local} does not exist in {zone_name}: the clocks skip that time "
            "(daylight saving). Choose another time.",
            code="nonexistent_local_time",
            details={
                "local": local,
                "time_zone": zone_name,
                "before_gap_utc": first.astimezone(UTC).isoformat(),
                "after_gap_utc": second.astimezone(UTC).isoformat(),
            },
        )
    instants = sorted({c.astimezone(UTC) for c in exists})
    if len(instants) == 1:
        return instants[0]
    if occurrence is None:
        raise DeadlineError(
            f"{local} happens twice in {zone_name} (the clocks go back). Say whether you "
            "mean the earlier or the later one.",
            code="ambiguous_local_time",
            details={
                "local": local,
                "time_zone": zone_name,
                "earlier_utc": instants[0].isoformat(),
                "later_utc": instants[1].isoformat(),
            },
        )
    return instants[0] if occurrence == "earlier" else instants[1]


def personal_deadline_from(
    *,
    absolute: datetime | None,
    local: str | None,
    zone_name: str | None,
    occurrence: Literal["earlier", "later"] | None,
) -> datetime | None:
    """The UTC instant a request asks for, or None if it sets no deadline."""
    if absolute is not None and local is not None:
        raise DeadlineError(
            "Send either personal_deadline or personal_deadline_local, not both.",
            code="validation_error",
        )
    if local is not None:
        if not zone_name:
            raise DeadlineError(
                "A local deadline needs time_zone (an IANA name such as America/New_York).",
                code="validation_error",
            )
        return resolve_local(local, zone_name, occurrence)
    if zone_name is not None or occurrence is not None:
        raise DeadlineError(
            "time_zone and occurrence only apply to personal_deadline_local.",
            code="validation_error",
        )
    if absolute is not None:
        return require_aware(absolute)
    return None


def deadline_status(
    completion_status: str, personal_deadline: datetime | None, now: datetime
) -> DeadlineStatus:
    if completion_status in CLOSED_COMPLETION:
        return "closed"
    if personal_deadline is None:
        return "unscheduled"
    deadline = personal_deadline
    if deadline.tzinfo is None:  # stored values are UTC; never compare naive with aware
        deadline = deadline.replace(tzinfo=UTC)
    return "overdue" if deadline <= now else "upcoming"
