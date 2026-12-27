"""The import and course-workspace HTTP API, end to end with a synthetic OCW site."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import create_db_engine, get_db
from app.main import create_app
from app.services.files import get_file_store
from app.services.files.store import FileStore
from app.services.imports.service import ImportService
from app.services.imports.worker import get_import_service, run_inline
from app.services.net.safe_http import FetcherConfig, SafeFetcher
from tests.fake_ocw import BASE, COURSE_UID, SLUG, FakeOcw

COURSE_URL = f"{BASE}/courses/{SLUG}/"
HEADERS = {
    "X-Requested-With": "untitled-uni-tutor",
    "Origin": "http://localhost:3000",
    "Content-Type": "application/json",
}


@pytest.fixture
def fake() -> FakeOcw:
    return FakeOcw()


@pytest.fixture
def api(migrated_database_url: str, tmp_path: Path, fake: FakeOcw) -> Iterator[TestClient]:
    engine = create_db_engine(migrated_database_url)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    settings = Settings(
        env="test",
        database_url=migrated_database_url,
        storage_dir=tmp_path / "storage",
        cache_dir=tmp_path / "cache",
    )
    store = FileStore(settings.resolved_storage_dir, factory)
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
        yield client
    engine.dispose()


def import_course(api: TestClient) -> dict:
    found = api.get("/api/providers/ocw/search", params={"q": "99.123"}).json()["candidates"]
    edition = found[0]
    response = api.post(
        "/api/imports",
        json={
            "provider": "ocw",
            "source_url": edition["source_url"],
            "provider_course_uid": edition["provider_course_uid"],
        },
    )
    assert response.status_code == 202, response.text
    return response.json()


def test_state_changing_endpoints_need_the_csrf_header(api):
    response = api.post(
        "/api/imports",
        json={"source_url": COURSE_URL, "provider_course_uid": COURSE_UID},
        headers={"X-Requested-With": ""},
    )
    assert response.status_code == 403


def test_search_import_select_and_browse(api):
    run = import_course(api)
    assert run["status"] == "awaiting_selection"

    inventory = api.get(f"/api/imports/{run['id']}/inventory").json()
    assert inventory["course"]["course_number"] == "99.123"
    by_title = {r["title"]: r for r in inventory["resources"]}
    assert by_title["Problem Set 1"]["proposed_action"] == "download"
    assert by_title["Guest Slides"]["proposed_action"] == "link"
    assert "rights" in by_title["Guest Slides"]["proposal_reason"].lower()
    assert by_title["Mystery Handout"]["rights_class"] == "unknown"
    assert by_title["Lecture 1 Video"]["external_urls"]["youtube"]
    for r in inventory["resources"]:
        assert {"original_url", "rights_class", "download_status", "license_name"} <= set(r)

    chosen = [by_title["Problem Set 1"]["id"], by_title["Lecture 1 Notes"]["id"]]
    done = api.post(f"/api/imports/{run['id']}/selection", json={"resource_ids": chosen}).json()
    assert done["status"] == "completed", done
    assert done["report"]["downloads"]["downloaded"] == 2

    courses = api.get("/api/courses").json()["courses"]
    assert len(courses) == 1
    course_id = courses[0]["id"]
    assert courses[0]["progress"]["resources_downloaded"] == 2

    course = api.get(f"/api/courses/{course_id}").json()
    assert [i["title"] for i in course["syllabus"]][:2] == ["Syllabus", "Unit 1: Foundations"]
    assert {a["title"] for a in course["assignments"]} == {"Problem Set 1", "Exam 1"}

    resources = api.get(f"/api/courses/{course_id}/resources").json()["resources"]
    ps1 = next(r for r in resources if r["title"] == "Problem Set 1")
    file = api.get(f"/api/resources/{ps1['id']}/file")
    assert file.status_code == 200
    assert file.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in file.headers["content-security-policy"]
    assert file.content.startswith(b"%PDF")

    guest = next(r for r in resources if r["title"] == "Guest Slides")
    assert api.get(f"/api/resources/{guest['id']}/file").status_code == 404


def test_completion_tracking_and_assignment_management(api):
    import_course(api)
    course_id = api.get("/api/courses").json()["courses"][0]["id"]
    course = api.get(f"/api/courses/{course_id}").json()

    item = course["syllabus"][1]
    patched = api.patch(
        f"/api/syllabus-items/{item['id']}",
        json={"completion_status": "completed", "personal_scheduled_date": "2026-12-28"},
    ).json()
    assert patched["completion_status"] == "completed"
    assert patched["personal_scheduled_date"] == "2026-12-28"

    ps1 = next(a for a in course["assignments"] if a["title"] == "Problem Set 1")
    assert ps1["original_deadline"] is None and ps1["needs_review"] is True
    updated = api.patch(
        f"/api/assignments/{ps1['id']}",
        json={"personal_deadline": "2026-12-30T17:00:00+00:00", "needs_review": False},
    ).json()
    assert updated["personal_deadline"].startswith("2026-12-30T17:00:00")
    done = api.patch(f"/api/assignments/{ps1['id']}", json={"completion_status": "completed"})
    assert done.json()["completed_at"]

    naive = api.patch(
        f"/api/assignments/{ps1['id']}", json={"personal_deadline": "2026-12-30T17:00:00"}
    )
    assert naive.status_code == 422

    own = api.post(
        f"/api/courses/{course_id}/assignments",
        json={"title": "Review notes", "personal_deadline": "2026-12-29T09:00:00+00:00"},
    )
    assert own.status_code == 201
    listed = api.get("/api/assignments").json()["assignments"]
    assert listed[0]["title"] == "Review notes"  # nearest deadline first
    assert listed[0]["course"]["course_number"] == "99.123"
    assert api.delete(f"/api/assignments/{own.json()['id']}").status_code == 204
    assert api.delete(f"/api/assignments/{ps1['id']}").status_code == 409

    progress = api.get(f"/api/courses/{course_id}").json()["progress"]
    assert progress["syllabus_completed"] == 1
    assert progress["assignments_completed"] == 1


def test_refresh_retry_cancel_and_delete(api):
    run = import_course(api)
    again = import_course(api)
    assert again["id"] == run["id"]  # joins the run waiting for a selection

    cancelled = api.post(f"/api/imports/{run['id']}/cancel").json()
    assert cancelled["status"] == "cancelled"
    # Cancelled at the selection step: Retry asks for the selection again.
    retried = api.post(f"/api/imports/{run['id']}/retry").json()
    assert retried["status"] == "awaiting_selection"
    api.post(f"/api/imports/{run['id']}/cancel")

    course_id = api.get("/api/courses").json()["courses"][0]["id"]
    refresh = api.post(f"/api/courses/{course_id}/refresh")
    assert refresh.status_code == 202
    assert refresh.json()["kind"] == "refresh"
    api.post(f"/api/imports/{refresh.json()['id']}/cancel")

    assert api.delete(f"/api/courses/{course_id}").status_code == 204
    assert api.get("/api/courses").json()["courses"] == []
    assert api.get(f"/api/courses/{course_id}").status_code == 404


def test_errors_use_the_standard_shape(api):
    response = api.post(
        "/api/imports", json={"source_url": "https://evil.example/", "provider_course_uid": "x"}
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_source"
    assert api.get("/api/imports/nope").json()["error"]["code"] == "not_found"


def test_search_explains_that_proxies_are_not_supported(api, monkeypatch):
    from app.services.imports.worker import get_import_service
    from app.services.net.safe_http import PROXY_MESSAGE, FetchError

    service = api.app.dependency_overrides[get_import_service]()

    def refuse(query):
        raise FetchError("proxy_not_supported", PROXY_MESSAGE, url="https://ocw.mit.edu/")

    monkeypatch.setattr(service.discovery, "search", refuse)
    response = api.get("/api/providers/ocw/search", params={"q": "18.01"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "proxy_not_supported"
    assert "proxy" in response.json()["error"]["message"].lower()


def test_queue_api_reorder_and_cancel(api):
    from tests.fake_ocw import OLD_SLUG, OLD_UID, OTHER_SLUG, OTHER_UID

    service = api.app.dependency_overrides[get_import_service]()
    service.submit = lambda *_: None
    first = api.post(
        "/api/imports", json={"source_url": COURSE_URL, "provider_course_uid": COURSE_UID}
    ).json()

    # Search results can include other confirmed editions; explicitly queue two.
    def enqueue(slug, uid):
        response = api.post(
            "/api/imports",
            json={
                "source_url": f"{BASE}/courses/{slug}/",
                "provider_course_uid": uid,
            },
        )
        assert response.status_code == 202
        return response.json()

    second = enqueue(OLD_SLUG, OLD_UID)
    third = enqueue(OTHER_SLUG, OTHER_UID)
    # All active entries must be returned, even with terminal history limit=1.
    assert len(api.get("/api/imports?limit=1").json()["imports"]) == 3
    assert api.post(f"/api/imports/{third['id']}/move?direction=up").status_code == 200
    assert [r["id"] for r in api.get("/api/imports").json()["imports"]] == [
        first["id"],
        third["id"],
        second["id"],
    ]
    assert api.post(f"/api/imports/{second['id']}/cancel").json()["status"] == "cancelled"
    assert api.post(f"/api/imports/{second['id']}/move?direction=up").status_code == 409
    assert api.post(f"/api/imports/{third['id']}/move?direction=sideways").status_code == 422
