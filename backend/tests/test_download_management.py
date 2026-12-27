"""Persistent queue, streaming cancellation and observed estimates."""

from __future__ import annotations

import threading
import time

import httpx2
import pytest
from sqlalchemy import select

from app.models.course import ImportRun
from app.models.stored_file import StoredFile
from app.services.imports.estimate import DownloadEstimate
from app.services.imports.worker import ImportWorker
from tests.fake_ocw import BASE, OLD_SLUG, OLD_UID, OTHER_SLUG, OTHER_UID, PDF_BYTES
from tests.test_ocw_importer import (
    build_service,
    resources_by_name,
    start,
)
from tests.test_ocw_importer import engine as engine
from tests.test_ocw_importer import factory as factory
from tests.test_ocw_importer import fake as fake
from tests.test_ocw_importer import sleeps as sleeps


def queue(service, slug, uid):
    return service.start(source_url=f"{BASE}/courses/{slug}/", provider_course_uid=uid)


def test_queue_order_duplicate_removal_and_recovery(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    service.submit = lambda *_: None
    first = start(service)
    second = queue(service, OLD_SLUG, OLD_UID)
    third = queue(service, OTHER_SLUG, OTHER_UID)
    assert queue(service, OLD_SLUG, OLD_UID).id == second.id
    assert [
        r.id for r in sorted(service.list_runs(1), key=lambda r: r.progress["queue_order"])
    ] == [first.id, second.id, third.id]
    service.move(third.id, "up")
    assert service.claim_next() == ("metadata", first.id)
    assert service.cancel(second.id).status == "cancelled"
    assert service.cancel(second.id).status == "cancelled"
    assert service.mark_interrupted() == 1
    # A new backend instance can recover the waiting item, not the interrupted one.
    restarted = build_service(fake, factory, tmp_path, sleeps)
    assert restarted.get_run(first.id).status == "interrupted"
    assert restarted.claim_next() == ("metadata", third.id)
    restarted.release(third.id)
    assert restarted.claim_next() is None


def test_stream_cancel_preserves_saved_file_and_advances_queue(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    resources = resources_by_name(factory)
    first, second = sorted(
        (resources["lec1"], resources["ps1"]), key=lambda r: (r.category, r.title)
    )
    entered = threading.Event()
    release = threading.Event()

    def blocked(_request):
        def chunks():
            yield PDF_BYTES
            entered.set()
            assert release.wait(5)
            yield b"unfinished"

        return httpx2.Response(200, content=chunks())

    fake.overrides[second.source_file_url] = blocked
    worker = ImportWorker(service)
    try:
        service.select(run.id, [first.id, second.id])
        assert entered.wait(5)
        next_run = queue(service, OLD_SLUG, OLD_UID)
        assert next_run.status == "queued"
        assert service.cancel(run.id).status == "cancelling"
        assert service.cancel(run.id).status == "cancelling"
    finally:
        release.set()
        worker.join()
    assert service.get_run(run.id).status == "cancelled"
    with factory() as session:
        from app.models.course import Resource

        saved = session.get(Resource, first.id)
        partial = session.get(Resource, second.id)
        assert saved.file_id and saved.download_status == "downloaded"
        assert partial.file_id is None and partial.download_status == "selected"
        assert len(list(session.scalars(select(StoredFile)))) == 1
    assert not list((tmp_path / "storage" / "tmp").iterdir())
    assert service.get_run(next_run.id).status == "failed"  # synthetic old course has no sitemap


@pytest.mark.parametrize("end_state", ["failed", "awaiting_selection"])
def test_worker_advances_after_phase_completion(fake, factory, tmp_path, sleeps, end_state):
    service = build_service(fake, factory, tmp_path, sleeps)
    service.submit = lambda *_: None
    first = start(service)
    second = queue(service, OLD_SLUG, OLD_UID)
    third = queue(service, OTHER_SLUG, OTHER_UID)
    service.move(third.id, "up")
    order = []

    def finish(run_id):
        order.append(run_id)
        service._finish(run_id, end_state, None)

    service.run_metadata = finish
    worker = ImportWorker(service)
    worker.join()
    assert order == [first.id, third.id, second.id]


def test_eta_known_unknown_and_insufficient():
    estimate = DownloadEstimate([1000, 2000], 0)
    assert estimate.remaining(0) is None
    estimate.received = estimate.current = 500
    assert estimate.remaining(5) == 25
    estimate.received = estimate.current = 750
    assert estimate.remaining(6) == 18
    estimate.sizes = [1000, None]
    assert estimate.remaining(6) is None
    estimate.done = 1
    estimate.current = 0
    estimate.successful = 1
    estimate.successful_seconds = 7
    assert estimate.remaining(7) == 7


def test_stale_eta_is_hidden(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    service.submit = lambda *_: None
    run = start(service)
    with factory() as session, session.begin():
        row = session.get(ImportRun, run.id)
        row.status = "downloading"
        row.progress = {"eta_seconds": 12, "eta_updated_at": time.time() - 30}
    assert service.get_run(run.id).progress["eta_seconds"] is None


def test_cancel_during_processing_of_last_resource(fake, factory, tmp_path, sleeps):
    from app.services.providers.base import ImportCancelled

    service = build_service(fake, factory, tmp_path, sleeps)
    run = start(service)
    resource = resources_by_name(factory)["lec1"]

    def cancel_processing(_file_id):
        service.cancel(run.id)
        raise ImportCancelled()

    service.extract = cancel_processing
    final = service.select(run.id, [resource.id])
    assert final.status == "cancelled" and final.error is None
    assert final.report["downloads"]["downloaded"] == 1
    assert final.progress["done"] == 1
    assert resources_by_name(factory)["lec1"].file_id is not None


def test_cancel_during_metadata_transaction_rolls_back(fake, factory, tmp_path, sleeps):
    service = build_service(fake, factory, tmp_path, sleeps)
    original_check = service._check

    def check(run_id):
        if service.get_run(run_id).status == "parsing":
            service.cancel(run_id)
        original_check(run_id)

    service._check = check
    run = start(service)
    assert run.status == "cancelled" and run.error is None
    assert resources_by_name(factory) == {}
