"""Resources that disappear from the source and come back (issue #60, QA-11).

They are kept with their saved files, but separated from the current inventory,
workspace counts and downloads. A resource's UID is its name in the source URL.
"""

from __future__ import annotations

import shutil
from typing import Any

import httpx2
from sqlalchemy import select

from app.models.course import Resource
from app.services.imports.worker import get_import_service
from tests import test_course_api as api_base
from tests import test_ocw_importer as base

api = api_base.api
fake = base.fake

SAVED, LINK, GONE = "Lecture 1 Notes", "Lecture 1 Video", "Missing File"


def rows(api, course_id: str) -> dict[str, dict[str, Any]]:
    listed = api.get(f"/api/courses/{course_id}/resources").json()["resources"]
    return {r["title"]: r for r in listed}


def progress(api, course_id: str) -> tuple[int, int, int]:
    detail = api.get(f"/api/courses/{course_id}").json()["progress"]
    listed = next(
        c["progress"] for c in api.get("/api/courses").json()["courses"] if c["id"] == course_id
    )
    assert detail == listed
    return tuple(detail[f"resources_{k}"] for k in ("total", "downloaded", "removed"))


def inventory(api, run_id: str) -> dict[str, dict[str, Any]]:
    listed = api.get(f"/api/imports/{run_id}/inventory").json()["resources"]
    return {r["title"]: r for r in listed}


def import_all(api) -> str:
    run = api_base.import_course(api)
    ids = [
        r["id"] for r in inventory(api, run["id"]).values() if r["proposed_action"] == "download"
    ]
    done = api.post(f"/api/imports/{run['id']}/selection", json={"resource_ids": ids}).json()
    assert done["report"]["downloads"]["downloaded"] == 5
    return done["course_id"]


def refresh(api, course_id: str, tmp_path) -> dict[str, Any]:
    """A refresh after the 24-hour cache of source metadata has expired."""
    shutil.rmtree(tmp_path / "cache")
    response = api.post(f"/api/courses/{course_id}/refresh")
    assert response.status_code == 202, response.text
    return response.json()


def test_resources_disappear_and_reappear_by_uid(api, fake, tmp_path):
    course_id = import_all(api)
    before = rows(api, course_id)
    assert progress(api, course_id) == (10, 5, 0)

    # A saved file, a link and a failed download leave the source.
    taken = {key: fake.resources.pop(key) for key in ("lec1", "lecture-1-video", "gone")}
    run = refresh(api, course_id, tmp_path)
    assert progress(api, course_id) == (7, 4, 3)
    after = rows(api, course_id)
    assert {t for t, r in after.items() if r["removed_upstream"]} == {SAVED, LINK, GONE}
    assert after[SAVED]["file_id"] == before[SAVED]["file_id"]
    assert after[SAVED]["state"] == "saved" and after[SAVED]["local_file"] is True
    assert after[LINK]["original_url"] == before[LINK]["original_url"]
    assert api.get(f"/api/resources/{after[SAVED]['id']}/file").status_code == 200

    # None is offered for download again, and asking for one anyway is refused.
    offered = inventory(api, run["id"])
    assert offered[GONE]["proposed_action"] == "link"
    assert "No longer listed" in offered[GONE]["proposal_reason"]
    refused = api.post(
        f"/api/imports/{run['id']}/selection", json={"resource_ids": [after[GONE]["id"]]}
    )
    assert refused.status_code == 422
    done = api.post(f"/api/imports/{run['id']}/selection", json={"resource_ids": []}).json()
    downloads = done["report"]["downloads"]
    assert (downloads["total"], downloads["removed_upstream"]) == (7, 3)

    # They come back with the same UIDs: same rows, same saved file, current again.
    fake.resources.update(taken)
    run = refresh(api, course_id, tmp_path)
    assert progress(api, course_id) == (10, 5, 0)
    back = rows(api, course_id)
    for title in (SAVED, LINK, GONE):
        assert back[title]["id"] == before[title]["id"]
        assert back[title]["removed_upstream"] is False
    assert back[SAVED]["file_id"] == before[SAVED]["file_id"]
    assert back[LINK]["state"] == "link_only"
    assert inventory(api, run["id"])[GONE]["proposed_action"] == "download"


def test_retry_skips_removed_resources(api, fake, tmp_path):
    course_id = import_all(api)  # "Missing File" is a 404
    del fake.resources["gone"]
    run = refresh(api, course_id, tmp_path)
    # A current failure keeps the run retryable; the removed one must not come along.
    with api.app.dependency_overrides[get_import_service]().session_factory.begin() as session:
        failed = session.scalars(select(Resource).where(Resource.title == "Exam 1")).one()
        failed.download_status = "failed"
    done = api.post(f"/api/imports/{run['id']}/selection", json={"resource_ids": []}).json()
    assert done["status"] == "completed_with_errors"
    fake.requests.clear()
    assert api.post(f"/api/imports/{run['id']}/retry").status_code < 300
    assert [url for url in fake.requests if url.endswith("exam1.pdf")]
    assert not [url for url in fake.requests if url.endswith("gone.pdf")]
    assert rows(api, course_id)[GONE]["state"] == "unavailable"


def test_a_selection_left_by_a_cancelled_import_is_not_downloaded_after_removal(
    api, fake, tmp_path
):
    course_id = import_all(api)
    with api.app.dependency_overrides[get_import_service]().session_factory.begin() as session:
        waiting = session.scalars(select(Resource).where(Resource.title == GONE)).one()
        waiting.download_status = "selected"
    del fake.resources["gone"]
    run = refresh(api, course_id, tmp_path)
    assert rows(api, course_id)[GONE]["state"] == "not_selected"
    fake.requests.clear()
    api.post(f"/api/imports/{run['id']}/selection", json={"resource_ids": []})
    assert not fake.requests


def test_a_temporary_fetch_failure_is_not_a_removal(api, fake, tmp_path):
    course_id = import_all(api)
    url = f"{base.COURSE_URL}resources/lec1/data.json"
    fake.overrides[url] = lambda _request: httpx2.Response(404)
    refresh(api, course_id, tmp_path)
    assert progress(api, course_id) == (10, 5, 0)
