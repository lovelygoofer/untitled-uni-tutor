"""The Syllabus tab shows the source's syllabus page, not course metadata (#80).

Synthetic OCW content only. The course metadata and the syllabus deliberately say
different things, so mixing them up is detectable.
"""

from __future__ import annotations

import shutil
from types import SimpleNamespace

import pytest

from app.schemas.courses import official_syllabus
from app.services.providers.ocw.classify import html_to_blocks
from tests.fake_ocw import BASE, SLUG, FakeOcw, page
from tests.test_course_api import api, import_course  # noqa: F401  (fixtures)

SYLLABUS_HTML = (
    f'<p>« [Previous] | <a href="/courses/{SLUG}/pages/unit-1/">Next</a> »</p>'
    '<h3 id="meetings">Meeting Times</h3>'
    "<p>Lectures: 2 sessions / week, 1.5 hours / session</p>"
    "<h3>Prerequisites</h3>"
    "<ul><li><em>Invented Algebra</em>: comfort with symbols.</li>"
    "<li>Patience.</li></ul>"
    "<h3>Grading</h3>"
    "<p><table><thead><tr><th>Activity</th><th>Share</th></p></tr>"
    "<p></thead><tr><td>Problem sets</td><td>60%</td></p></tr>"
    "<tr><td><p>Final project</p></td><td>40%</td></tr></table>"
    "<h4>Late work</h4><p>Ask before the due date.</p>"
    "<script>alert('never run')</script>"
)


def section_pages() -> dict:
    return {
        "unit-1": page("p-u1", "Unit 1: Foundations", "<p>Read chapter one.</p>"),
        "calendar": page("p-cal", "Calendar", "<table><tr><td>Week 1</td></tr></table>"),
    }


@pytest.fixture
def fake() -> FakeOcw:
    pages = {"syllabus": page("p-syl", "Syllabus", SYLLABUS_HTML), **section_pages()}
    return FakeOcw(pages=pages)


def imported(api) -> dict:  # noqa: F811
    run = import_course(api)
    done = api.post(f"/api/imports/{run['id']}/selection", json={"resource_ids": []}).json()
    assert done["status"] == "completed", done
    course_id = api.get("/api/courses").json()["courses"][0]["id"]
    return api.get(f"/api/courses/{course_id}").json()


def test_syllabus_is_the_source_page_in_order_and_specifications_are_separate(api, fake):  # noqa: F811
    course = imported(api)
    official = course["official_syllabus"]
    assert official["status"] == "available"
    assert official["title"] == "Syllabus"
    assert official["source_url"] == f"{BASE}/courses/{SLUG}/pages/syllabus/"
    assert [
        (b["kind"], b.get("level"), b.get("text") or b.get("cells")) for b in official["blocks"]
    ] == [
        ("heading", 3, "Meeting Times"),
        ("paragraph", None, "Lectures: 2 sessions / week, 1.5 hours / session"),
        ("heading", 3, "Prerequisites"),
        ("list_item", None, "Invented Algebra: comfort with symbols."),
        ("list_item", None, "Patience."),
        ("heading", 3, "Grading"),
        ("table_row", None, ["Activity", "Share"]),
        ("table_row", None, ["Problem sets", "60%"]),
        ("table_row", None, ["Final project", "40%"]),
        ("heading", 4, "Late work"),
        ("paragraph", None, "Ask before the due date."),
    ]
    assert official["blocks"][6]["header"] is True
    text = repr(official)
    # Neither navigation, scripts nor course metadata stand in for the syllabus.
    assert "Previous" not in text and "alert" not in text
    assert "An invented course used by the test-suite." not in text
    assert "Ada Example" not in text and "Undergraduate" not in text

    specs = course["specifications"]
    assert specs["course_number"] == "99.123"
    assert (specs["term"], specs["year"], specs["level"]) == ("Fall", "2025", "Undergraduate")
    assert specs["learning_resource_types"] == ["Lecture Notes", "Problem Sets", "Exams"]
    assert specs["original_url"] == f"{BASE}/courses/{SLUG}/"
    assert "Meeting Times" not in repr(specs)

    # The course pages stay available for progress, separately from the source text.
    assert [i["title"] for i in course["syllabus"]] == [
        "Syllabus",
        "Unit 1: Foundations",
        "Calendar",
    ]


def test_progress_and_planning_survive_a_refresh_that_changes_the_syllabus(api, fake, tmp_path):  # noqa: F811
    course = imported(api)
    item = course["official_syllabus"]["item_id"]
    patched = api.patch(
        f"/api/syllabus-items/{item}",
        json={"completion_status": "completed", "personal_scheduled_date": "2026-01-15"},
    )
    assert patched.status_code == 200, patched.text

    fake.pages["syllabus"] = page("p-syl", "Syllabus", "<h3>Revised</h3><p>New policy.</p>")
    shutil.rmtree(tmp_path / "cache" / "ocw")  # page metadata is cached for a day
    refresh = api.post(f"/api/courses/{course['id']}/refresh").json()
    done = api.post(f"/api/imports/{refresh['id']}/selection", json={"resource_ids": []}).json()
    assert done["status"] == "completed", done

    again = api.get(f"/api/courses/{course['id']}").json()
    official = again["official_syllabus"]
    assert official["item_id"] == item
    assert [b["text"] for b in official["blocks"]] == ["Revised", "New policy."]
    row = next(i for i in again["syllabus"] if i["id"] == item)
    assert row["completion_status"] == "completed"
    assert row["personal_scheduled_date"] == "2026-01-15"


class TestMissingSyllabus:
    @pytest.fixture
    def fake(self) -> FakeOcw:
        return FakeOcw(pages=section_pages())

    def test_missing_syllabus_is_explained_with_the_source_link(self, api, fake):  # noqa: F811
        course = imported(api)
        official = course["official_syllabus"]
        assert official == {
            "status": "unavailable",
            "reason": "The imported course has no syllabus page.",
            "item_id": None,
            "title": None,
            "source_url": f"{BASE}/courses/{SLUG}/",
            "blocks": None,
            "text": None,
        }
        # Specifications and the other pages are still there, but not as a syllabus.
        assert course["specifications"]["course_number"] == "99.123"
        assert {i["title"] for i in course["syllabus"]} == {"Unit 1: Foundations", "Calendar"}


def item(title, *, path=None, item_type="section", parent=None, removed=False, meta=None):
    return SimpleNamespace(
        id=title,
        title=title,
        item_type=item_type,
        parent_id=parent,
        removed_upstream=removed,
        source_url=f"https://ocw.mit.edu/x/pages/{path or title}/",
        source_metadata={"path": path, **(meta or {})},
    )


COURSE = SimpleNamespace(original_url="https://ocw.mit.edu/x/")


def test_the_syllabus_page_is_found_by_path_then_title_then_type():
    pages = [
        item("Course Syllabus Notes", item_type="syllabus", meta={"body_text": "c"}),
        item(
            "Syllabus", path="information/syllabus", item_type="syllabus", meta={"body_text": "b"}
        ),
        item("Course Info", path="syllabus", meta={"body_text": "a"}),
    ]
    assert official_syllabus(COURSE, pages)["item_id"] == "Course Info"
    assert official_syllabus(COURSE, pages[:2])["item_id"] == "Syllabus"
    assert official_syllabus(COURSE, pages[:1])["item_id"] == "Course Syllabus Notes"
    child = item("Syllabus for unit 2", item_type="syllabus", parent="p", meta={"body_text": "x"})
    assert official_syllabus(COURSE, [child])["status"] == "unavailable"
    gone = item("Syllabus", path="syllabus", removed=True, meta={"body_text": "x"})
    assert official_syllabus(COURSE, [gone])["status"] == "unavailable"


def test_older_imports_fall_back_to_text_and_an_empty_page_is_unavailable():
    legacy = official_syllabus(COURSE, [item("Syllabus", path="syllabus", meta={"body_text": "T"})])
    assert (legacy["status"], legacy["blocks"], legacy["text"]) == ("available", None, "T")
    empty = official_syllabus(COURSE, [item("Syllabus", path="syllabus")])
    assert empty["status"] == "unavailable"
    assert empty["reason"] == "The syllabus page on the source has no text."
    assert empty["source_url"] == "https://ocw.mit.edu/x/pages/syllabus/"


def test_blocks_keep_only_text():
    assert html_to_blocks(None) is None
    assert html_to_blocks("<p>  </p><script>x()</script>") is None
    blocks = html_to_blocks(
        '<h2>A <a href="javascript:alert(1)">link</a></h2><p onclick="x()">B</p>'
    )
    assert blocks == [
        {"kind": "heading", "level": 2, "text": "A link"},
        {"kind": "paragraph", "text": "B"},
    ]
    capped = html_to_blocks("<p>xxxxxxxxxx</p>" * 10, limit=35)
    assert len(capped) == 3
