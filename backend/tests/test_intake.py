"""Declared-versus-detected type checks (spec section 5, step 3; decision F10)."""

from datetime import UTC, datetime

import pytest

from app.services.files.intake import check_declared_type, extension_of
from app.services.files.types import StoredFileInfo


def info(kind: str, mime: str | None = None) -> StoredFileInfo:
    return StoredFileInfo(
        id="f1",
        sha256="0" * 64,
        size_bytes=1,
        detected_mime=mime,
        detected_kind=kind,
        storage_relpath="blobs/00/00/" + "0" * 64,
        created_at=datetime(2026, 1, 1, tzinfo=UTC),
    )


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("notes.PDF", ".pdf"),
        ("../../evil.docx", ".docx"),
        ("C:\\Users\\x\\report.Md", ".md"),
        ("no-extension", ""),
        (None, ""),
    ],
)
def test_extension_of(name, expected):
    assert extension_of(name) == expected


def test_matching_upload_is_accepted():
    decision = check_declared_type(
        info("pdf"), declared_name="a.pdf", declared_mime="application/pdf", purpose="upload"
    )
    assert (decision.accepted, decision.parse_allowed, decision.reason) == (True, True, None)


def test_mismatched_upload_is_refused():
    decision = check_declared_type(
        info("docx"), declared_name="a.pdf", declared_mime=None, purpose="upload"
    )
    assert (decision.accepted, decision.reason) == (False, "type_mismatch")


def test_mismatched_declared_mime_is_refused():
    decision = check_declared_type(
        info("pdf"), declared_name="a.pdf", declared_mime="text/html", purpose="upload"
    )
    assert decision.reason == "type_mismatch"


def test_html_uploads_are_refused_but_importer_html_is_fine():
    upload = check_declared_type(
        info("html"), declared_name="page.html", declared_mime="text/html", purpose="upload"
    )
    assert (upload.accepted, upload.reason) == (False, "html_upload_refused")
    imported = check_declared_type(
        info("html"), declared_name="page.html", declared_mime="text/html",
        purpose="course_resource",
    )  # fmt: skip
    assert (imported.accepted, imported.parse_allowed) == (True, True)


def test_course_resource_mismatch_is_kept_but_not_parsed():
    decision = check_declared_type(
        info("docx"), declared_name="slides.pdf", declared_mime=None, purpose="course_resource"
    )
    assert (decision.accepted, decision.parse_allowed, decision.reason) == (
        True,
        False,
        "type_mismatch",
    )


def test_unknown_content_is_refused_for_uploads():
    decision = check_declared_type(
        info("unknown"), declared_name="a.pdf", declared_mime=None, purpose="upload"
    )
    assert (decision.accepted, decision.reason) == (False, "unrecognized_format")


def test_text_family_names_are_interchangeable():
    for name in ("captions.txt", "solution.py", "notes.md"):
        for kind in ("text", "captions"):
            decision = check_declared_type(
                info(kind), declared_name=name, declared_mime=None, purpose="upload"
            )
            assert decision.accepted, (name, kind)
