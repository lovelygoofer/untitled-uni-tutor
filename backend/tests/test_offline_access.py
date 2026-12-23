"""Offline study (#53): local data is read from SQLite and the FileStore only.

* Browsing an imported course (course, syllabus, assignments, resources, saved
  files, extracted text, submissions and evaluation history) makes no network
  connection, so it works with the network disconnected.
* Personal deadlines, completion and syllabus progress are edited locally, persist
  across an application restart, and repeating the same edit (a retry after a
  dropped response) neither duplicates nor changes anything.
* A resource is reported as openable offline (``local_file``) only when its bytes
  are really in local storage; a saved record whose blob is missing says so instead
  of failing with a server error.
"""

from __future__ import annotations

import socket
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.db.session import get_db
from app.main import create_app
from app.models.course import Assignment, Resource, SyllabusItem
from app.models.stored_file import StoredFile
from app.services.files import get_file_store
from app.services.imports.worker import get_import_service
from tests import test_assignment_chronology as chrono
from tests import test_grading as grading
from tests import test_submissions as subs
from tests.test_course_api import HEADERS

ctx = chrono.ctx
sub_ctx = subs.ctx


LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def _host(address: Any) -> str | None:
    return address[0] if isinstance(address, tuple) and address else None


def block_network(monkeypatch) -> list[str]:
    """Make every connection off this computer fail, as with the network unplugged.

    Loopback stays up, as it does on a real machine without internet: the app is
    local, and on Windows asyncio's event loop wakes itself through a loopback
    socket pair. Any other address, and every DNS lookup of a remote name, fails
    and is recorded.
    """
    attempts: list[str] = []
    real_connect = socket.socket.connect
    real_connect_ex = socket.socket.connect_ex
    real_create = socket.create_connection
    real_getaddrinfo = socket.getaddrinfo

    def refuse(what: Any) -> None:
        attempts.append(repr(what))
        raise OSError("network is unreachable (test)")

    def connect(self, address):
        if _host(address) in LOOPBACK or not isinstance(address, tuple):
            return real_connect(self, address)
        refuse(address)

    def connect_ex(self, address):
        if _host(address) in LOOPBACK or not isinstance(address, tuple):
            return real_connect_ex(self, address)
        refuse(address)

    def create_connection(address, *args: Any, **kwargs: Any):
        if _host(address) in LOOPBACK:
            return real_create(address, *args, **kwargs)
        refuse(address)

    def getaddrinfo(host, *args: Any, **kwargs: Any):
        if host in LOOPBACK or host is None:
            return real_getaddrinfo(host, *args, **kwargs)
        refuse(host)

    monkeypatch.setattr(socket.socket, "connect", connect)
    monkeypatch.setattr(socket.socket, "connect_ex", connect_ex)
    monkeypatch.setattr(socket, "create_connection", create_connection)
    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    return attempts


@pytest.fixture
def no_network(monkeypatch) -> Iterator[list[str]]:
    yield block_network(monkeypatch)


def restarted_client(ctx) -> TestClient:
    """A new application instance on the same database and storage folder."""
    service = ctx.service
    app = create_app(service.settings)

    def db():
        with ctx.factory() as session:
            yield session

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[get_settings] = lambda: service.settings
    app.dependency_overrides[get_import_service] = lambda: service
    app.dependency_overrides[get_file_store] = lambda: service.file_store
    return TestClient(
        app, base_url="http://localhost:8000", raise_server_exceptions=False, headers=HEADERS
    )


def by_title(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    return {r["title"]: r for r in rows}


def test_imported_course_is_browsable_without_network(ctx, no_network):
    with pytest.raises(OSError):  # the network really is unplugged in this test
        socket.create_connection(("ocw.mit.edu", 443), timeout=1)
    no_network.clear()
    course_id = ctx.import_course()  # the synthetic OCW site needs no sockets
    api = ctx.client

    course = api.get(f"/api/courses/{course_id}")
    assert course.status_code == 200, course.text
    body = course.json()
    assert body["title"] == "Synthetic Systems"
    assert body["syllabus"] and body["assignments"]
    assert api.get("/api/courses").status_code == 200
    assert api.get("/api/assignments").status_code == 200

    resources = by_title(api.get(f"/api/courses/{course_id}/resources").json()["resources"])
    saved = resources["Problem Set 1"]
    assert (saved["state"], saved["local_file"]) == ("saved", True)
    opened = api.get(f"/api/resources/{saved['id']}/file")
    assert opened.status_code == 200
    assert opened.content.startswith(b"%PDF")
    assert opened.headers["content-security-policy"] == "sandbox; default-src 'none'"

    # Links and resources that were never downloaded are not available offline.
    for title in ("Lecture 1 Video", "Huge Reading", "Missing File"):
        assert resources[title]["local_file"] is False, title

    # AI readiness is answered from local configuration, without a connection.
    assert api.get("/api/ai/status").status_code == 200
    assert no_network == [], "ordinary browsing opened a network connection"


def test_submissions_and_extracted_text_are_readable_without_network(sub_ctx, no_network):
    api, assignment_id = sub_ctx["client"], sub_ctx["assignment_id"]
    draft = api.post(f"/api/assignments/{assignment_id}/submissions", json={}).json()
    typed = api.post(f"/api/submissions/{draft['id']}/text", json={"text": "1. Feedback loops."})
    assert typed.status_code in (200, 201), typed.text
    submitted = api.post(f"/api/submissions/{draft['id']}/submit", json={})
    assert submitted.status_code == 200, submitted.text

    listed = api.get(f"/api/assignments/{assignment_id}/submissions").json()["submissions"]
    assert [s["status"] for s in listed] == ["submitted"]
    file_row = listed[0]["files"][0]
    assert file_row["original_filename"] == "typed-answer.md"
    text = api.get(f"/api/submission-files/{file_row['id']}/text")
    assert text.status_code == 200, text.text
    assert "Feedback loops" in text.text
    assert no_network == []


def test_offline_edits_persist_across_restart_and_retries_are_idempotent(ctx, no_network):
    course_id = ctx.import_course()
    api = ctx.client
    course = api.get(f"/api/courses/{course_id}").json()
    asg = next(a for a in course["assignments"] if a["title"] == "Problem Set 1")
    item = course["syllabus"][0]
    edit = {"personal_deadline": "2027-01-15T17:00:00+00:00", "completion_status": "completed"}

    first = api.patch(f"/api/assignments/{asg['id']}", json=edit)
    assert first.status_code == 200, first.text
    # The same request again (a retry after the response was lost) changes nothing.
    second = api.patch(f"/api/assignments/{asg['id']}", json=edit)
    assert second.status_code == 200
    assert second.json()["completed_at"] == first.json()["completed_at"]
    progress = {"completion_status": "completed", "personal_scheduled_date": "2027-01-10"}
    assert api.patch(f"/api/syllabus-items/{item['id']}", json=progress).status_code == 200
    assert api.patch(f"/api/syllabus-items/{item['id']}", json=progress).status_code == 200

    with restarted_client(ctx) as again:
        reread = again.get(f"/api/courses/{course_id}").json()
    saved = next(a for a in reread["assignments"] if a["id"] == asg["id"])
    assert saved["personal_deadline"].startswith("2027-01-15T17:00:00")
    assert saved["completion_status"] == "completed"
    assert saved["completed_at"] == first.json()["completed_at"]
    progressed = next(i for i in reread["syllabus"] if i["id"] == item["id"])
    assert progressed["completion_status"] == "completed"
    assert progressed["personal_scheduled_date"] == "2027-01-10"

    # Marking incomplete again is a local edit too, and nothing was duplicated.
    undone = api.patch(f"/api/assignments/{asg['id']}", json={"completion_status": "not_started"})
    assert undone.json()["completed_at"] is None
    with ctx.factory() as s:
        assert s.scalar(select(func.count()).select_from(Assignment)) == len(course["assignments"])
        assert s.scalar(select(func.count()).select_from(SyllabusItem)) == len(course["syllabus"])
    assert no_network == []


def test_a_saved_record_without_its_bytes_is_not_available_offline(ctx):
    course_id = ctx.import_course()
    api = ctx.client
    row = by_title(api.get(f"/api/courses/{course_id}/resources").json()["resources"])[
        "Lecture 1 Notes"
    ]
    assert row["local_file"] is True

    # The bytes disappear from local storage (deleted by hand, a restored backup...).
    with ctx.factory() as s:
        res = s.scalars(select(Resource).where(Resource.id == row["id"])).one()
        stored = s.get(StoredFile, res.file_id)
        assert stored is not None
    ctx.service.file_store.local_path(res.file_id).unlink()

    row = by_title(api.get(f"/api/courses/{course_id}/resources").json()["resources"])[
        "Lecture 1 Notes"
    ]
    assert (row["state"], row["local_file"]) == ("saved", False)
    missing = api.get(f"/api/resources/{row['id']}/file")
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "local_file_missing"
    message = missing.json()["error"]["message"]
    assert "missing or damaged in local storage" in message
    assert str(ctx.service.settings.resolved_storage_dir) not in message  # no local paths


grading_ctx = grading.ctx


def test_evaluation_and_review_history_are_readable_without_network(grading_ctx, monkeypatch):
    # Blocks the network only after the evaluation has been made.
    ctx = grading_ctx
    sid = ctx.submission()
    ctx.fake.queue(grading.reply(grading.item("1", marks=5)))
    made = ctx.evaluate(sid, {"questions": [{"key": "1", "max_marks": 5}]})
    assert made.status_code == 201, made.text
    eid = made.json()["id"]
    reviews_url = f"/api/submissions/{sid}/evaluations/{eid}/reviews"
    assert ctx.client.post(reviews_url, json={"action": "accepted"}).status_code == 201

    attempts = block_network(monkeypatch)

    history = ctx.client.get(f"/api/submissions/{sid}/evaluations").json()["evaluations"]
    assert [(h["id"], h["review_state"]) for h in history] == [(eid, "accepted")]
    detail = ctx.client.get(f"/api/evaluations/{eid}").json()
    assert detail["score"] == {"total_marks": 5.0, "max_marks": 5.0, "available": True}
    reviews = ctx.client.get(reviews_url).json()
    assert [r["action"] for r in reviews["reviews"]] == ["accepted"]
    result = ctx.client.get(f"/api/assignments/{ctx.assignment_id}/accepted-evaluation").json()
    assert result["status"] == "accepted" and result["evaluation"]["id"] == eid
    assert attempts == []
