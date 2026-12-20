"""OCW discovery and import, end to end against a synthetic site (no network)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.session import create_db_engine
from app.models.course import Assignment, Course, ImportRun, Resource, SyllabusItem
from app.models.stored_file import FileReference
from app.services.files.store import FileStore
from app.services.imports.service import ImportError_, ImportService
from app.services.imports.worker import run_inline
from app.services.net.safe_http import FetcherConfig, SafeFetcher
from app.services.providers.ocw.discovery import normalize_course_number, slug_from_url
from tests.fake_ocw import BASE, COURSE_UID, OLD_UID, OTHER_UID, SLUG, FakeOcw

COURSE_URL = f"{BASE}/courses/{SLUG}/"


@pytest.fixture
def engine(migrated_database_url: str) -> Iterator[Engine]:
    engine = create_db_engine(migrated_database_url)
    yield engine
    engine.dispose()


@pytest.fixture
def factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture
def fake() -> FakeOcw:
    return FakeOcw()


class Sleeps(list[float]):
    def __call__(self, seconds: float) -> None:
        self.append(seconds)


@pytest.fixture
def sleeps() -> Sleeps:
    return Sleeps()


def build_service(
    fake: FakeOcw,
    factory: sessionmaker[Session],
    tmp_path: Path,
    sleeps: Sleeps,
    *,
    extract=None,
    **settings_kw,
) -> ImportService:
    settings = Settings(
        env="test",
        database_url=str(factory.kw["bind"].url),
        storage_dir=tmp_path / "storage",
        cache_dir=tmp_path / "cache",
        **settings_kw,
    )
    fetcher = SafeFetcher(FetcherConfig(), transport=fake.transport(), sleep=sleeps)
    service = ImportService(
        settings=settings,
        session_factory=factory,
        file_store=FileStore(settings.resolved_storage_dir, factory),
        fetcher=fetcher,
        extract=extract,
    )
    run_inline(service)
    return service


@pytest.fixture
def service(fake, factory, tmp_path, sleeps) -> ImportService:
    return build_service(fake, factory, tmp_path, sleeps)


def resources_by_name(factory) -> dict[str, Resource]:
    with factory() as s:
        return {r.provider_uid: r for r in s.scalars(select(Resource))}


def start(service: ImportService) -> ImportRun:
    run = service.start(source_url=COURSE_URL, provider_course_uid=COURSE_UID)
    return service.get_run(run.id)


# ---------------------------------------------------------------- discovery


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("18.01SC", "18-01sc"),
        ("18-01", "18-01"),
        ("18 01", "18-01"),
        ("6.0001", "6-0001"),
        ("21G.101", "21g-101"),
        ("RES.18-001", "res-18-001"),
        ("calculus", None),
        ("18", None),
    ],
)
def test_course_numbers_normalize_to_slug_prefixes(query, expected):
    assert normalize_course_number(query) == expected


def test_only_ocw_course_urls_are_accepted():
    assert slug_from_url(f"http://www.ocw.mit.edu/courses/{SLUG}/pages/syllabus/") == SLUG
    assert slug_from_url("https://evil.example/courses/x/") is None
    assert slug_from_url("https://ocw.mit.edu/search/?q=x") is None


def test_search_by_number_lists_editions_exact_first(service):
    candidates = service.search("99.123")
    uids = [c["provider_course_uid"] for c in candidates]
    assert uids[:2] == [COURSE_UID, OLD_UID]  # exact matches, newest first
    assert uids[2] == OTHER_UID
    first, _, related = candidates
    assert first["match"] == "exact" and related["match"] == "related"
    assert "2 editions share course number 99.123" in first["note"]
    assert "Related course" in related["note"]
    assert first["instructors"] == ["Prof. Ada Example"]
    assert first["term"] == "Fall" and first["year"] == "2025"
    assert first["download_available"] is True
    assert first["source_url"] == COURSE_URL


def test_search_by_title_and_url(service, fake):
    by_title = service.search("synthetic systems")
    assert {c["provider_course_uid"] for c in by_title} == {COURSE_UID, OLD_UID, OTHER_UID}
    by_url = service.search(COURSE_URL + "pages/syllabus/")
    assert [c["provider_course_uid"] for c in by_url] == [COURSE_UID]
    assert by_url[0]["match"] == "url"
    assert service.search("nothing matches this") == []


def test_search_results_are_cached(service, fake):
    service.search("99.123")
    before = len(fake.requests)
    service.search("99.123")
    assert len(fake.requests) == before


def test_nothing_is_written_before_confirmation(service, factory):
    service.search("99.123")
    with factory() as s:
        assert s.scalars(select(Course)).first() is None
        assert s.scalars(select(ImportRun)).first() is None


def test_start_requires_the_confirmed_edition(service):
    with pytest.raises(ImportError_) as err:
        service.start(source_url=COURSE_URL, provider_course_uid=OLD_UID)
    assert err.value.code == "edition_mismatch"


def test_package_mode_is_not_available_without_consent(service):
    with pytest.raises(ImportError_) as err:
        service.start(source_url=COURSE_URL, provider_course_uid=COURSE_UID, mode="package")
    assert err.value.code == "mode_not_available"


# ---------------------------------------------------------------- metadata


def test_metadata_phase_persists_course_syllabus_resources_and_assignments(service, factory):
    run = start(service)
    assert run.status == "awaiting_selection", run.error
    with factory() as s:
        course = s.scalars(select(Course)).one()
        assert course.course_number == "99.123"
        assert course.instructors == ["Prof. Ada Example"]
        assert "MIT OpenCourseWare" in course.attribution_text
        assert "CC BY-NC-SA 4.0" in course.attribution_text

        items = list(s.scalars(select(SyllabusItem).order_by(SyllabusItem.sequence_number)))
        assert [i.title for i in items] == [
            "Syllabus",
            "Unit 1: Foundations",
            "Exam 1",
            "Lecture Notes",
        ]
        assert all(i.sequence_source == "nav" for i in items)
        assert all(i.original_deadline is None for i in items)  # never invented
        by_title = {i.title: i for i in items}
        assert by_title["Exam 1"].parent_id == by_title["Unit 1: Foundations"].id
        assert by_title["Exam 1"].item_type == "exam"
        body = by_title["Unit 1: Foundations"].source_metadata["body_text"]
        assert "Problem set 1" in body
        assert "alert" not in body and "Previous" not in body

        assignments = {a.title: a for a in s.scalars(select(Assignment))}
        ps1 = assignments["Problem Set 1"]
        assert ps1.needs_review and ps1.pairing_source == "source"
        assert s.get(Resource, ps1.solution_resource_id).provider_uid == "ps1sol"
        assert assignments["Exam 1"].kind == "exam"
        assert (
            s.get(Resource, assignments["Exam 1"].solution_resource_id).provider_uid == "exam1sol"
        )
        assert all(a.original_deadline is None for a in assignments.values())

    res = resources_by_name(factory)
    assert res["ps1"].download_status == "selected"
    assert res["ps1"].category == "problem_set"
    assert res["ps1"].syllabus_item_id is not None
    assert res["ps1"].rights_class == "open_license"
    assert res["restricted"].download_status == "link_only"
    assert res["restricted"].rights_class == "restricted"
    assert "All rights reserved" in res["restricted"].download_error
    assert res["mystery"].rights_class == "unknown"
    assert res["mystery"].download_status == "link_only"
    assert res["mystery"].category == "reading"  # from the download page group
    assert res["lecture-1-video"].download_status == "link_only"
    assert res["lecture-1-video"].external_urls["youtube"].endswith("abc123XYZ")
    assert res["huge"].download_status == "link_only"
    assert res["gone"].download_status == "selected"  # readings are preselected
    assert res["ps1sol"].download_status == "selected"
    assert run.report["inventory"]["resources"] == 10


def test_resource_without_licence_falls_back_to_course_licence(fake, factory, tmp_path, sleeps):
    fake.resources["lec1"].pop("license")
    service = build_service(fake, factory, tmp_path, sleeps)
    start(service)
    lec1 = resources_by_name(factory)["lec1"]
    assert lec1.rights_class == "open_license"
    assert lec1.rights_source == "course_fallback"


def test_course_that_hides_downloads_keeps_everything_as_links(fake, factory, tmp_path, sleeps):
    fake.hide_download = True
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    assert run.status == "awaiting_selection"
    statuses = {r.download_status for r in resources_by_name(factory).values()}
    assert statuses == {"link_only"}
    with pytest.raises(ImportError_) as err:
        service.select(run.id, [resources_by_name(factory)["ps1"].id])
    assert err.value.code == "not_downloadable"


def test_malformed_page_is_reported_and_the_import_continues(fake, factory, tmp_path, sleeps):
    url = f"{BASE}/courses/{SLUG}/pages/lecture-notes/data.json"
    fake.overrides[url] = lambda r: httpx2.Response(200, content=b"{not json")
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    assert run.status == "awaiting_selection"
    assert any("lecture-notes" in w for w in run.report["warnings"])


def test_course_without_pages_imports_resources_only(fake, factory, tmp_path, sleeps):
    fake.pages = {"x": {"title": "no uid"}}
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    assert run.status == "awaiting_selection"
    assert any("No syllabus pages" in w for w in run.report["warnings"])
    assert len(resources_by_name(factory)) == 10


def test_robots_txt_is_obeyed(fake, factory, tmp_path, sleeps):
    fake.robots = f"User-agent: *\nDisallow: /courses/{SLUG}/\n"
    service = build_service(fake, factory, tmp_path, sleeps)
    with pytest.raises(ImportError_):
        # resolving the edition is already disallowed
        start(service)
    assert not any("/resources/" in u for u in fake.requests)


def test_cancel_during_metadata(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    url = f"{BASE}/courses/{SLUG}/pages/unit-1/data.json"

    def cancel_then_answer(request):
        with factory() as s:
            run_id = s.scalars(select(ImportRun.id)).one()
        service.cancel(run_id)
        return httpx2.Response(200, json=fake.pages["unit-1"])

    fake.overrides[url] = cancel_then_answer
    run = start(service)
    assert run.status == "cancelled"
    assert not any("/resources/" in u for u in fake.requests)


# ---------------------------------------------------------------- downloads


def test_selected_downloads_go_to_the_file_store_with_a_report(fake, factory, tmp_path, sleeps):
    extracted = []

    class Summary:
        status = "succeeded"
        id = "ext-1"
        char_count = 10

    def extract(file_id):
        extracted.append(file_id)
        return Summary()

    service = build_service(fake, factory, tmp_path, sleeps, extract=extract)
    run = start(service)
    res = resources_by_name(factory)
    run = service.select(run.id, [res["ps1"].id, res["lec1"].id, res["gone"].id])
    assert run.status == "completed_with_errors"
    res = resources_by_name(factory)
    assert res["ps1"].download_status == "downloaded"
    assert res["ps1"].file_id and res["ps1"].sha256 and res["ps1"].retrieved_at
    assert res["gone"].download_status == "unavailable"
    assert res["exam1"].download_status == "skipped"  # preselected but untick
    with factory() as s:
        refs = list(s.scalars(select(FileReference)))
        assert {r.owner_id for r in refs} == {res["ps1"].id, res["lec1"].id}
        assert all(r.owner_type == "resource" for r in refs)
    downloads = run.report["downloads"]
    assert downloads["downloaded"] == 2
    assert downloads["unavailable"] == 1
    assert downloads["link_only"] == 4
    assert downloads["skipped"] >= 1
    assert len(extracted) == 2
    item = next(i for i in run.report["items"] if i["resource_id"] == res["ps1"].id)
    assert item["extraction"]["status"] == "succeeded"


def test_restricted_resources_cannot_be_selected(service, factory):
    run = start(service)
    with pytest.raises(ImportError_) as err:
        service.select(run.id, [resources_by_name(factory)["restricted"].id])
    assert err.value.code == "not_downloadable"


def test_reimport_is_idempotent_and_does_not_redownload(service, factory, fake):
    run = start(service)
    res = resources_by_name(factory)
    service.select(run.id, [res["ps1"].id])
    file_url = f"{BASE}{fake.resources['ps1']['file']}"
    assert fake.counts()[file_url] == 1

    second = start(service)
    assert second.kind == "refresh"
    assert second.status == "awaiting_selection"
    with factory() as s:
        assert len(list(s.scalars(select(Course)))) == 1
        assert len(list(s.scalars(select(SyllabusItem)))) == 4
        assert len(list(s.scalars(select(Resource)))) == 10
        assert len(list(s.scalars(select(Assignment)))) == 2
    after = resources_by_name(factory)
    assert after["ps1"].download_status == "downloaded"
    assert after["ps1"].file_id == res["ps1"].file_id or after["ps1"].file_id
    service.select(second.id, [after["ps1"].id])
    assert fake.counts()[file_url] == 1


def test_user_progress_survives_refresh(service, factory):
    start(service)
    with factory() as s, s.begin():
        item = s.scalars(select(SyllabusItem).where(SyllabusItem.title == "Exam 1")).one()
        item.completion_status = "completed"
    run = start(service)
    service.cancel(run.id)
    start(service)
    with factory() as s:
        item = s.scalars(select(SyllabusItem).where(SyllabusItem.title == "Exam 1")).one()
        assert item.completion_status == "completed"


def test_transient_errors_are_retried_with_backoff(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    file_url = f"{BASE}{fake.resources['ps1']['file']}"
    calls = {"n": 0}

    def flaky(request):
        calls["n"] += 1
        if calls["n"] <= 2:
            return httpx2.Response(503)
        return httpx2.Response(200, content=b"%PDF-1.4 ok")

    fake.overrides[file_url] = flaky
    sleeps.clear()
    run = service.select(run.id, [resources_by_name(factory)["ps1"].id])
    assert run.status == "completed"
    assert 2.0 in sleeps and 8.0 in sleeps


def test_failed_downloads_can_be_retried(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    file_url = f"{BASE}{fake.resources['lec1']['file']}"
    fake.overrides[file_url] = lambda r: httpx2.Response(500)
    run = service.select(run.id, [resources_by_name(factory)["lec1"].id])
    assert run.status == "completed_with_errors"
    assert resources_by_name(factory)["lec1"].download_status == "failed"

    del fake.overrides[file_url]
    run = service.retry(run.id)
    assert run.status == "completed"
    assert resources_by_name(factory)["lec1"].download_status == "downloaded"


def test_redirect_to_a_foreign_host_is_refused(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    file_url = f"{BASE}{fake.resources['ps1']['file']}"
    fake.overrides[file_url] = lambda r: httpx2.Response(
        302, headers={"location": "https://evil.example/steal"}
    )
    run = service.select(run.id, [resources_by_name(factory)["ps1"].id])
    ps1 = resources_by_name(factory)["ps1"]
    assert ps1.download_status == "failed"
    assert "not allowed" in ps1.download_error
    assert not any("evil.example" in u for u in fake.requests)


def test_oversized_download_is_stopped(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps, course_resource_max_bytes=1000)
    run = start(service)
    file_url = f"{BASE}{fake.resources['ps1']['file']}"

    def endless(request):
        return httpx2.Response(200, content=iter([b"x" * 600, b"x" * 600, b"x" * 600]))

    fake.overrides[file_url] = endless
    service.select(run.id, [resources_by_name(factory)["ps1"].id])
    ps1 = resources_by_name(factory)["ps1"]
    assert ps1.download_status == "failed"
    assert "limit" in ps1.download_error
    assert ps1.file_id is None


def test_interrupted_runs_are_marked_and_resumable(service, factory):
    run = start(service)
    with factory() as s, s.begin():
        s.get(ImportRun, run.id).status = "downloading"
    assert service.mark_interrupted() == 1
    assert service.get_run(run.id).status == "interrupted"
    resumed = service.retry(run.id)
    # The preselected downloads ran; the one missing file is reported, not fatal.
    assert resumed.status == "completed_with_errors"
    statuses = {i["title"]: i["status"] for i in resumed.report["items"]}
    assert statuses["Missing File"] == "unavailable"
    assert statuses["Problem Set 1"] == "downloaded"


def test_solutions_tagged_as_exams_are_paired_not_suggested_as_assignments():
    from app.services.providers.base import ParsedResource
    from app.services.providers.ocw.classify import category_for, pair_assignments

    def res(name, title, lrts):
        category, source = category_for(lrts, title, f"{name}.pdf")
        return ParsedResource(
            uid=name,
            title=title,
            kind="document",
            category=category,
            category_source=source,
            original_url=f"{BASE}/courses/{SLUG}/resources/{name}/",
            source_file_url=f"{BASE}/courses/{SLUG}/{'b' * 32}_{name}.pdf",
            parent_uid="exams-page",
        )

    # Shapes seen on real OCW pages: every exam on one page, solutions tagged twice.
    items = [
        res("exam1", "Exam 1", ["Exams"]),
        res("exam1sol", "Exam 1 Solutions", ["Exams", "Exam Solutions"]),
        res("exam2", "Exam 2", ["Exams"]),
        res("exam2sol", "Exam 2 Solutions", ["Exams", "Exam Solutions"]),
        res("pe1sol", "Practice Exam 1 Solutions", ["Exams"]),
        res("ps1", "Problem Set 1", ["Problem Sets"]),
    ]
    assert items[1].category == "exam_solution"
    assert items[4].category == "exam_solution"  # title says solutions
    pairs = {a.title: a.solution_uid for a in pair_assignments(items)}
    assert pairs == {"Exam 1": "exam1sol", "Exam 2": "exam2sol", "Problem Set 1": None}


def test_cancelled_downloads_resume_on_retry(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    res = resources_by_name(factory)
    wanted = [res["ps1"].id, res["lec1"].id]
    first_url = min((res["ps1"], res["lec1"]), key=lambda r: (r.category, r.title)).source_file_url

    def cancel_while_downloading(request):
        service.cancel(run.id)
        del fake.overrides[first_url]  # answer normally from now on
        fake.requests.pop()  # fake.handle records the request again
        return fake.handle(request)

    fake.overrides[first_url] = cancel_while_downloading
    run = service.select(run.id, wanted)
    assert run.status == "cancelled"
    assert run.report["downloads"]["downloaded"] == 1
    assert run.report["downloads"]["remaining"] == 1
    states = {r.download_status for r in resources_by_name(factory).values() if r.id in wanted}
    assert states == {"downloaded", "selected"}

    run = service.retry(run.id)
    assert run.status == "completed"
    res = resources_by_name(factory)
    assert res["ps1"].download_status == "downloaded"
    assert res["lec1"].download_status == "downloaded"


def test_retry_after_cancelling_the_selection_step_asks_again(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    assert run.status == "awaiting_selection"
    service.cancel(run.id)
    before = len(fake.requests)
    run = service.retry(run.id)
    assert run.status == "awaiting_selection"
    assert len(fake.requests) == before  # nothing downloaded without a confirmed selection
