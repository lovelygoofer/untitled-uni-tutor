"""Mixed coursework is ordered by chronology, not by assignment type (issue #58, QA-07).

Uses the synthetic 99.123 fixture: Problem Set 1 sits on the "Unit 1" page and
Exam 1 on its child page "Exam 1", so the source order is Problem Set 1, then
Exam 1. Official dates are set directly in the disposable test database.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import create_db_engine, get_db
from app.main import create_app
from app.models.course import Assignment, Course
from app.services.assignment_order import official_date
from app.services.files import get_file_store
from app.services.files.store import FileStore
from app.services.imports.service import ImportService, proposed_action
from app.services.imports.worker import get_import_service, run_inline
from app.services.net.safe_http import FetcherConfig, SafeFetcher
from tests.fake_ocw import COURSE_UID, FakeOcw
from tests.test_course_api import COURSE_URL, HEADERS


class Ctx:
    def __init__(
        self,
        client: TestClient,
        factory: sessionmaker[Session],
        service: ImportService,
        fake: FakeOcw,
    ):
        self.client = client
        self.factory = factory
        self.service = service
        self.fake = fake

    # -- helpers ---------------------------------------------------------------

    def import_course(self) -> str:
        run = self.service.start(
            source_url=COURSE_URL, provider_course_uid=COURSE_UID, full_scan=True
        )
        run = self.service.get_run(run.id)
        with self.factory() as s:
            from app.models.course import Resource

            limit = self.service.settings.course_resource_max_bytes
            ids = [
                r.id
                for r in s.scalars(select(Resource))
                if proposed_action(r, course_hides=False, max_bytes=limit).action == "download"
            ]
        assert len(ids) == 6
        self.service.select(run.id, ids)
        return self.service.get_run(run.id).course_id

    def refresh(self) -> None:
        run = self.service.start(
            source_url=COURSE_URL, provider_course_uid=COURSE_UID, full_scan=True
        )
        self.service.select(run.id, [])

    def by_title(self) -> dict[str, Assignment]:
        with self.factory() as s:
            return {a.title: a for a in s.scalars(select(Assignment))}

    def set(self, title: str, **values: Any) -> None:
        with self.factory() as s, s.begin():
            asg = s.scalars(select(Assignment).where(Assignment.title == title)).one()
            for key, value in values.items():
                setattr(asg, key, value)

    def course_order(self, course_id: str) -> list[str]:
        body = self.client.get(f"/api/courses/{course_id}").json()
        return [a["title"] for a in body["assignments"]]

    def queue(self) -> list[str]:
        return [a["title"] for a in self.client.get("/api/assignments").json()["assignments"]]


@pytest.fixture
def ctx(migrated_database_url: str, tmp_path: Path) -> Iterator[Ctx]:
    engine = create_db_engine(migrated_database_url)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    settings = Settings(
        env="test",
        database_url=migrated_database_url,
        storage_dir=tmp_path / "storage",
        cache_dir=tmp_path / "cache",
    )
    store = FileStore(settings.resolved_storage_dir, factory)
    fake = FakeOcw()
    service = ImportService(
        settings=settings,
        session_factory=factory,
        file_store=store,
        fetcher=SafeFetcher(FetcherConfig(), transport=fake.transport(), sleep=lambda s: None),
    )
    run_inline(service)
    app = create_app(settings)

    def db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_import_service] = lambda: service
    app.dependency_overrides[get_file_store] = lambda: store
    with TestClient(
        app, base_url="http://localhost:8000", raise_server_exceptions=False, headers=HEADERS
    ) as client:
        yield Ctx(client, factory, service, fake)
    engine.dispose()


def add_user_task(ctx: Ctx, course_id: str, title: str, **body: Any) -> dict[str, Any]:
    url = f"/api/courses/{course_id}/assignments"
    response = ctx.client.post(url, json={"title": title, **body})
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------- official dates


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("2027-01-10", (2027, 1, 10)),
        ("2027-01-10T09:30:00Z", (2027, 1, 10)),
        ("2027-01-10T23:30:00-05:00", (2027, 1, 11)),  # compared in UTC
        ("2027-01-10 09:30", (2027, 1, 10)),
    ],
)
def test_official_dates_are_iso_dates_only(value, expected):
    parsed = official_date(value)
    assert parsed is not None
    assert (parsed[0].year, parsed[0].month, parsed[0].day) == expected


@pytest.mark.parametrize("value", [None, "", "Week 5", "TBA", "Session 12", "2027-02-30", "10/1"])
def test_free_text_and_impossible_dates_are_not_dates(value):
    assert official_date(value) is None


# ---------------------------------------------------------------- course view


def test_undated_work_follows_source_order_not_type(ctx):
    course_id = ctx.import_course()
    # Before #58, kind sorted first and "exam" < "problem_set" put Exam 1 first.
    assert ctx.course_order(course_id) == ["Problem Set 1", "Exam 1"]
    assert ctx.queue() == ["Problem Set 1", "Exam 1"]
    # Both keep their per-kind ordinal; it is not used across kinds.
    assert {a.title: a.sequence_number for a in ctx.by_title().values()} == {
        "Problem Set 1": 1,
        "Exam 1": 1,
    }


def test_official_dates_order_both_views(ctx):
    course_id = ctx.import_course()
    ctx.set("Exam 1", original_deadline="2027-01-10")
    ctx.set("Problem Set 1", original_deadline="2027-02-10")
    assert ctx.course_order(course_id) == ["Exam 1", "Problem Set 1"]
    assert ctx.queue() == ["Exam 1", "Problem Set 1"]

    # The QA scenario: Problem Set 1 on January 10, Exam 1 on February 10.
    ctx.set("Exam 1", original_deadline="2027-02-10")
    ctx.set("Problem Set 1", original_deadline="2027-01-10")
    assert ctx.course_order(course_id) == ["Problem Set 1", "Exam 1"]
    assert ctx.queue() == ["Problem Set 1", "Exam 1"]


def test_dated_work_precedes_undated_and_free_text_is_not_a_date(ctx):
    course_id = ctx.import_course()
    ctx.set("Exam 1", original_deadline="2027-03-01")
    ctx.set("Problem Set 1", original_deadline="Week 5")  # kept, but not a date
    assert ctx.course_order(course_id) == ["Exam 1", "Problem Set 1"]
    body = ctx.client.get(f"/api/courses/{course_id}").json()
    by_title = {a["title"]: a for a in body["assignments"]}
    assert by_title["Problem Set 1"]["original_deadline"] == "Week 5"


def test_same_official_date_falls_back_to_source_order(ctx):
    course_id = ctx.import_course()
    ctx.set("Exam 1", original_deadline="2027-01-10")
    ctx.set("Problem Set 1", original_deadline="2027-01-10")
    assert ctx.course_order(course_id) == ["Problem Set 1", "Exam 1"]


def test_work_without_metadata_sorts_by_natural_title_and_gets_no_invented_values(ctx):
    course_id = ctx.import_course()
    for title in ("Task 10", "Task 2", "Exam review"):
        created = add_user_task(ctx, course_id, title, kind="other")
        assert created["original_deadline"] is None
        assert created["sequence_number"] is None
    assert ctx.course_order(course_id) == [
        "Problem Set 1",
        "Exam 1",
        "Exam review",
        "Task 2",
        "Task 10",
    ]
    for asg in ctx.by_title().values():
        if asg.provider_key.startswith("user:"):
            assert asg.original_deadline is None and asg.sequence_number is None
            assert asg.personal_deadline is None


# ---------------------------------------------------------------- personal queue


def test_queue_is_deadline_first_then_course_chronology(ctx):
    course_id = ctx.import_course()
    add_user_task(ctx, course_id, "Reading notes", kind="other")
    ctx.set("Exam 1", personal_deadline=datetime(2027, 1, 5, 12, tzinfo=UTC))
    assert ctx.queue() == ["Exam 1", "Problem Set 1", "Reading notes"]

    # A tie on the personal deadline keeps course chronology.
    ctx.set("Problem Set 1", personal_deadline=datetime(2027, 1, 5, 12, tzinfo=UTC))
    assert ctx.queue() == ["Problem Set 1", "Exam 1", "Reading notes"]
    # An earlier deadline still wins over source order.
    ctx.set("Exam 1", personal_deadline=datetime(2027, 1, 4, 12, tzinfo=UTC))
    assert ctx.queue() == ["Exam 1", "Problem Set 1", "Reading notes"]


def test_queue_keeps_unscheduled_work_grouped_by_course(ctx):
    course_id = ctx.import_course()
    with ctx.factory() as s, s.begin():
        other = Course(
            provider="ocw",
            provider_course_uid="00000000-0000-0000-0000-000000000001",
            course_number="10.001",
            title="Another Synthetic Course",
            original_url="https://ocw.mit.edu/courses/10-001-x/",
        )
        s.add(other)
        s.flush()
        other_id = other.id
    add_user_task(ctx, other_id, "Other task 2", kind="other")
    add_user_task(ctx, other_id, "Other task 1", kind="other")
    add_user_task(ctx, course_id, "Synthetic task", kind="other")
    # Unscheduled: 10.001 before 99.123, each in its own course order.
    assert ctx.queue() == [
        "Other task 1",
        "Other task 2",
        "Problem Set 1",
        "Exam 1",
        "Synthetic task",
    ]
    # Filtering one course keeps the same course order.
    filtered = ctx.client.get("/api/assignments", params={"course_id": course_id}).json()
    assert [a["title"] for a in filtered["assignments"]] == [
        "Problem Set 1",
        "Exam 1",
        "Synthetic task",
    ]


# ---------------------------------------------------------------- refresh


def test_refresh_keeps_order_ids_pairing_and_user_edits(ctx):
    course_id = ctx.import_course()
    ctx.set("Exam 1", original_deadline="2027-01-10")
    ctx.set("Problem Set 1", original_deadline="2027-02-10")
    deadline = datetime(2027, 2, 1, 9, tzinfo=UTC)
    ctx.set("Problem Set 1", personal_deadline=deadline, completion_status="in_progress")
    task = add_user_task(ctx, course_id, "My own task", kind="other")
    before = ctx.by_title()
    course_before = ctx.course_order(course_id)
    queue_before = ctx.queue()

    ctx.refresh()

    after = ctx.by_title()
    assert set(after) == set(before)
    for title, old in before.items():
        new = after[title]
        assert new.id == old.id
        assert new.problem_resource_id == old.problem_resource_id
        assert new.solution_resource_id == old.solution_resource_id
        assert new.pairing_source == old.pairing_source
        assert new.original_deadline == old.original_deadline
        assert new.sequence_number == old.sequence_number
    assert after["Problem Set 1"].personal_deadline == deadline
    assert after["Problem Set 1"].completion_status == "in_progress"
    assert after["My own task"].id == task["id"]
    assert (
        ctx.course_order(course_id)
        == course_before
        == [
            "Exam 1",
            "Problem Set 1",
            "My own task",
        ]
    )
    assert ctx.queue() == queue_before == ["Problem Set 1", "Exam 1", "My own task"]
