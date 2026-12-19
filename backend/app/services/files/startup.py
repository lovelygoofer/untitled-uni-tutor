"""Storage recovery at application startup (docs/specs/file-ingestion.md section 4.2)."""

import logging

from app.core.config import Settings
from app.services.files.store import DEFAULT_GC_MIN_AGE, build_file_store
from app.services.files.types import GcReport

logger = logging.getLogger(__name__)


def collect_garbage_at_startup(settings: Settings) -> GcReport | None:
    """Run garbage collection with the normal grace period; never block startup.

    Items younger than ``DEFAULT_GC_MIN_AGE`` are kept, so a second app instance
    started by mistake cannot remove another one's in-progress work. Failures (for
    example a database that has not been migrated yet) are logged and ignored.
    """
    try:
        store, engine = build_file_store(settings)
    except Exception:
        logger.warning("Startup storage cleanup skipped.", exc_info=True)
        return None
    try:
        report = store.collect_garbage(min_age=DEFAULT_GC_MIN_AGE)
    except Exception:
        logger.warning("Startup storage cleanup failed; the app continues.", exc_info=True)
        return None
    finally:
        if engine is not None:
            engine.dispose()

    logger.info(
        "Startup storage cleanup: %d temp files, %d unreferenced files, %d orphan blobs removed.",
        report.temp_files_removed,
        report.unreferenced_files_removed,
        report.orphan_blobs_removed,
    )
    if report.missing_blobs or report.unexpected_entries:
        logger.warning(
            "Storage check found %d stored files with missing or damaged content and %d "
            "unexpected entries; nothing was deleted.",
            len(report.missing_blobs),
            len(report.unexpected_entries),
        )
    return report


def sweep_parse_workspaces_at_startup(settings: Settings) -> int:
    """Remove parser job folders left by a crash (spec section 8); never block startup."""
    from app.services.extraction.service import sweep_parse_workspaces

    try:
        removed = sweep_parse_workspaces(settings)
    except Exception:
        logger.warning("Startup parser-workspace sweep failed; the app continues.", exc_info=True)
        return 0
    if removed:
        logger.info("Startup sweep removed %d leftover parser workspaces.", removed)
    return removed
