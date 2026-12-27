"""The single in-process import worker (D3) and the process-wide service."""

from __future__ import annotations

import logging
import threading
from functools import lru_cache

from app.core.config import Settings
from app.services.imports.service import ImportService, mark_interrupted

logger = logging.getLogger(__name__)


class ImportWorker:
    """Runs import phases one at a time on a daemon thread."""

    def __init__(self, service: ImportService) -> None:
        self.service = service
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        service.submit = self.submit
        self._ensure_started()

    def submit(self, phase: str, run_id: str) -> None:
        # The committed database queue is authoritative; this is only a wake-up.
        self._ensure_started()

    def _ensure_started(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(
                    target=self._loop, name="import-worker", daemon=True
                )
                self._thread.start()

    def _loop(self) -> None:
        while True:
            with self._lock:
                try:
                    task = self.service.claim_next()
                except Exception:  # noqa: BLE001
                    logger.exception("Could not read the import queue.")
                    self._thread = None
                    return
                if task is None:
                    self._thread = None
                    return
            try:
                run_phase(self.service, *task)
            except Exception:  # noqa: BLE001 - e.g. failure recording the failure
                logger.exception("Unable to finish import phase %s", task[1])

    def join(self) -> None:
        with self._lock:
            thread = self._thread
        if thread is not None:
            thread.join()


def mark_interrupted_at_startup(settings: Settings) -> int:
    """Runs that were mid-flight when the app stopped become ``interrupted`` (§6.6)."""
    from sqlalchemy.orm import sessionmaker

    from app.db.session import create_db_engine

    try:
        engine = create_db_engine(settings.resolved_database_url)
    except Exception:  # noqa: BLE001
        logger.warning("Import recovery skipped.", exc_info=True)
        return 0
    try:
        return mark_interrupted(sessionmaker(bind=engine, expire_on_commit=False))
    except Exception:  # noqa: BLE001 - e.g. a database that is not migrated yet
        logger.warning("Import recovery failed; the app continues.", exc_info=True)
        return 0
    finally:
        engine.dispose()


def run_phase(service: ImportService, phase: str, run_id: str) -> None:
    try:
        if phase == "metadata":
            service.run_metadata(run_id)
        elif phase == "download":
            service.run_downloads(run_id)
    except Exception:  # noqa: BLE001 - keep the worker alive
        logger.exception("Import phase %s for %s crashed", phase, run_id)
        service._finish(run_id, "failed", "The import stopped unexpectedly. Retry to resume.")
    finally:
        service.release(run_id)


def run_inline(service: ImportService) -> None:
    """Run phases synchronously (tests)."""

    def submit(phase: str, run_id: str) -> None:
        task = service.claim_next(run_id)
        if task is not None:
            run_phase(service, *task)

    service.submit = submit


@lru_cache
def get_import_service() -> ImportService:
    from app.core.config import get_settings
    from app.db.session import get_session_factory
    from app.services.extraction.service import get_extraction_service
    from app.services.files import get_file_store
    from app.services.net.safe_http import FetcherConfig, SafeFetcher, check_cancellation

    settings = get_settings()
    fetcher = SafeFetcher(
        FetcherConfig(
            request_interval=settings.import_request_interval_seconds,
            timeout=settings.import_timeout_seconds,
            file_total_seconds=settings.import_file_total_seconds,
        )
    )
    service = ImportService(
        settings=settings,
        session_factory=get_session_factory(),
        file_store=get_file_store(),
        fetcher=fetcher,
        extract=lambda file_id: get_extraction_service().extract(
            file_id, cancel_check=check_cancellation
        ),
    )
    ImportWorker(service)
    return service
