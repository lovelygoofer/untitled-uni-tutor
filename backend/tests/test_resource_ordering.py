"""Regression tests for course sequence preservation (#57, QA-06)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import sessionmaker

from app.core.config import Settings, get_settings
from app.db.session import create_db_engine, get_db
from app.main import create_app
from app.models.course import Resource, SyllabusItem
from app.services.files import get_file_store
from app.services.files.store import FileStore
from app.services.imports.service import ImportService
from app.services.imports.worker import get_import_service, run_inline
from app.services.net.safe_http import FetcherConfig, SafeFetcher
from app.services.ordering import natural_title_key, sort_resources
from app.services.providers.base import ParsedPage, ParsedResource
from app.services.providers.ocw.web import (
    order_pages,
    order_resources,
    ordered_page_links,
    ordered_resource_links,
)
from tests.fake_ocw import BASE, COURSE_UID, SLUG, FakeOcw, page, resource

HEADERS = {
    "X-Requested-With": "untitled-uni-tutor",
    "Origin": "http://localhost:3000",
    "Content-Type": "application/json",
}


@dataclass
class _SyllabusStub:
    id: str
    provider_uid: str
    sequence_number: int | None


@dataclass
class _ResourceStub:
    uid: str
    title: str
    category: str = "lecture_notes"
    syllabus_item_id: str | None = None
    sequence_number: int | None = None
    sequence_source: str | None = None
    source_metadata: dict[str, Any] = field(default_factory=dict)


def _make_client(
    migrated_database_url: str, tmp_path: Path, fake: FakeOcw
) -> tuple[TestClient, sessionmaker, FakeOcw, Any]:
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
    client = TestClient(app, base_url="http://localhost:8000", headers=HEADERS)
    return client, factory, fake, engine


def _full_import(client: TestClient, *, full_scan: bool = True) -> tuple[str, str]:
    run = client.post(
        "/api/imports",
        json={
            "provider": "ocw",
            "source_url": f"{BASE}/courses/{SLUG}/",
            "provider_course_uid": COURSE_UID,
            "full_scan": full_scan,
        },
    ).json()
    assert run["status"] == "awaiting_selection"
    inventory = client.get(f"/api/imports/{run['id']}/inventory").json()
    chosen = [r["id"] for r in inventory["resources"] if r["proposed_action"] == "download"]
    done = client.post(f"/api/imports/{run['id']}/selection", json={"resource_ids": chosen}).json()
    assert done["status"] in {"completed", "completed_with_errors"}
    course_id = client.get("/api/courses").json()["courses"][0]["id"]
    return run["id"], course_id


# ------------------------------------------------------------ pure unit tests


def test_natural_title_key_orders_series_and_handles_edge_cases():
    titles = [
        "Lecture 100 - QA",
        "Lecture 19 - QA",
        "Lecture 2 - QA",
        "Lecture 10 - QA",
        "Lecture 1 - QA",
    ]
    assert sorted(titles, key=natural_title_key) == [
        "Lecture 1 - QA",
        "Lecture 2 - QA",
        "Lecture 10 - QA",
        "Lecture 19 - QA",
        "Lecture 100 - QA",
    ]

    # Prefix groupings stay intact; unrelated numbers are not globally ranked.
    mixed = [
        "Problem 2",
        "Lecture 10",
        "Exam 1",
        "Appendix 10",
        "Appendix 2",
        "Lecture 2",
    ]
    assert sorted(mixed, key=natural_title_key) == [
        "Appendix 2",
        "Appendix 10",
        "Exam 1",
        "Lecture 2",
        "Lecture 10",
        "Problem 2",
    ]

    # Unicode superscript digits must not crash natural_title_key.
    assert sorted(["Lecture 10: x²", "Lecture  2: CO₂"], key=natural_title_key) == [
        "Lecture  2: CO₂",
        "Lecture 10: x²",
    ]


def test_sort_resources_prefers_syllabus_and_verified_links_with_stable_ties():
    syllabus = [
        _SyllabusStub(id="s1", provider_uid="p1", sequence_number=1),
        _SyllabusStub(id="s2", provider_uid="p2", sequence_number=2),
    ]
    resources = [
        # Page 2 comes after page 1 even though "Lecture 1" < "Lecture 10".
        _ResourceStub(uid="p2-l1", title="Lecture 1", syllabus_item_id="s2"),
        # Deliberate nonnumeric source order on page 1 beats alphabetical and numeric title order.
        _ResourceStub(
            uid="p1-beta",
            title="Lecture 10: Special",
            syllabus_item_id="s1",
            sequence_number=1,
            sequence_source="page_links",
        ),
        _ResourceStub(
            uid="p1-alpha",
            title="Alpha Foundations",
            syllabus_item_id="s1",
            sequence_number=2,
            sequence_source="page_links",
        ),
        # Unsequenced items on page 1 natural-sort after verified links.
        _ResourceStub(uid="p1-l100", title="Lecture 100 - QA", syllabus_item_id="s1"),
        _ResourceStub(uid="p1-l19", title="Lecture 19 - QA", syllabus_item_id="s1"),
        _ResourceStub(uid="p1-l10", title="Lecture 10 - QA", syllabus_item_id="s1"),
        _ResourceStub(uid="p1-l02", title="Lecture 02 - QA", syllabus_item_id="s1"),
        _ResourceStub(uid="p1-l2", title="Lecture 2 - QA", syllabus_item_id="s1"),
        # Tied verified sequence numbers retain input order.
        _ResourceStub(
            uid="p1-tie-first",
            title="Zebra Tie",
            syllabus_item_id="s1",
            sequence_number=3,
            sequence_source="page_links",
        ),
        _ResourceStub(
            uid="p1-tie-second",
            title="Alpha Tie",
            syllabus_item_id="s1",
            sequence_number=3,
            sequence_source="page_links",
        ),
        # Unlinked items come after sequenced pages and still natural-sort.
        _ResourceStub(uid="u-10", title="Reading 10", syllabus_item_id=None),
        _ResourceStub(uid="u-2", title="Reading 2", syllabus_item_id=None),
    ]
    ordered = sort_resources(resources, syllabus)
    assert [r.uid for r in ordered] == [
        "p1-beta",
        "p1-alpha",
        "p1-tie-first",
        "p1-tie-second",
        "p1-l02",
        "p1-l2",
        "p1-l10",
        "p1-l19",
        "p1-l100",
        "p2-l1",
        "u-2",
        "u-10",
    ]


def test_sort_resources_uses_sequence_page_uid_fallback_when_unlinked():
    syllabus = [
        _SyllabusStub(id="s1", provider_uid="p1", sequence_number=1),
        _SyllabusStub(id="s2", provider_uid="p2", sequence_number=2),
    ]
    resources = [
        _ResourceStub(uid="r2", title="Lecture 1", syllabus_item_id="s2"),
        _ResourceStub(
            uid="r1",
            title="Zeta Intro",
            syllabus_item_id=None,
            sequence_number=1,
            sequence_source="page_links",
            source_metadata={"sequence_page_uid": "p1"},
        ),
    ]
    assert [r.uid for r in sort_resources(resources, syllabus)] == ["r1", "r2"]


# ------------------------------------------------------- OCW HTML link order


def test_ordered_links_respect_document_order_and_ignore_untrusted_markup():
    html = (
        f'<script><a href="/courses/{SLUG}/resources/evil/">Evil</a></script>'
        f'<style>a {{ background: url("/courses/{SLUG}/resources/bg/"); }}</style>'
        f'<p><a href="/courses/{SLUG}/resources/zeta/?dl=1#top">Zeta</a></p>'
        f'<p><a href="https://evil.example/courses/{SLUG}/resources/spoof/">Spoof</a></p>'
        f"<p><a href=\"javascript:void('/courses/{SLUG}/resources/js/')\">JS</a></p>"
        f'<p><a href="https://ocw.mit.edu/courses/{SLUG}/resources/alpha/">Alpha</a></p>'
        f'<p><a href="/courses/{SLUG}/resources/zeta/">Zeta duplicate</a></p>'
        f'<p><a href="/courses/{SLUG}/pages/unit-1/part-b/">Part B</a></p>'
        f'<p><a href="/courses/{SLUG}/pages/unit-1/part-a/">Part A</a></p>'
        f'<p><a href="/courses/{SLUG}/pages/unit-1/part-b/">Part B duplicate</a></p>'
    )
    assert ordered_resource_links(html, SLUG) == ["zeta", "alpha"]
    assert ordered_page_links(html, SLUG) == ["unit-1/part-b", "unit-1/part-a"]


def test_order_pages_places_linked_children_under_parent_without_cycles():
    pages = [
        ParsedPage(uid="p-syl", title="Syllabus", url="u", path="syllabus"),
        ParsedPage(uid="p-u1", title="Unit 1", url="u", path="unit-1"),
        ParsedPage(uid="p-a", title="Alpha", url="u", path="unit-1/alpha"),
        ParsedPage(uid="p-b", title="Beta", url="u", path="unit-1/beta"),
        ParsedPage(uid="p-ln", title="Lecture Notes", url="u", path="lecture-notes"),
        ParsedPage(uid="p-unlinked", title="Extra 2", url="u", path="extra-2"),
    ]
    links = {
        "p-syl": ["unit-1/alpha"],  # incidental link must not steal unit-1's child
        "p-u1": ["unit-1/beta", "unit-1/alpha"],  # deliberate nonnumeric order
        "p-b": ["unit-1"],  # cycle back to parent
    }
    order_pages(pages, ["syllabus", "unit-1", "lecture-notes"], links)
    ordered = sorted(pages, key=lambda p: p.sequence_number or 0)
    assert [(p.uid, p.sequence_source) for p in ordered] == [
        ("p-syl", "nav"),
        ("p-u1", "nav"),
        ("p-b", "page_links"),
        ("p-a", "page_links"),
        ("p-ln", "nav"),
        ("p-unlinked", "natural_sort"),
    ]


def test_order_resources_prefers_own_parent_page_and_keeps_unlinked_unset():
    pages = [
        ParsedPage(uid="p-syl", title="Syllabus", url="u", path="syllabus", sequence_number=1),
        ParsedPage(uid="p-ln", title="Lectures", url="u", path="lectures", sequence_number=2),
    ]
    resources = [
        ParsedResource(
            uid="lec10",
            title="Lecture 10",
            kind="document",
            category="lecture_notes",
            category_source="provider",
            original_url="u",
            source_file_url=None,
            parent_uid="p-ln",
        ),
        ParsedResource(
            uid="lec2",
            title="Lecture 2",
            kind="document",
            category="lecture_notes",
            category_source="provider",
            original_url="u",
            source_file_url=None,
            parent_uid="p-ln",
        ),
        ParsedResource(
            uid="orphan",
            title="Orphan Notes",
            kind="document",
            category="lecture_notes",
            category_source="provider",
            original_url="u",
            source_file_url=None,
            parent_uid=None,
        ),
        ParsedResource(
            uid="unlinked",
            title="Unlinked Notes",
            kind="document",
            category="lecture_notes",
            category_source="provider",
            original_url="u",
            source_file_url=None,
            parent_uid="p-ln",
        ),
    ]
    page_resource_order = {
        "p-syl": ["lec2", "orphan"],  # must not steal lec2 from p-ln; places orphan
        "p-ln": ["lec10", "lec2"],  # deliberate nonnumeric/reversed link order
    }
    order_resources(resources, pages, page_resource_order)
    by_uid = {r.uid: r for r in resources}
    assert (by_uid["lec10"].sequence_number, by_uid["lec10"].sequence_source) == (1, "page_links")
    assert by_uid["lec10"].metadata["sequence_page_uid"] == "p-ln"
    assert (by_uid["lec2"].sequence_number, by_uid["lec2"].sequence_source) == (2, "page_links")
    assert by_uid["lec2"].metadata["sequence_page_uid"] == "p-ln"
    assert (by_uid["orphan"].sequence_number, by_uid["orphan"].sequence_source) == (
        2,
        "page_links",
    )
    assert by_uid["orphan"].metadata["sequence_page_uid"] == "p-syl"
    assert by_uid["unlinked"].sequence_number is None
    assert by_uid["unlinked"].sequence_source is None


# ----------------------------------------------------------- end-to-end API


@pytest.fixture
def qa_setup(
    migrated_database_url: str, tmp_path: Path
) -> Iterator[tuple[TestClient, Any, FakeOcw]]:
    fake = FakeOcw()
    client, factory, fake, engine = _make_client(migrated_database_url, tmp_path, fake)
    with client:
        yield client, factory, fake
    engine.dispose()


def test_qa06_reproduction_248_lectures_order_naturally(qa_setup):
    client, factory, _fake = qa_setup
    _run_id, course_id = _full_import(client, full_scan=True)

    with factory() as session, session.begin():
        lec_page = session.scalars(
            select(SyllabusItem).where(
                SyllabusItem.course_id == course_id, SyllabusItem.provider_uid == "p-ln"
            )
        ).one()
        for n in range(1, 249):
            session.add(
                Resource(
                    course_id=course_id,
                    syllabus_item_id=lec_page.id,
                    provider_uid=f"qa-lec-{n}",
                    title=f"Lecture {n} - QA",
                    kind="document",
                    category="lecture_notes",
                    category_source="provider",
                    rights_class="restricted",
                    download_status="link_only",
                )
            )

    res = client.get(
        f"/api/courses/{course_id}/resources", params={"category": "lecture_notes"}
    ).json()["resources"]
    titles = [r["title"] for r in res]

    assert len(titles) == 250
    # Source-linked Lecture 1 Notes stays first; unlinked Lecture 1..248 follow naturally.
    assert titles[0] == "Lecture 1 Notes"
    assert res[0]["sequence_source"] == "page_links"
    assert titles[1] == "Guest Slides"
    assert titles[2:] == [f"Lecture {n} - QA" for n in range(1, 249)]
    assert (
        titles.index("Lecture 2 - QA")
        < titles.index("Lecture 10 - QA")
        < titles.index("Lecture 19 - QA")
        < titles.index("Lecture 100 - QA")
    )

    # Repeated reads return identical order.
    second = client.get(
        f"/api/courses/{course_id}/resources", params={"category": "lecture_notes"}
    ).json()["resources"]
    assert [r["id"] for r in second] == [r["id"] for r in res]


def test_source_link_order_and_refresh_preserve_sequence_and_files(
    migrated_database_url: str, tmp_path: Path
):
    fake = FakeOcw(
        pages={
            "syllabus": page("p-syl", "Syllabus"),
            "unit-1": page(
                "p-u1",
                "Unit 1",
                f'<a href="/courses/{SLUG}/resources/u1-lec10/">Lecture 10 (Unit 1)</a>',
            ),
            "lecture-notes": page(
                "p-ln",
                "Lecture Notes",
                f'<a href="/courses/{SLUG}/resources/zeta/">Zeta Foundations</a>'
                f'<a href="/courses/{SLUG}/resources/alpha/">Alpha Core</a>'
                f'<a href="/courses/{SLUG}/resources/lec10/">Lecture 10 Notes</a>'
                f'<a href="/courses/{SLUG}/resources/lec2/">Lecture 2 Notes</a>',
            ),
        },
        resources={
            "u1-lec10": resource(
                "r-u1-10", "Lecture 10 (Unit 1)", "u1l10.pdf", ["Lecture Notes"], "p-u1"
            ),
            "zeta": resource("r-z", "Zeta Foundations", "zeta.pdf", ["Lecture Notes"], "p-ln"),
            "alpha": resource("r-a", "Alpha Core", "alpha.pdf", ["Lecture Notes"], "p-ln"),
            "lec10": resource("r-l10", "Lecture 10 Notes", "lec10.pdf", ["Lecture Notes"], "p-ln"),
            "lec2": resource("r-l2", "Lecture 2 Notes", "lec2.pdf", ["Lecture Notes"], "p-ln"),
        },
    )
    client, factory, fake, engine = _make_client(migrated_database_url, tmp_path, fake)
    try:
        with client:
            run_id, course_id = _full_import(client, full_scan=True)
            expected = [
                "Lecture 10 (Unit 1)",
                "Zeta Foundations",
                "Alpha Core",
                "Lecture 10 Notes",
                "Lecture 2 Notes",
            ]

            inventory = client.get(f"/api/imports/{run_id}/inventory").json()["resources"]
            assert [r["title"] for r in inventory] == expected

            before = client.get(
                f"/api/courses/{course_id}/resources", params={"category": "lecture_notes"}
            ).json()["resources"]
            assert [r["title"] for r in before] == expected
            assert all(r["sequence_source"] == "page_links" for r in before)
            before_files = {r["title"]: r["file_id"] for r in before}
            assert all(before_files.values())

            # Refreshing preserves both order and local file references.
            file_url = f"{BASE}{fake.resources['zeta']['file']}"
            assert fake.counts()[file_url] == 1

            refresh = client.post(f"/api/courses/{course_id}/refresh").json()
            assert refresh["kind"] == "refresh"
            assert refresh["status"] == "awaiting_selection"
            after_inv = client.get(f"/api/imports/{refresh['id']}/inventory").json()["resources"]
            client.post(
                f"/api/imports/{refresh['id']}/selection",
                json={"resource_ids": [r["id"] for r in after_inv]},
            )
            after = client.get(
                f"/api/courses/{course_id}/resources", params={"category": "lecture_notes"}
            ).json()["resources"]
            assert [r["title"] for r in after] == expected
            assert {r["title"]: r["file_id"] for r in after} == before_files
            assert all(r["download_status"] == "downloaded" for r in after)
            assert fake.counts()[file_url] == 1

            # User sequence overrides survive refresh too.
            with factory() as session, session.begin():
                lec2 = session.scalars(
                    select(Resource).where(
                        Resource.course_id == course_id, Resource.provider_uid == "lec2"
                    )
                ).one()
                lec2.sequence_number = 0
                lec2.sequence_source = "user"
            client.post(f"/api/courses/{course_id}/refresh")
            with_override = client.get(
                f"/api/courses/{course_id}/resources", params={"category": "lecture_notes"}
            ).json()["resources"]
            assert [r["title"] for r in with_override] == [
                "Lecture 10 (Unit 1)",
                "Lecture 2 Notes",
                "Zeta Foundations",
                "Alpha Core",
                "Lecture 10 Notes",
            ]
            assert with_override[1]["sequence_source"] == "user"
    finally:
        engine.dispose()
