"""One deadline policy across the app (issue #47, QA-08 and QA-14).

Unit tests for services/deadlines.py, then the API: personal deadlines given as a
local time and IANA zone (daylight-saving gaps and repeats are never shifted
silently), strict YYYY-MM-DD planned dates, read-only official deadlines and one
deadline status shared by the board, the course workspace and the dashboard data.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from app.models.course import Assignment, SyllabusItem
from app.services.deadlines import (
    DeadlineError,
    deadline_status,
    parse_calendar_date,
    parse_official,
    resolve_local,
)
from tests import test_assignment_chronology as chrono

ctx = chrono.ctx


def utc(*args: int) -> datetime:
    return datetime(*args, tzinfo=UTC)


# ---------------------------------------------------------------- local times


@pytest.mark.parametrize(
    ("local", "zone", "expected"),
    [
        # QA-08: an evening deadline in New York is the next UTC day.
        ("2026-01-01T23:45", "America/New_York", utc(2026, 1, 2, 4, 45)),
        # East of UTC the instant falls on the previous UTC day.
        ("2027-01-02T00:30", "Pacific/Auckland", utc(2027, 1, 1, 11, 30)),
        ("2027-01-02T05:00", "Asia/Kolkata", utc(2027, 1, 1, 23, 30)),
        ("2027-06-30T23:59:59", "Europe/Berlin", utc(2027, 6, 30, 21, 59, 59)),
        ("2027-03-01T00:00", "UTC", utc(2027, 3, 1)),
        # Just around the New York spring gap: both sides exist.
        ("2027-03-14T01:59", "America/New_York", utc(2027, 3, 14, 6, 59)),
        ("2027-03-14T03:00", "America/New_York", utc(2027, 3, 14, 7, 0)),
    ],
)
def test_local_times_resolve_to_the_same_instant_everywhere(local, zone, expected):
    assert resolve_local(local, zone) == expected


@pytest.mark.parametrize(
    ("local", "zone"),
    [
        ("2027-03-14T02:30", "America/New_York"),  # QA-08: used to become 03:30
        ("2027-03-28T02:15", "Europe/Berlin"),
        ("2027-10-03T02:15", "Australia/Lord_Howe"),  # a 30-minute shift
    ],
)
def test_times_in_a_spring_gap_are_rejected_not_shifted(local, zone):
    with pytest.raises(DeadlineError) as caught:
        resolve_local(local, zone)
    assert caught.value.code == "nonexistent_local_time"
    assert set(caught.value.details) >= {"before_gap_utc", "after_gap_utc"}


def test_a_repeated_hour_needs_an_explicit_occurrence():
    with pytest.raises(DeadlineError) as caught:
        resolve_local("2027-11-07T01:30", "America/New_York")
    assert caught.value.code == "ambiguous_local_time"
    assert caught.value.details["earlier_utc"] == "2027-11-07T05:30:00+00:00"
    assert caught.value.details["later_utc"] == "2027-11-07T06:30:00+00:00"
    earlier = resolve_local("2027-11-07T01:30", "America/New_York", "earlier")
    later = resolve_local("2027-11-07T01:30", "America/New_York", "later")
    assert (earlier, later) == (utc(2027, 11, 7, 5, 30), utc(2027, 11, 7, 6, 30))
    # Outside the repeat, occurrence changes nothing.
    assert resolve_local("2027-11-07T03:30", "America/New_York", "later") == utc(2027, 11, 7, 8, 30)


@pytest.mark.parametrize(
    ("local", "zone", "code"),
    [
        ("2027-02-30T10:00", "Europe/Berlin", "validation_error"),
        ("2027-01-02T10:00Z", "Europe/Berlin", "validation_error"),
        ("2027-01-02 10:00", "Europe/Berlin", "validation_error"),
        ("tomorrow", "Europe/Berlin", "validation_error"),
        ("2027-01-02T10:00", "Mars/Olympus_Mons", "invalid_time_zone"),
        ("2027-01-02T10:00", "../etc/passwd", "invalid_time_zone"),
        ("2027-01-02T10:00", "EST5EDT ", "invalid_time_zone"),
    ],
)
def test_invalid_local_times_and_zones_are_refused(local, zone, code):
    with pytest.raises(DeadlineError) as caught:
        resolve_local(local, zone)
    assert caught.value.code == code


# ---------------------------------------------------------------- official values


@pytest.mark.parametrize(
    ("raw", "kind", "day", "instant"),
    [
        ("2027-01-10", "date", "2027-01-10", None),
        ("2027-01-10T23:30:00-05:00", "datetime", "2027-01-11", "2027-01-11T04:30:00+00:00"),
        ("2027-01-10T09:30:00Z", "datetime", "2027-01-10", "2027-01-10T09:30:00+00:00"),
        ("2027-01-10T09:30", "floating", "2027-01-10", None),
        ("Week 5", "text", None, None),
        ("2027-02-30", "text", None, None),
    ],
)
def test_official_deadlines_are_described_without_guessing(raw, kind, day, instant):
    info = parse_official(raw).as_json()
    assert info["kind"] == kind and info["raw"] == raw
    assert info["date"] == day and info["datetime_utc"] == instant
    assert info["time_zone"] == ("UTC" if kind == "datetime" else None)


def test_empty_official_deadline_is_none():
    assert parse_official(None) is None and parse_official("  ") is None


@pytest.mark.parametrize(
    "value", ["2027-01-02T00:00:00Z", "2027-1-2", "02/01/2027", 1798848000, "2027-02-30", ""]
)
def test_calendar_dates_must_be_exactly_yyyy_mm_dd(value):
    with pytest.raises(ValueError):
        parse_calendar_date(value)


def test_calendar_dates_keep_their_day():
    assert parse_calendar_date("2027-01-02") == date(2027, 1, 2)
    assert parse_calendar_date("2028-02-29") == date(2028, 2, 29)


# ---------------------------------------------------------------- status


def test_deadline_status_boundaries():
    now = utc(2027, 1, 2, 4, 45)
    assert deadline_status("not_started", None, now) == "unscheduled"
    assert deadline_status("in_progress", now + timedelta(seconds=1), now) == "upcoming"
    assert deadline_status("in_progress", now, now) == "overdue"  # reached means due
    assert deadline_status("not_started", now - timedelta(days=1), now) == "overdue"
    assert deadline_status("completed", now - timedelta(days=1), now) == "closed"
    assert deadline_status("skipped", None, now) == "closed"
    # A stored naive value is UTC; it is never compared as local time.
    assert deadline_status("not_started", datetime(2027, 1, 2, 4, 44), now) == "overdue"


# ---------------------------------------------------------------- API


def patch(ctx, asg_id: str, **body):
    return ctx.client.patch(f"/api/assignments/{asg_id}", json=body)


def ids(ctx) -> dict[str, str]:
    return {title: a.id for title, a in ctx.by_title().items()}


def test_local_deadline_round_trip_and_utc_midnight_crossing(ctx):
    ctx.import_course()
    asg = ids(ctx)["Problem Set 1"]
    response = patch(
        ctx, asg, personal_deadline_local="2026-01-01T23:45", time_zone="America/New_York"
    )
    assert response.status_code == 200, response.text
    assert response.json()["personal_deadline"] == "2026-01-02T04:45:00+00:00"
    assert ctx.by_title()["Problem Set 1"].personal_deadline == utc(2026, 1, 2, 4, 45)


def test_spring_gap_is_rejected_and_nothing_in_the_patch_is_applied(ctx):
    ctx.import_course()
    asg = ids(ctx)["Problem Set 1"]
    before = ctx.by_title()["Problem Set 1"]
    response = patch(
        ctx,
        asg,
        title="Renamed",
        completion_status="in_progress",
        personal_deadline_local="2027-03-14T02:30",
        time_zone="America/New_York",
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "nonexistent_local_time"
    assert error["details"]["time_zone"] == "America/New_York"
    after = ctx.by_title()["Problem Set 1"]
    assert (after.title, after.completion_status, after.personal_deadline) == (
        before.title,
        before.completion_status,
        before.personal_deadline,
    )


def test_repeated_hour_must_be_chosen(ctx):
    ctx.import_course()
    asg = ids(ctx)["Exam 1"]
    body = {"personal_deadline_local": "2027-11-07T01:30", "time_zone": "America/New_York"}
    refused = patch(ctx, asg, **body)
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "ambiguous_local_time"
    assert refused.json()["error"]["details"]["later_utc"] == "2027-11-07T06:30:00+00:00"
    chosen = patch(ctx, asg, **body, occurrence="later")
    assert chosen.json()["personal_deadline"] == "2027-11-07T06:30:00+00:00"


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"personal_deadline": "2027-01-02T10:00:00"}, "validation_error"),  # no offset
        ({"personal_deadline": 1798848000}, "validation_error"),  # a guess at the unit
        ({"personal_deadline": "2027-02-30T10:00:00Z"}, "validation_error"),
        ({"personal_deadline_local": "2027-01-02T10:00"}, "validation_error"),  # no zone
        (
            {"personal_deadline_local": "2027-01-02T10:00", "time_zone": "Nowhere/City"},
            "invalid_time_zone",
        ),
        ({"time_zone": "Europe/Berlin"}, "validation_error"),
        (
            {
                "personal_deadline": "2027-01-02T10:00:00Z",
                "personal_deadline_local": "2027-01-02T10:00",
                "time_zone": "UTC",
            },
            "validation_error",
        ),
        ({"personal_deadline": "2027-01-02T10:00:00Z", "clear_deadline": True}, "validation_error"),
    ],
)
def test_ambiguous_or_invalid_deadline_requests_are_refused(ctx, body, code):
    ctx.import_course()
    asg = ids(ctx)["Problem Set 1"]
    response = patch(ctx, asg, **body)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == code
    assert ctx.by_title()["Problem Set 1"].personal_deadline is None


def test_new_personal_tasks_follow_the_same_rules(ctx):
    course_id = ctx.import_course()
    url = f"/api/courses/{course_id}/assignments"
    gap = ctx.client.post(
        url,
        json={
            "title": "Gap",
            "personal_deadline_local": "2027-03-14T02:30",
            "time_zone": "America/New_York",
        },
    )
    assert gap.status_code == 422
    assert gap.json()["error"]["code"] == "nonexistent_local_time"
    assert "Gap" not in ctx.by_title()
    created = ctx.client.post(
        url,
        json={
            "title": "Essay",
            "personal_deadline_local": "2027-07-01T09:00",
            "time_zone": "Europe/Berlin",
        },
    )
    assert created.status_code == 201
    assert created.json()["personal_deadline"] == "2027-07-01T07:00:00+00:00"
    assert created.json()["deadline_status"] in {"upcoming", "overdue"}


def test_official_deadline_is_read_only_and_described(ctx):
    ctx.import_course()
    ctx.set("Exam 1", original_deadline="2027-02-10")
    asg = ids(ctx)["Exam 1"]
    response = patch(ctx, asg, personal_deadline="2027-02-01T12:00:00+01:00")
    body = response.json()
    assert body["original_deadline"] == "2027-02-10"
    assert body["original_deadline_info"] == {
        "kind": "date",
        "raw": "2027-02-10",
        "date": "2027-02-10",
        "datetime_utc": None,
        "time_zone": None,
    }
    assert body["personal_deadline"] == "2027-02-01T11:00:00+00:00"
    # Official deadlines are not part of the patch contract at all.
    refused = patch(ctx, asg, original_deadline="2027-03-01")
    assert refused.status_code == 422
    assert ctx.by_title()["Exam 1"].original_deadline == "2027-02-10"
    assert body["original_deadline_info"]["kind"] == "date"
    # Imported OCW work has no official deadline and none is invented.
    ps = ctx.client.get(f"/api/courses/{ctx.by_title()['Problem Set 1'].course_id}").json()
    by_title = {a["title"]: a for a in ps["assignments"]}
    assert by_title["Problem Set 1"]["original_deadline"] is None
    assert by_title["Problem Set 1"]["original_deadline_info"] is None


def test_planned_dates_round_trip_unchanged_and_never_as_timestamps(ctx):
    course_id = ctx.import_course()
    with ctx.factory() as s:
        item_id = s.query(SyllabusItem).filter_by(course_id=course_id).first().id
    url = f"/api/syllabus-items/{item_id}"
    for value in ("2027-01-01", "2027-01-02", "2028-02-29", "2027-12-31"):
        saved = ctx.client.patch(url, json={"personal_scheduled_date": value})
        assert saved.status_code == 200
        assert saved.json()["personal_scheduled_date"] == value
        course = ctx.client.get(f"/api/courses/{course_id}").json()
        row = next(i for i in course["syllabus"] if i["id"] == item_id)
        assert row["personal_scheduled_date"] == value
    for bad in ("2027-01-03T00:00:00Z", "2027-01-03T23:00:00-05:00", 1798848000, "2027-02-30"):
        refused = ctx.client.patch(url, json={"personal_scheduled_date": bad})
        assert refused.status_code == 422, bad
    with ctx.factory() as s:
        assert s.get(SyllabusItem, item_id).personal_scheduled_date == "2027-12-31"
    cleared = ctx.client.patch(url, json={"clear_scheduled_date": True})
    assert cleared.json()["personal_scheduled_date"] is None


def test_every_view_reports_the_same_deadline_status(ctx):
    course_id = ctx.import_course()
    now = datetime.now(UTC)
    add = chrono.add_user_task
    add(ctx, course_id, "Done late", kind="other")
    add(ctx, course_id, "Nothing planned", kind="other")
    ctx.set("Problem Set 1", personal_deadline=now - timedelta(minutes=5))
    ctx.set("Exam 1", personal_deadline=now + timedelta(days=3))
    ctx.set(
        "Done late",
        personal_deadline=now - timedelta(days=2),
        completion_status="completed",
    )
    expected = {
        "Problem Set 1": "overdue",
        "Exam 1": "upcoming",
        "Done late": "closed",
        "Nothing planned": "unscheduled",
    }
    board = ctx.client.get("/api/assignments").json()
    course = ctx.client.get(f"/api/courses/{course_id}").json()
    for body in (board, course):
        assert {a["title"]: a["deadline_status"] for a in body["assignments"]} == expected
        as_of = datetime.fromisoformat(body["deadline_status_as_of"])
        assert as_of.utcoffset() == timedelta(0)


def test_resending_a_status_keeps_when_work_was_completed(ctx):
    ctx.import_course()
    asg = ids(ctx)["Problem Set 1"]
    first = patch(ctx, asg, completion_status="completed").json()["completed_at"]
    assert first is not None
    again = patch(ctx, asg, completion_status="completed").json()
    assert again["completed_at"] == first
    reopened = patch(ctx, asg, completion_status="in_progress").json()
    assert reopened["completed_at"] is None
    with ctx.factory() as s:
        assert s.get(Assignment, asg).completion_status == "in_progress"
