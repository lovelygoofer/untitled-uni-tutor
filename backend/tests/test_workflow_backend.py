"""Backend gaps from issue #49 (QA-10 and the workflow review).

* A refresh keeps user-edited assignment titles, IDs and links, while unedited
  titles still follow the source.
* Caption files are recognised by a conservative VTT/SRT fallback and are listed
  among course resources by name.
* Resources say whether they are saved, links, unavailable or failed, and report
  the saved file's extraction outcome.
* Submission files separate the upload from its extraction outcome and error,
  and the configured upload limits are available before encoding a file.
"""

from __future__ import annotations

import base64
import shutil

import pytest
from sqlalchemy import select

from app.models.course import Resource
from app.models.extraction import Extraction
from app.models.submission import SubmissionFile
from app.services.extraction.outcome import error_of, outcome_of
from app.services.imports.service import inventory_states
from app.services.providers.ocw.classify import kind_for
from app.services.providers.ocw.web import resource_from_json
from tests import test_assignment_chronology as chrono
from tests import test_submissions as subs
from tests.fake_ocw import SLUG, resource

ctx = chrono.ctx
sub_ctx = subs.ctx


# ---------------------------------------------------------------- classification


def parsed(title: str, filename: str, mime: str | None, lrts: list[str], **extra):
    data = {
        "uid": "u-1",
        "title": title,
        "file": f"/courses/test/{filename}",
        "file_type": mime,
        "learning_resource_types": lrts,
        **extra,
    }
    return resource_from_json(
        data, "https://ocw.mit.edu/x", "res", course_license=None, lrt_hint=None
    )


@pytest.mark.parametrize("mime", [None, "", "text/plain", "application/octet-stream", "text/vtt"])
@pytest.mark.parametrize("filename", ["lecture2.vtt", "LECTURE2.SRT"])
def test_caption_files_are_captions_despite_inherited_lecture_tags(mime, filename):
    # QA-10: a "Lecture 2" file tagged Lecture Notes became notes without its MIME.
    res = parsed("Lecture 2", filename, mime, ["Lecture Notes"], resourcetype="Document")
    assert (res.kind, res.category) == ("captions", "captions")


@pytest.mark.parametrize(
    ("title", "filename", "mime", "resourcetype", "kind"),
    [
        ("Lecture 2", "lecture2.pdf", None, "Document", "document"),
        ("Lecture 2", "lecture2.vtt", "application/pdf", "Document", "document"),
        ("Lecture 2", "lecture2.vtt", None, "Video", "video"),
        ("Lecture 2", "lecture2.srt.pdf", None, None, "other"),
        ("Lecture 2 notes", "notes.txt", "text/plain", None, "other"),
        ("Lecture 2 Transcript", "lecture2.pdf", "application/pdf", "Document", "transcript"),
    ],
)
def test_caption_fallback_never_overrides_specific_metadata(
    title, filename, mime, resourcetype, kind
):
    assert kind_for(resourcetype, mime, title, filename) == kind


def test_transcripts_and_notes_stay_separate():
    transcript = parsed("Lecture 2 Transcript", "l2.pdf", "application/pdf", ["Lecture Notes"])
    notes = parsed("Lecture 2", "l2.pdf", "application/pdf", ["Lecture Notes"])
    assert (transcript.kind, transcript.category) == ("transcript", "transcript")
    assert (notes.kind, notes.category) == ("document", "lecture_notes")


# ---------------------------------------------------------------- refresh


def expire_metadata_cache(ctx) -> None:
    """Fetched metadata is cached for 24 hours; a later refresh sees the source anew."""
    shutil.rmtree(ctx.service.discovery.cache.root, ignore_errors=True)


def test_refresh_keeps_user_titles_and_follows_unedited_source_titles(ctx):
    course_id = ctx.import_course()
    before = ctx.by_title()
    ps1 = before["Problem Set 1"]
    renamed = ctx.client.patch(
        f"/api/assignments/{ps1.id}", json={"title": "PS1: Foundations (my notes)"}
    )
    assert renamed.status_code == 200
    # The source renames both problem files.
    ctx.fake.resources["ps1"]["title"] = "Problem Set One"
    ctx.fake.resources["exam1"]["title"] = "Midterm Exam"
    expire_metadata_cache(ctx)

    ctx.refresh()

    after = {a.id: a for a in ctx.by_title().values()}
    assert after[ps1.id].title == "PS1: Foundations (my notes)"  # the user's edit stays
    assert after[before["Exam 1"].id].title == "Midterm Exam"  # unedited: follows source
    for old in before.values():
        new = after[old.id]
        assert (new.problem_resource_id, new.solution_resource_id, new.pairing_source) == (
            old.problem_resource_id,
            old.solution_resource_id,
            old.pairing_source,
        )
        assert new.syllabus_item_id == old.syllabus_item_id
    with ctx.factory() as s:
        problem = s.get(Resource, ps1.problem_resource_id)
        assert problem.title == "Problem Set One"  # resource metadata does follow the source
        assert problem.assignment_id == ps1.id
    # A second refresh with no source change keeps everything as it is.
    ctx.refresh()
    assert ctx.by_title()["PS1: Foundations (my notes)"].id == ps1.id
    assert ctx.course_order(course_id) == ["PS1: Foundations (my notes)", "Midterm Exam"]


def test_refresh_lists_caption_files_by_name_as_captions(ctx):
    course_id = ctx.import_course()
    ctx.fake.resources["lecture-1-captions"] = resource(
        "r-c1",
        "Lecture 1",
        "lecture1.vtt",
        ["Lecture Notes"],
        "p-ln",
        file_type=None,
    )
    ctx.fake.files[f"/courses/{SLUG}/{'a' * 32}_lecture1.vtt"] = b"WEBVTT\n\n"
    expire_metadata_cache(ctx)
    ctx.refresh()
    rows = ctx.client.get(f"/api/courses/{course_id}/resources").json()["resources"]
    by_title = {}
    for row in rows:
        by_title.setdefault(row["title"], []).append(row)
    caption = by_title["Lecture 1"][0]
    assert (caption["kind"], caption["category"]) == ("captions", "captions")
    assert by_title["Lecture 1 Notes"][0]["category"] == "lecture_notes"
    captions_only = ctx.client.get(
        f"/api/courses/{course_id}/resources", params={"category": "captions"}
    ).json()["resources"]
    assert [r["title"] for r in captions_only] == ["Lecture 1"]


# ---------------------------------------------------------------- resource states


def test_resources_report_saved_link_unavailable_and_failed_states(ctx):
    course_id = ctx.import_course()
    rows = ctx.client.get(f"/api/courses/{course_id}/resources").json()["resources"]
    state = {r["title"]: r["state"] for r in rows}
    assert state["Problem Set 1"] == "saved"
    assert state["Missing File"] == "unavailable"
    assert state["Lecture 1 Video"] == "link_only"
    assert state["Huge Reading"] == "link_only"
    missing = next(r for r in rows if r["title"] == "Missing File")
    assert missing["download_error"] and missing["file_id"] is None
    assert missing["extraction_status"] is None and missing["extraction_outcome"] is None

    with ctx.factory() as s, s.begin():
        gone = s.scalars(select(Resource).where(Resource.provider_uid == "gone")).one()
        gone.download_status, gone.download_error = "failed", "HTTP 500 from the source"
    rows = ctx.client.get(f"/api/courses/{course_id}/resources").json()["resources"]
    failed = next(r for r in rows if r["title"] == "Missing File")
    assert (failed["state"], failed["download_error"]) == ("failed", "HTTP 500 from the source")

    # The inventory counts and the per-row states agree.
    run_id = ctx.client.get(f"/api/courses/{course_id}").json()["last_import"]["id"]
    inventory = ctx.client.get(f"/api/imports/{run_id}/inventory").json()
    counted: dict[str, int] = {}
    for row in inventory["resources"]:
        if not row["removed_upstream"]:
            counted[row["state"]] = counted.get(row["state"], 0) + 1
    with ctx.factory() as s:
        states = inventory_states(list(s.scalars(select(Resource))))
    assert counted == {k: v for k, v in states.items() if v and k in counted}
    assert sum(counted.values()) == states["total"]


def test_saved_resources_report_their_extraction_outcome(ctx):
    course_id = ctx.import_course()
    with ctx.factory() as s, s.begin():
        ps1 = s.scalars(select(Resource).where(Resource.provider_uid == "ps1")).one()
        lec = s.scalars(select(Resource).where(Resource.provider_uid == "lec1")).one()
        s.add(
            Extraction(
                file_id=ps1.file_id,
                parser="pdf-native",
                parser_version="1",
                method="native",
                status="failed",
                fingerprint="test-failed",
                warnings=[{"code": "malformed", "message": "The PDF structure is damaged."}],
            )
        )
        s.add(
            Extraction(
                file_id=lec.file_id,
                parser="pdf-native",
                parser_version="1",
                method="native",
                status="succeeded",
                fingerprint="test-ok",
                char_count=12,
            )
        )
    rows = {
        r["title"]: r
        for r in ctx.client.get(f"/api/courses/{course_id}/resources").json()["resources"]
    }
    assert rows["Problem Set 1"]["extraction_outcome"] == "failed"
    assert rows["Problem Set 1"]["extraction_error"] == {
        "code": "malformed",
        "message": "The PDF structure is damaged.",
    }
    assert rows["Lecture 1 Notes"]["extraction_outcome"] == "processed"
    assert rows["Lecture 1 Notes"]["extraction_error"] is None
    assert rows["Exam 1"]["state"] == "saved" and rows["Exam 1"]["extraction_status"] is None


# ---------------------------------------------------------------- extraction outcome


@pytest.mark.parametrize(
    ("status", "outcome", "has_error"),
    [
        ("pending", "pending", False),
        ("succeeded", "processed", False),
        ("partial", "partial", False),
        ("needs_ocr", "no_text", True),
        ("empty", "no_text", True),
        ("unsupported", "no_text", True),
        ("failed", "failed", True),
        ("interrupted", "failed", True),
        ("rejected", "failed", True),
        ("not_requested", "not_requested", False),
        ("something_new", "failed", True),  # never shown as a success
    ],
)
def test_extraction_outcomes(status, outcome, has_error):
    assert outcome_of(status) == outcome
    assert (error_of(status, None) is not None) is has_error


# ---------------------------------------------------------------- submissions


def test_upload_limits_are_published_and_enforced(sub_ctx):
    client = sub_ctx["client"]
    limits = client.get("/api/submissions/limits").json()
    assert limits["max_file_bytes"] == 64 * 1024
    assert limits["max_file_size_text"] == "64 KiB"
    assert limits["max_request_bytes"] >= (64 * 1024 + 2) // 3 * 4
    assert limits["max_files_per_submission"] > 0 and limits["encoding"] == "base64"

    draft = client.post(f"/api/assignments/{sub_ctx['assignment_id']}/submissions", json={})
    too_big = subs.upload(client, draft.json()["id"], "big.txt", b"x" * (64 * 1024 + 1))
    assert too_big.status_code == 413
    error = too_big.json()["error"]
    assert error["code"] == "too_large" and "64 KiB" in error["message"]
    assert error["details"] == {"max_file_bytes": 64 * 1024}
    exact = subs.upload(client, draft.json()["id"], "fits.txt", b"x" * (64 * 1024))
    assert exact.status_code == 201, exact.text


def test_failed_and_interrupted_extractions_are_reported_with_reasons(sub_ctx):
    client = sub_ctx["client"]
    draft = client.post(f"/api/assignments/{sub_ctx['assignment_id']}/submissions", json={})
    draft_id = draft.json()["id"]
    good = subs.upload(client, draft_id, "answer.txt", b"The answer is 42.\n").json()
    assert good["extraction_outcome"] == "processed"
    assert good["extraction_error"] is None and good["extraction_retryable"] is False

    with sub_ctx["factory"]() as s, s.begin():
        row = s.get(SubmissionFile, good["id"])
        row.extraction_status = "interrupted"
    listed = client.get(f"/api/assignments/{sub_ctx['assignment_id']}/submissions").json()
    interrupted = listed["submissions"][0]["files"][0]
    assert interrupted["extraction_status"] == "interrupted"
    assert interrupted["extraction_outcome"] == "failed"
    assert interrupted["extraction_error"]["code"] == "interrupted"
    assert interrupted["extraction_retryable"] is True
    text = client.get(f"/api/submission-files/{good['id']}/text").json()
    assert text["outcome"] == "failed" and text["error"]["code"] == "interrupted"

    retried = client.post(f"/api/submission-files/{good['id']}/extraction")
    assert retried.status_code == 200
    listed = client.get(f"/api/assignments/{sub_ctx['assignment_id']}/submissions").json()
    assert listed["submissions"][0]["files"][0]["extraction_outcome"] == "processed"


def test_an_unreadable_pdf_reports_failure_not_success(sub_ctx):
    client = sub_ctx["client"]
    draft = client.post(f"/api/assignments/{sub_ctx['assignment_id']}/submissions", json={})
    broken = b"%PDF-1.4\n" + b"\x00garbage" * 200
    added = client.post(
        f"/api/submissions/{draft.json()['id']}/files",
        json={"filename": "broken.pdf", "content_base64": base64.b64encode(broken).decode()},
    )
    assert added.status_code == 201, added.text
    row = added.json()
    assert row["extraction_status"] not in {"succeeded", "partial"}
    assert row["extraction_outcome"] in {"failed", "no_text"}
    assert row["extraction_error"]["message"]
