"""Refresh reports account for every inventory row once (issue #56, QA-04).

Scenario from the student QA report, on the synthetic 99.123 fixture: a full-scan
import with all six eligible downloads (one of them, "Missing File", is a 404),
a retry of the 404, then a refresh. The course always has ten resources: five
saved files, four links and one unavailable file.
"""

from __future__ import annotations

import httpx2
from sqlalchemy import select

from app.models.stored_file import FileReference
from app.services.imports.service import ImportService, proposed_action
from tests import test_ocw_importer as base
from tests.fake_ocw import COURSE_UID, PDF_BYTES, FakeOcw

# Reuse the importer test-suite's fixtures and helpers.
engine = base.engine
factory = base.factory
fake = base.fake
sleeps = base.sleeps
build_service = base.build_service
resources_by_name = base.resources_by_name
COURSE_URL = base.COURSE_URL

PARTITION = (
    "downloaded",
    "already_downloaded",
    "skipped",
    "remaining",
    "link_only",
    "unavailable",
    "failed",
)


def start(service: ImportService, *, full_scan: bool = True):
    run = service.start(source_url=COURSE_URL, provider_course_uid=COURSE_UID, full_scan=full_scan)
    return service.get_run(run.id)


def eligible(service: ImportService, factory) -> list[str]:
    limit = service.settings.course_resource_max_bytes
    return [
        r.id
        for r in resources_by_name(factory).values()
        if proposed_action(r, course_hides=False, max_bytes=limit).action == "download"
    ]


def assert_partition(downloads: dict[str, int], total: int = 10) -> None:
    """Every row is counted exactly once."""
    assert downloads["total"] == total
    assert sum(downloads[k] for k in PARTITION) == total, downloads


def gone_file_path(fake: FakeOcw) -> str:
    return fake.resources["gone"]["file"]


def imported_with_a_404(fake, factory, tmp_path, sleeps, **settings):
    """The first import and the retry of its 404, as in the QA report."""
    service = build_service(fake, factory, tmp_path, sleeps, **settings)
    run = start(service)
    ids = eligible(service, factory)
    assert len(ids) == 6
    run = service.select(run.id, ids)
    assert run.status == "completed_with_errors"
    d = run.report["downloads"]
    assert (d["downloaded"], d["link_only"], d["unavailable"]) == (5, 4, 1)
    assert_partition(d)
    run = service.retry(run.id)
    assert run.status == "completed_with_errors"
    assert run.report["this_run"]["unavailable"] == 1
    assert_partition(run.report["downloads"])
    return service, run


def saved_file_ids(factory) -> dict[str, str]:
    return {uid: r.file_id for uid, r in resources_by_name(factory).items() if r.file_id}


# ---------------------------------------------------------------- acceptance 1 and 2


def test_refresh_without_selection_accounts_for_all_ten_rows(fake, factory, tmp_path, sleeps):
    service, _ = imported_with_a_404(fake, factory, tmp_path, sleeps)
    files_before = saved_file_ids(factory)
    assert len(files_before) == 5

    refresh = start(service)
    assert refresh.status == "awaiting_selection"
    inventory = refresh.report["inventory"]
    # Saved files are never proposed or described as links.
    assert inventory["proposed"] == {"download": 1, "link": 4, "downloaded": 5}
    assert inventory["states"] == {
        "saved": 5,
        "link_only": 4,
        "unavailable": 1,
        "failed": 0,
        "selected": 0,
        "not_selected": 0,
        "total": 10,
        "removed_upstream": 0,
    }
    [pending] = refresh.report["unresolved"]
    assert pending["title"] == "Missing File" and pending["status"] == "unavailable"
    gone = resources_by_name(factory)["gone"]
    reason = proposed_action(gone, course_hides=False, max_bytes=10**9).reason
    assert reason and "Unavailable at source" in reason and "try again" in reason

    # Leave Missing File unchecked and finish without downloading.
    final = service.select(refresh.id, [])
    d = final.report["downloads"]
    assert_partition(d)
    assert d == {
        "downloaded": 0,
        "already_downloaded": 5,
        "skipped": 0,
        "remaining": 0,
        "link_only": 4,
        "unavailable": 1,
        "failed": 0,
        "unsupported": 0,
        "total": 10,
        "removed_upstream": 0,
    }
    # This run attempted nothing; the 404 is an unresolved earlier outcome.
    assert final.report["this_run"]["attempted"] == 0
    assert final.report["this_run"]["unavailable"] == 0
    assert final.report["unresolved_earlier"] == {"failed": 0, "unavailable": 1}
    [row] = final.report["unresolved"]
    assert row["title"] == "Missing File" and row["since"] == "earlier"
    assert row["reason"]
    # It stays retryable instead of reading as a clean completion.
    assert final.status == "completed_with_errors"
    assert "earlier" in final.report["status_reason"]

    # Stored state agrees with the report, and no saved file was touched.
    res = resources_by_name(factory)
    assert res["gone"].download_status == "unavailable" and res["gone"].download_error
    assert saved_file_ids(factory) == files_before
    with factory() as s:
        assert len(list(s.scalars(select(FileReference)))) == 5


def test_previous_404_can_be_retried_after_a_refresh(fake, factory, tmp_path, sleeps):
    service, _ = imported_with_a_404(fake, factory, tmp_path, sleeps)
    refresh = start(service)
    final = service.select(refresh.id, [])
    assert final.status == "completed_with_errors"

    fake.files[gone_file_path(fake)] = PDF_BYTES + b"back"  # the file is back at the source
    retried = service.retry(final.id)
    assert retried.status == "completed"
    assert "status_reason" not in retried.report
    d = retried.report["downloads"]
    assert_partition(d)
    assert (d["downloaded"], d["already_downloaded"], d["unavailable"]) == (1, 5, 0)
    assert retried.report["this_run"] == {
        "attempted": 1,
        "downloaded": 1,
        "failed": 0,
        "unavailable": 0,
        "skipped": 0,
        "unsupported": 0,
        "not_started": 0,
    }
    assert retried.report["unresolved"] == []
    assert resources_by_name(factory)["gone"].download_status == "downloaded"


def test_selecting_the_previous_404_on_refresh_reports_it_as_this_run(
    fake, factory, tmp_path, sleeps
):
    service, _ = imported_with_a_404(fake, factory, tmp_path, sleeps)
    refresh = start(service)
    gone_id = resources_by_name(factory)["gone"].id
    final = service.select(refresh.id, [gone_id])
    d = final.report["downloads"]
    assert_partition(d)
    assert (d["already_downloaded"], d["unavailable"], d["downloaded"]) == (5, 1, 0)
    assert final.report["this_run"]["unavailable"] == 1
    assert final.report["unresolved_earlier"] == {"failed": 0, "unavailable": 0}
    assert final.report["unresolved"][0]["since"] == "this_run"
    assert "this run" in final.report["status_reason"]


# ---------------------------------------------------------------- acceptance 3


def test_partial_refresh_keeps_saved_files_and_unresolved_rows(fake, factory, tmp_path, sleeps):
    service, _ = imported_with_a_404(fake, factory, tmp_path, sleeps)
    files_before = saved_file_ids(factory)
    quick = start(service, full_scan=False)
    states = quick.report["inventory"]["states"]
    assert states["saved"] == 5 and states["unavailable"] == 1 and states["total"] == 10
    final = service.select(quick.id, [])
    assert_partition(final.report["downloads"])
    assert final.report["downloads"]["already_downloaded"] == 5
    assert final.report["downloads"]["unavailable"] == 1
    assert saved_file_ids(factory) == files_before


def test_deselection_counts_each_skipped_file_once(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    res = resources_by_name(factory)
    run = service.select(run.id, [res["ps1"].id, res["lec1"].id])
    d = run.report["downloads"]
    assert_partition(d)
    # Six eligible: two downloaded, four left unselected (the 404 never attempted).
    assert (d["downloaded"], d["skipped"], d["unavailable"]) == (2, 4, 0)
    assert run.status == "completed"

    # Refresh: the defaults reselect, then everything is deselected again.
    refresh = start(service)
    final = service.select(refresh.id, [])
    d = final.report["downloads"]
    assert_partition(d)
    assert (d["downloaded"], d["already_downloaded"], d["skipped"]) == (0, 2, 4)
    assert final.status == "completed"


def test_size_limit_skips_are_not_double_counted(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps, import_max_bytes_per_import=1)
    run = start(service)
    ids = eligible(service, factory)
    run = service.select(run.id, ids)
    d = run.report["downloads"]
    assert_partition(d)
    # The first file fits under the limit; the other five are skipped by it, once.
    assert run.report["this_run"]["downloaded"] == 1
    assert run.report["this_run"]["skipped"] == 5
    assert d["skipped"] == 5


def test_deselected_failure_stays_failed_and_retryable(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    res = resources_by_name(factory)
    url = res["ps1"].source_file_url
    fake.overrides[url] = lambda request: httpx2.Response(500)
    run = service.select(run.id, [res["ps1"].id])
    assert run.report["this_run"]["failed"] == 1
    assert_partition(run.report["downloads"])

    refresh = start(service)
    final = service.select(refresh.id, [])
    d = final.report["downloads"]
    assert_partition(d)
    assert d["failed"] == 1  # still visible, not folded into "skipped"
    assert final.report["unresolved_earlier"]["failed"] == 1
    assert resources_by_name(factory)["ps1"].download_status == "failed"
    assert final.status == "completed_with_errors"

    del fake.overrides[url]
    retried = service.retry(final.id)
    assert retried.report["this_run"]["downloaded"] == 1
    assert retried.report["downloads"]["failed"] == 0
    assert_partition(retried.report["downloads"])


def test_cancelled_run_counts_the_rest_as_remaining(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    ids = eligible(service, factory)
    res = resources_by_name(factory)
    first = sorted((r for r in res.values() if r.id in ids), key=lambda r: (r.category, r.title))[1]

    def cancel_now(request):
        service.cancel(run.id)
        del fake.overrides[first.source_file_url]
        fake.requests.pop()
        return fake.handle(request)

    fake.overrides[first.source_file_url] = cancel_now
    run = service.select(run.id, ids)
    assert run.status == "cancelled"
    d = run.report["downloads"]
    assert_partition(d)
    assert (d["downloaded"], d["remaining"], d["skipped"]) == (1, 5, 0)
    assert run.report["this_run"]["not_started"] == 5
