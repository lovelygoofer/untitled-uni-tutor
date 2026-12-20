"""The single in-process import worker (D3) and the process-wide service."""

from __future__ import annotations

import logging
import queue
import threading
from functools import lru_cache

from app.core.config import Settings
from app.services.imports.service import ImportService, mark_interrupted

logger = logging.getLogger(__name__)


class ImportWorker:
    """Runs import phases one at a time on a daemon thread."""

    def __init__(self, service: ImportService) -> None:
        self.service = service
        self._queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        service.submit = self.submit

    def submit(self, phase: str, run_id: str) -> None:
        self._ensure_started()
        self._queue.put((phase, run_id))

    def _ensure_started(self) -> None:
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(
                    target=self._loop, name="import-worker", daemon=True
                )
                self._thread.start()

    def _loop(self) -> None:
        while True:
            phase, run_id = self._queue.get()
            try:
                run_phase(self.service, phase, run_id)
            except Exception:  # noqa: BLE001 - keep the worker alive
                logger.exception("Import phase %s for %s crashed", phase, run_id)
            finally:
                self._queue.task_done()

    def join(self) -> None:
        self._queue.join()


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
    if phase == "metadata":
        service.run_metadata(run_id)
    elif phase == "download":
        service.run_downloads(run_id)


def run_inline(service: ImportService) -> None:
    """Run phases synchronously (tests)."""
    service.submit = lambda phase, run_id: run_phase(service, phase, run_id)


@lru_cache
def get_import_service() -> ImportService:
    from app.core.config import get_settings
    from app.db.session import get_session_factory
    from app.services.extraction.service import get_extraction_service
    from app.services.files import get_file_store
    from app.services.net.safe_http import FetcherConfig, SafeFetcher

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
        extract=lambda file_id: get_extraction_service().extract(file_id),
    )
    ImportWorker(service)
    return service
