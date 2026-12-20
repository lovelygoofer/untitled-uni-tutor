"""A small synthetic OpenCourseWare site served through ``httpx2.MockTransport``.

Everything here is invented for tests; no OCW content is copied. The site mimics the
shapes the importer relies on: the sitemap index, a course ``data.json``, the course
``sitemap.xml``, the ``/download/`` page and per-page / per-resource ``data.json``.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import httpx2

BASE = "https://ocw.mit.edu"
SLUG = "99-123-synthetic-systems-fall-2025"
OLD_SLUG = "99-123-synthetic-systems-spring-2019"
OTHER_SLUG = "99-123sc-synthetic-systems-self-paced-fall-2021"
UNRELATED_SLUG = "42-001-unrelated-topics-fall-2024"
COURSE_UID = "11111111-2222-3333-4444-555555555555"
OLD_UID = "66666666-2222-3333-4444-555555555555"
OTHER_UID = "77777777-2222-3333-4444-555555555555"
CC = "https://creativecommons.org/licenses/by-nc-sa/4.0/"

PDF_BYTES = b"%PDF-1.4\n% synthetic test document\n%%EOF\n"


def course_meta(slug: str, uid: str, number: str, term: str, year: str) -> dict[str, Any]:
    return {
        "site_uid": uid,
        "primary_course_number": number,
        "extra_course_numbers": "",
        "course_title": "Synthetic Systems",
        "course_description": "An invented course used by the test-suite.",
        "term": term,
        "year": year,
        "level": ["Undergraduate"],
        "instructors": "[{'first_name': 'Ada', 'last_name': 'Example', "
        "'title': 'Prof. Ada Example'}]",
        "learning_resource_types": "['Lecture Notes', 'Problem Sets', 'Exams']",
        "license": CC,
        "hide_download": False,
        "site_url_path": f"courses/{slug}",
    }


def page(uid: str, title: str, content: str = "", **extra: Any) -> dict[str, Any]:
    return {
        "uid": uid,
        "title": title,
        "ocw_type": "CourseSection",
        "description": f"About {title}.",
        "content": content,
        "license": CC,
        **extra,
    }


def resource(
    uid: str, title: str, filename: str | None, lrt: list[str], parent: str | None, **extra: Any
) -> dict[str, Any]:
    data: dict[str, Any] = {
        "uid": uid,
        "title": title,
        "resourcetype": "Document",
        "file_type": "application/pdf",
        "file_size": len(PDF_BYTES),
        "learning_resource_types": lrt,
        "license": CC,
        "ocw_type": "OCWFile",
        "description": f"{title} (synthetic).",
        "video_files": "{'archive_url': '', 'video_captions_file': ''}",
        "video_metadata": {"youtube_id": ""},
    }
    if filename:
        data["file"] = f"/courses/{SLUG}/{'a' * 32}_{filename}"
    if parent:
        data["parent_uid"] = parent
    data.update(extra)
    return data


@dataclass
class FakeOcw:
    """Routes requests to synthetic responses and records what was asked for."""

    pages: dict[str, dict[str, Any]] = field(default_factory=dict)
    resources: dict[str, dict[str, Any]] = field(default_factory=dict)
    files: dict[str, bytes] = field(default_factory=dict)
    overrides: dict[str, Callable[[httpx2.Request], httpx2.Response]] = field(default_factory=dict)
    robots: str = "User-agent: *\nAllow: /\n"
    requests: list[str] = field(default_factory=list)
    hide_download: bool = False

    def __post_init__(self) -> None:
        if not self.pages:
            self.pages = {
                "syllabus": page("p-syl", "Syllabus", "<p>Weekly problem sets.</p>"),
                "unit-1": page(
                    "p-u1",
                    "Unit 1: Foundations",
                    f'<p>« <a href="/courses/{SLUG}/pages/syllabus/">Previous</a> | Next »</p>'
                    f'<p>See <a href="/courses/{SLUG}/resources/ps1/">Problem set 1</a>.</p>'
                    "<script>alert('never run')</script>",
                ),
                "unit-1/exam-1": page("p-e1", "Exam 1"),
                "lecture-notes": page(
                    "p-ln",
                    "Lecture Notes",
                    f'<a href="/courses/{SLUG}/resources/lec1/">Lecture 1</a>',
                ),
            }
        if not self.resources:
            self.resources = {
                "ps1": resource("r-ps1", "Problem Set 1", "ps1.pdf", ["Problem Sets"], "p-u1"),
                "ps1sol": resource(
                    "r-ps1s",
                    "Problem Set 1 Solutions",
                    "ps1sol.pdf",
                    ["Problem Set Solutions"],
                    "p-u1",
                ),
                "exam1": resource("r-ex1", "Exam 1", "exam1.pdf", ["Exams"], "p-e1"),
                "exam1sol": resource(
                    "r-ex1s", "Exam 1 Solutions", "exam1sol.pdf", ["Exam Solutions"], "p-e1"
                ),
                "lec1": resource("r-l1", "Lecture 1 Notes", "lec1.pdf", ["Lecture Notes"], "p-ln"),
                "restricted": resource(
                    "r-rs",
                    "Guest Slides",
                    "guest.pdf",
                    ["Lecture Notes"],
                    "p-ln",
                    license="All Rights Reserved. Used with permission.",
                ),
                "mystery": resource(
                    "r-my", "Mystery Handout", "mystery.pdf", [], None, license="Some custom terms"
                ),
                "lecture-1-video": resource(
                    "r-v1",
                    "Lecture 1 Video",
                    None,
                    ["Lecture Videos"],
                    "p-ln",
                    resourcetype="Video",
                    file_type="video/mp4",
                    video_metadata={"youtube_id": "abc123XYZ"},
                ),
                "huge": resource(
                    "r-hg", "Huge Reading", "huge.pdf", ["Readings"], None, file_size=10**12
                ),
                "gone": resource("r-gn", "Missing File", "gone.pdf", ["Readings"], None),
            }
        for name, data in self.resources.items():
            if data.get("file") and name != "gone":
                self.files[data["file"]] = PDF_BYTES + name.encode()

    # -- helpers -------------------------------------------------------------------

    def counts(self) -> Counter[str]:
        return Counter(self.requests)

    def transport(self) -> httpx2.MockTransport:
        return httpx2.MockTransport(self.handle)

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        self.requests.append(url)
        assert request.headers["user-agent"].startswith("UntitledUniTutor/")
        assert "cookie" not in request.headers and "authorization" not in request.headers
        if url in self.overrides:
            return self.overrides[url](request)
        path = request.url.path
        if path == "/robots.txt":
            return httpx2.Response(200, text=self.robots)
        if path == "/sitemap.xml":
            locs = "".join(
                f"<sitemap><loc>{BASE}/courses/{s}/sitemap.xml</loc></sitemap>"
                for s in (SLUG, OLD_SLUG, OTHER_SLUG, UNRELATED_SLUG)
            )
            return httpx2.Response(
                200,
                text=f'<?xml version="1.0"?><sitemapindex xmlns="x">{locs}</sitemapindex>',
            )
        metas = {
            SLUG: course_meta(SLUG, COURSE_UID, "99.123", "Fall", "2025"),
            OLD_SLUG: course_meta(OLD_SLUG, OLD_UID, "99.123", "Spring", "2019"),
            OTHER_SLUG: course_meta(OTHER_SLUG, OTHER_UID, "99.123SC", "Fall", "2021"),
        }
        for slug, meta in metas.items():
            if path == f"/courses/{slug}/data.json":
                return httpx2.Response(200, json={**meta, "hide_download": self.hide_download})
        prefix = f"/courses/{SLUG}/"
        if path == prefix + "sitemap.xml":
            urls = [f"{BASE}{prefix}"]
            urls += [f"{BASE}{prefix}pages/{p}/" for p in self.pages]
            urls += [f"{BASE}{prefix}resources/{r}/" for r in self.resources]
            urls.append(f"{BASE}{prefix}download/")
            body = "".join(f"<url><loc>{u}</loc></url>" for u in urls)
            return httpx2.Response(200, text=f'<urlset xmlns="x">{body}</urlset>')
        if path == prefix + "download/":
            nav = "".join(
                f'<li><a href="{prefix}pages/{p}/">{d["title"]}</a></li>'
                for p, d in self.pages.items()
            )
            listing = (
                f'<h4>Exams</h4><div><a href="{prefix}resources/exam1/">Exam 1</a></div>'
                f'<h4>Readings</h4><div><a href="{prefix}resources/mystery/">M</a></div>'
            )
            return httpx2.Response(200, text=f"<nav><ul>{nav}</ul></nav><main>{listing}</main>")
        if path.startswith(prefix + "pages/") and path.endswith("/data.json"):
            key = path[len(prefix + "pages/") : -len("/data.json")]
            if key in self.pages:
                return httpx2.Response(200, json=self.pages[key])
        if path.startswith(prefix + "resources/") and path.endswith("/data.json"):
            key = path[len(prefix + "resources/") : -len("/data.json")]
            if key in self.resources:
                return httpx2.Response(200, json=self.resources[key])
        if path in self.files:
            return httpx2.Response(
                200,
                content=self.files[path],
                headers={"content-type": "application/pdf"},
            )
        return httpx2.Response(404, text="not found")


def json_response(data: Any) -> Callable[[httpx2.Request], httpx2.Response]:
    return lambda request: httpx2.Response(200, content=json.dumps(data).encode())
