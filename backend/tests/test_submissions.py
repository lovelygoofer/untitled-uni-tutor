"""Submission drafts, uploads with intake checks, typed answers and extraction."""

from __future__ import annotations

import base64
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import create_db_engine, get_db
from app.main import create_app
from app.models.course import Assignment, Course
from app.models.stored_file import FileReference, StoredFile
from app.models.submission import SubmissionFile
from app.services.extraction.service import ExtractionService, get_extraction_service
from app.services.files import get_file_store
from app.services.files.store import FileStore
from app.services.submissions import SubmissionService, get_submission_service

HEADERS = {
    "X-Requested-With": "untitled-uni-tutor",
    "Origin": "http://localhost:3000",
    "Content-Type": "application/json",
}
SAMPLE_PDF = Path(__file__).parent / "fixtures" / "extraction" / "sample.pdf"


@pytest.fixture
def ctx(migrated_database_url: str, tmp_path: Path) -> Iterator[dict]:
    engine = create_db_engine(migrated_database_url)
    factory = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    settings = Settings(
        env="test",
        database_url=migrated_database_url,
        storage_dir=tmp_path / "storage",
        work_dir=tmp_path / "work",
        upload_max_bytes=64 * 1024,
    )
    store = FileStore(settings.resolved_storage_dir, factory)
    extraction = ExtractionService(store, factory, settings, isolation="inline")
    service = SubmissionService(
        settings=settings,
        session_factory=factory,
        file_store=store,
        extract=extraction.extract,
        inline=True,
    )
    with factory() as s, s.begin():
        course = Course(
            provider="ocw",
            provider_course_uid="uid-1",
            course_number="99.1",
            title="Synthetic",
            original_url="https://ocw.mit.edu/courses/x/",
        )
        s.add(course)
        s.flush()
        assignment = Assignment(course_id=course.id, provider_key="user:1", title="PS 1")
        s.add(assignment)
        s.flush()
        assignment_id = assignment.id

    app = create_app(settings)

    def db():
        with factory() as session:
            yield session

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_submission_service] = lambda: service
    app.dependency_overrides[get_extraction_service] = lambda: extraction
    app.dependency_overrides[get_file_store] = lambda: store
    with TestClient(
        app, base_url="http://localhost:8000", raise_server_exceptions=False, headers=HEADERS
    ) as client:
        yield {
            "client": client,
            "assignment_id": assignment_id,
            "factory": factory,
            "settings": settings,
        }
    engine.dispose()


def upload(client: TestClient, submission_id: str, name: str, data: bytes, **headers):
    return client.post(
        f"/api/submissions/{submission_id}/files",
        json={"filename": name, "content_base64": base64.b64encode(data).decode()},
        headers=headers,
    )


def test_draft_upload_extract_and_submit(ctx):
    client, assignment_id = ctx["client"], ctx["assignment_id"]
    draft = client.post(f"/api/assignments/{assignment_id}/submissions", json={}).json()
    assert draft["status"] == "draft" and draft["attempt_number"] == 1
    same = client.post(f"/api/assignments/{assignment_id}/submissions", json={}).json()
    assert same["id"] == draft["id"]

    added = upload(client, draft["id"], "answer.pdf", SAMPLE_PDF.read_bytes())
    assert added.status_code == 201, added.text
    file_row = added.json()
    assert file_row["detected_kind"] == "pdf"
    assert file_row["extraction_status"] in {"succeeded", "partial"}

    typed = client.post(f"/api/submissions/{draft['id']}/text", json={"text": "# Part b\n42"})
    assert typed.status_code == 201
    assert typed.json()["original_filename"] == "typed-answer.md"

    text = client.get(f"/api/submission-files/{file_row['id']}/text").json()
    assert text["blocks"] and all(b["text"] is not None for b in text["blocks"])

    submitted = client.post(f"/api/submissions/{draft['id']}/submit").json()
    assert submitted["status"] == "submitted" and submitted["submitted_at"]
    assert len(submitted["files"]) == 2

    # Frozen after submitting; the next draft is attempt 2.
    assert upload(client, draft["id"], "late.txt", b"late").status_code == 409
    assert client.delete(f"/api/submission-files/{file_row['id']}").status_code == 409
    nxt = client.post(f"/api/assignments/{assignment_id}/submissions", json={}).json()
    assert nxt["attempt_number"] == 2

    with ctx["factory"]() as s:
        assignment = s.get(Assignment, assignment_id)
        assert assignment.completion_status == "completed"
        refs = list(s.scalars(select(FileReference)))
        assert {r.owner_type for r in refs} == {"submission_file"}


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("tool.exe", b"MZ\x90\x00" + b"\x00" * 64),
        ("bundle.zip", b"PK\x03\x04" + b"\x00" * 64),
        ("page.html", b"<html><body>hi</body></html>"),
        ("fake.pdf", b"just some text pretending to be a pdf\n"),
        ("page.txt", b"<!DOCTYPE html><html><body><script>x</script></body></html>"),
    ],
)
def test_dangerous_or_mismatched_uploads_are_refused(ctx, name, data):
    client, assignment_id = ctx["client"], ctx["assignment_id"]
    draft = client.post(f"/api/assignments/{assignment_id}/submissions", json={}).json()
    response = upload(client, draft["id"], name, data)
    assert response.status_code == 415, response.text
    assert response.json()["error"]["code"] == "file_refused"
    with ctx["factory"]() as s:
        assert not list(s.scalars(select(FileReference)))


def test_upload_size_limit(ctx):
    client, assignment_id = ctx["client"], ctx["assignment_id"]
    draft = client.post(f"/api/assignments/{assignment_id}/submissions", json={}).json()
    response = upload(client, draft["id"], "big.txt", b"a" * (64 * 1024 + 1))
    assert response.status_code == 413


def test_uploads_are_json_and_need_the_csrf_header(ctx):
    client, assignment_id = ctx["client"], ctx["assignment_id"]
    draft = client.post(f"/api/assignments/{assignment_id}/submissions", json={}).json()
    no_header = upload(client, draft["id"], "a.txt", b"hi", **{"X-Requested-With": ""})
    assert no_header.status_code == 403
    raw = client.post(
        f"/api/submissions/{draft['id']}/files",
        content=b"hi",
        headers={"Content-Type": "application/octet-stream"},
    )
    assert raw.status_code == 415
    assert raw.json()["error"]["code"] == "json_required"
    bad = client.post(
        f"/api/submissions/{draft['id']}/files",
        json={"filename": "a.txt", "content_base64": "not base64!"},
    )
    assert bad.status_code == 422


def test_empty_submission_cannot_be_submitted_and_drafts_can_be_discarded(ctx):
    client, assignment_id = ctx["client"], ctx["assignment_id"]
    draft = client.post(f"/api/assignments/{assignment_id}/submissions", json={}).json()
    assert client.post(f"/api/submissions/{draft['id']}/submit").status_code == 400
    upload(client, draft["id"], "a.txt", b"hello\n")
    assert client.delete(f"/api/submissions/{draft['id']}").status_code == 204
    assert client.get(f"/api/assignments/{assignment_id}/submissions").json()["submissions"] == []
    with ctx["factory"]() as s:
        assert not list(s.scalars(select(FileReference)))


def test_removing_a_course_releases_its_submission_files(ctx):
    client, assignment_id = ctx["client"], ctx["assignment_id"]
    draft = client.post(f"/api/assignments/{assignment_id}/submissions", json={}).json()
    assert upload(client, draft["id"], "answer.pdf", SAMPLE_PDF.read_bytes()).status_code == 201
    assert client.post(f"/api/submissions/{draft['id']}/submit").status_code == 200
    with ctx["factory"]() as s:
        course_id = s.get(Assignment, assignment_id).course_id
    assert client.delete(f"/api/courses/{course_id}").status_code == 204
    with ctx["factory"]() as s:
        assert not list(s.scalars(select(FileReference)))
        assert not list(s.scalars(select(StoredFile)))


def test_pending_extraction_is_recovered_after_a_restart(ctx):
    client, assignment_id, factory = ctx["client"], ctx["assignment_id"], ctx["factory"]
    draft = client.post(f"/api/assignments/{assignment_id}/submissions", json={}).json()
    row = upload(client, draft["id"], "answer.pdf", SAMPLE_PDF.read_bytes()).json()
    # Simulate the app stopping while extraction was still running.
    with factory() as s, s.begin():
        stored = s.get(SubmissionFile, row["id"])
        stored.extraction_status = "pending"
        stored.extraction_id = None
        file_id = stored.file_id
    with factory() as s:
        sha_before = s.get(StoredFile, file_id).sha256

    # Restart: the lifespan marks the stuck extraction as interrupted.
    with TestClient(create_app(ctx["settings"]), base_url="http://localhost:8000") as fresh:
        assert fresh.get("/api/health").status_code == 200
    listed = client.get(f"/api/assignments/{assignment_id}/submissions").json()
    status = listed["submissions"][0]["files"][0]["extraction_status"]
    assert status == "interrupted"

    retried = client.post(f"/api/submission-files/{row['id']}/extraction")
    assert retried.status_code == 200, retried.text
    assert retried.json()["extraction_status"] in {"succeeded", "partial"}
    # Only derived text was redone; the uploaded file is the same.
    with factory() as s:
        stored = s.get(SubmissionFile, row["id"])
        assert stored.file_id == file_id
        assert s.get(StoredFile, file_id).sha256 == sha_before
    again = client.post(f"/api/submission-files/{row['id']}/extraction")
    assert again.status_code == 409
