"""Course import orchestration (docs/specs/ocw-importer.md §6).

Phase A (metadata) reads the course through the provider and applies everything in one
transaction, then the run waits for the user's selection (``awaiting_selection``).
Phase B downloads each selected resource on its own: new bytes go into the shared
FileStore, then a short transaction switches the resource to the new file and drops
the old reference. Downloaded documents are then handed to the extraction service.

Imports are idempotent: rows are keyed by ``(provider, provider_course_uid)`` and
``(course_id, provider_uid)``, a second import of the same edition updates the same
rows, and an already downloaded file is not fetched again.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings
from app.db.types import utc_now
from app.models.course import Assignment, Course, ImportRun, Resource, SyllabusItem
from app.models.submission import Submission
from app.services.files.store import FileStore
from app.services.files.types import FileOwnerRef
from app.services.imports.estimate import DownloadEstimate
from app.services.net.safe_http import FetchError, SafeFetcher, UrlPolicy, cancellation_scope
from app.services.providers.base import ImportCancelled, ParsedCourse, ProgressSink
from app.services.providers.ocw.classify import DEFAULT_SELECTED
from app.services.providers.ocw.discovery import CourseNotFound, OcwDiscovery, slug_from_url
from app.services.providers.ocw.web import OcwWebImporter

logger = logging.getLogger(__name__)

ACTIVE_STATUSES = {"queued", "pending", "acquiring", "parsing", "downloading"}
RESUMABLE_STATUSES = {"failed", "interrupted", "cancelled", "completed_with_errors"}
DOWNLOADABLE_RIGHTS = {"open_license", "provider_permitted"}
# Download outcomes that stay visible, with a retry path, until resolved.
UNRESOLVED_STATES = {"failed", "unavailable"}


class ImportError_(Exception):
    def __init__(self, message: str, *, code: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


@dataclass
class Proposal:
    action: str  # download / link / downloaded
    reason: str | None


def proposed_action(resource: Resource, *, course_hides: bool, max_bytes: int) -> Proposal:
    """What the importer proposes for a resource, with the reason shown to the user."""
    if resource.download_status == "downloaded" and resource.file_id:
        return Proposal("downloaded", None)
    if resource.removed_upstream:
        return Proposal("link", "No longer listed by the source; kept for reference.")
    if not resource.source_metadata.get("metadata_fetched", True):
        return Proposal("link", "Details were not fetched; kept as a link.")
    if course_hides or resource.source_metadata.get("hide_download"):
        return Proposal("link", "The course does not offer downloads.")
    if resource.rights_class == "restricted":
        return Proposal("link", "All rights reserved: kept as a link.")
    if resource.rights_class not in DOWNLOADABLE_RIGHTS:
        return Proposal("link", "Licence unknown: kept as a link.")
    if resource.kind == "video":
        return Proposal("link", "Videos stay as links.")
    if not resource.source_file_url:
        return Proposal("link", "No downloadable file.")
    host = (urlsplit(resource.source_file_url).hostname or "").lower()
    if host != "ocw.mit.edu":
        return Proposal("link", f"File is hosted on {host}; kept as a link.")
    if resource.expected_size_bytes and resource.expected_size_bytes > max_bytes:
        return Proposal("link", "Larger than the per-file download limit.")
    if resource.download_status in UNRESOLVED_STATES:
        return Proposal("download", _unresolved_reason(resource))
    return Proposal("download", None)


def _unresolved_reason(resource: Resource) -> str:
    what = "Unavailable at source" if resource.download_status == "unavailable" else "Failed"
    detail = f" ({resource.download_error})" if resource.download_error else ""
    return f"{what} on the last attempt{detail}; select it to try again."


def inventory_states(resources: list[Resource]) -> dict[str, int]:
    """Every current inventory row counted exactly once by its stored state.

    Rows removed upstream are reported separately and are not part of ``total``.
    """
    states = dict.fromkeys(
        ("saved", "link_only", "unavailable", "failed", "selected", "not_selected"), 0
    )
    removed = 0
    for r in resources:
        if r.removed_upstream:
            removed += 1
            continue
        states[_state_of(r)] += 1
    states["total"] = sum(states.values())
    states["removed_upstream"] = removed
    return states


def resource_state(r: Resource) -> str:
    """The one state a resource is in, as the inventory counts it (#49).

    ``saved`` (a local file exists), ``link_only`` (kept as a link on purpose),
    ``unavailable`` (the source has no file), ``failed`` (a download went wrong and
    can be retried), ``selected`` (waiting to download) or ``not_selected``.
    ``removed_upstream`` is reported alongside, never instead.
    """
    return _state_of(r)


def _state_of(r: Resource) -> str:
    status = r.download_status
    if r.file_id and status in {"downloaded", "downloading"}:
        return "saved"
    if status in UNRESOLVED_STATES:
        return status
    if status == "link_only":
        return "link_only"
    if status in {"selected", "downloading"}:
        return "selected"
    return "not_selected"  # discovered, skipped


def unresolved_rows(resources: list[Resource], attempted: set[str]) -> list[dict[str, Any]]:
    """Failed and unavailable resources, marked as from this run or from an earlier one."""
    return [
        {
            "resource_id": r.id,
            "title": r.title,
            "status": r.download_status,
            "reason": r.download_error,
            "url": r.original_url,
            "since": "this_run" if r.id in attempted else "earlier",
        }
        for r in resources
        if not r.removed_upstream and r.download_status in UNRESOLVED_STATES
    ]


def _hash(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


def _unreachable(exc: FetchError) -> ImportError_:
    if exc.code == "proxy_not_supported":
        return ImportError_(exc.message, code="proxy_not_supported", status_code=503)
    return ImportError_(
        f"OpenCourseWare could not be reached ({exc.code}).",
        code="provider_unavailable",
        status_code=502,
    )


class ImportService:
    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: sessionmaker[Session],
        file_store: FileStore,
        fetcher: SafeFetcher,
        extract: Callable[[str], Any] | None = None,
    ) -> None:
        self.settings = settings
        self.session_factory = session_factory
        self.file_store = file_store
        self.fetcher = fetcher
        self.discovery = OcwDiscovery(fetcher, settings.resolved_cache_dir)
        self.web = OcwWebImporter(self.discovery)
        self.extract = extract
        self._cancel: dict[str, threading.Event] = {}
        self._lock = threading.RLock()
        self.submit: Callable[[str, str], None] = lambda phase, run_id: None

    def _queued(self, session: Session) -> list[ImportRun]:
        return sorted(
            session.scalars(select(ImportRun).where(ImportRun.status == "queued")),
            key=lambda run: (run.progress.get("queue_order", 0), run.started_at, run.id),
        )

    def _enqueue(self, session: Session, run: ImportRun, phase: str) -> None:
        order = max((r.progress.get("queue_order", 0) for r in self._queued(session)), default=0)
        sizes: list[int | None] = []
        if phase == "download":
            session.flush()
            sizes = list(
                session.scalars(
                    select(Resource.expected_size_bytes).where(
                        Resource.course_id == run.course_id,
                        Resource.download_status == "selected",
                        Resource.removed_upstream.is_(False),
                    )
                )
            )
        run.status = "queued"
        run.progress = {
            "phase": "queued",
            "queue_phase": phase,
            "queue_order": order + 1,
            "full_scan": run.progress.get("full_scan", False),
            "title": run.progress.get("title"),
            "done": 0,
            "total": len(sizes),
            "known_bytes": sum(size or 0 for size in sizes),
            "unknown_sizes": sum(size is None for size in sizes),
        }

    def claim_next(self, run_id: str | None = None) -> tuple[str, str] | None:
        """Atomically claim the head of the persistent queue, never a stale task."""
        with self._lock:
            if self._cancel:
                return None  # one active phase, including cancellation cleanup
            with self.session_factory() as session, session.begin():
                queued = self._queued(session)
                if not queued or (run_id is not None and queued[0].id != run_id):
                    return None
                run = queued[0]
                phase = run.progress["queue_phase"]
                claimed_id = run.id
                run.status = "acquiring" if phase == "metadata" else "downloading"
                run.progress = {
                    **run.progress,
                    "phase": "metadata" if phase == "metadata" else "downloading",
                }
            self._cancel[claimed_id] = threading.Event()
            return phase, claimed_id

    def release(self, run_id: str) -> None:
        with self._lock:
            self._cancel.pop(run_id, None)

    def move(self, run_id: str, direction: str) -> ImportRun:
        with self._lock, self.session_factory() as session, session.begin():
            queued = self._queued(session)
            index = next((i for i, r in enumerate(queued) if r.id == run_id), None)
            if index is None:
                raise ImportError_(
                    "This import is no longer queued.", code="invalid_state", status_code=409
                )
            target = index + (-1 if direction == "up" else 1)
            if 0 <= target < len(queued):
                queued[index], queued[target] = queued[target], queued[index]
                for order, run in enumerate(queued, 1):
                    run.progress = {**run.progress, "queue_order": order}
        return self.get_run(run_id)

    def _is_cancelled(self, run_id: str) -> bool:
        event = self._cancel.get(run_id)
        return event is not None and event.is_set()

    def _check(self, run_id: str) -> None:
        if self._is_cancelled(run_id):
            raise ImportCancelled()

    def _present(self, run: ImportRun) -> ImportRun:
        # Only mutate detached ORM objects (never persist the presentation state).
        if run.status in ACTIVE_STATUSES | {"awaiting_selection"} and self._is_cancelled(run.id):
            run.status = "cancelling"
        progress = dict(run.progress)
        stamp = progress.get("eta_updated_at")
        if run.status != "downloading" or stamp is None or not 0 <= time.time() - stamp <= 10:
            progress["eta_seconds"] = None
        run.progress = progress
        return run

    def list_runs(self, limit: int) -> list[ImportRun]:
        with self.session_factory() as session:
            active = list(
                session.scalars(
                    select(ImportRun).where(
                        ImportRun.status.in_(ACTIVE_STATUSES | {"awaiting_selection"})
                    )
                )
            )
            recent = list(
                session.scalars(
                    select(ImportRun)
                    .where(ImportRun.status.not_in(ACTIVE_STATUSES | {"awaiting_selection"}))
                    .order_by(ImportRun.started_at.desc())
                    .limit(limit)
                )
            )
        active.sort(
            key=lambda run: (
                1 if run.status == "queued" else 2 if run.status == "awaiting_selection" else 0,
                run.progress.get("queue_order", 0) if run.status == "queued" else 0,
                run.started_at,
                run.id,
            )
        )
        results = [self._present(run) for run in active + recent]
        sample = next(
            (
                r.progress
                for r in recent
                if r.status == "completed"
                and r.progress.get("sample_bytes", 0) > 0
                and r.progress.get("sample_seconds", 0) >= 1
                and r.finished_at
                and (utc_now() - r.finished_at).total_seconds() < 86400
            ),
            None,
        )
        for run in results:
            if run.status == "queued" and run.progress.get("queue_phase") == "download" and sample:
                known = run.progress.get("known_bytes", 0)
                unknown = run.progress.get("unknown_sizes", 0)
                estimate = known * sample["sample_seconds"] / sample["sample_bytes"]
                estimate += unknown * sample["sample_seconds"] / sample["sample_count"]
                if estimate > 0:
                    run.progress = {**run.progress, "eta_seconds": max(1, round(estimate))}
        return results

    # ------------------------------------------------------------------ search

    def search(self, query: str) -> list[dict[str, Any]]:
        try:
            return [c.to_dict() for c in self.discovery.search(query)]
        except CourseNotFound as exc:
            raise ImportError_(exc.message, code="course_not_found", status_code=404) from exc
        except FetchError as exc:
            raise _unreachable(exc) from exc

    # ------------------------------------------------------------------ start

    def start(
        self,
        *,
        source_url: str,
        provider_course_uid: str,
        mode: str = "web",
        full_scan: bool = False,
    ) -> ImportRun:
        """Start (or join) an import of one confirmed edition."""
        if mode != "web":
            raise ImportError_(
                "Package mode needs the download consent screen and is not available yet.",
                code="mode_not_available",
            )
        slug = slug_from_url(source_url)
        if slug is None:
            raise ImportError_("Not an OpenCourseWare course URL.", code="invalid_source")
        try:
            candidate = self.discovery.resolve(source_url)
        except CourseNotFound as exc:
            raise ImportError_(exc.message, code="course_not_found", status_code=404) from exc
        except FetchError as exc:
            raise _unreachable(exc) from exc
        if candidate.provider_course_uid != provider_course_uid:
            raise ImportError_(
                "The edition at this URL is not the one you confirmed; search again.",
                code="edition_mismatch",
                status_code=409,
            )
        with self._lock, self.session_factory() as session, session.begin():
            active = session.scalars(
                select(ImportRun).where(
                    ImportRun.provider == "ocw",
                    ImportRun.provider_course_uid == provider_course_uid,
                    ImportRun.status.in_(ACTIVE_STATUSES | {"awaiting_selection"}),
                )
            ).first()
            if active is not None:
                return active
            course = session.scalars(
                select(Course).where(
                    Course.provider == "ocw", Course.provider_course_uid == provider_course_uid
                )
            ).first()
            run = ImportRun(
                course_id=course.id if course else None,
                provider="ocw",
                source_ref=candidate.source_url,
                provider_course_uid=provider_course_uid,
                mode=mode,
                kind="refresh" if course else "initial",
                status="pending",
                progress={"full_scan": full_scan, "title": candidate.title},
                report={},
            )
            self._enqueue(session, run, "metadata")
            session.add(run)
        self.submit("metadata", run.id)
        return run

    # ------------------------------------------------------------------ phase A

    def run_metadata(self, run_id: str) -> None:
        with self.session_factory() as session, session.begin():
            run = session.get(ImportRun, run_id)
            if run is None or run.status not in {"pending", "acquiring"}:
                return
            run.status = "acquiring"
            run.error = None
            full_scan = bool(run.progress.get("full_scan"))
            slug = slug_from_url(run.source_ref) or ""
        sink = ProgressSink(
            report=lambda phase, done, total: self._progress(run_id, phase, done, total),
            cancelled=lambda: self._is_cancelled(run_id),
        )
        try:
            with cancellation_scope(self._cancel[run_id]):
                parsed = self.web.acquire(slug, sink, full_scan=full_scan)
                self._check(run_id)
                self._set_status(run_id, "parsing")
                self._apply_metadata(run_id, parsed)
            if self._is_cancelled(run_id):
                self._finish(run_id, "cancelled", None)
        except ImportCancelled:
            self._finish(run_id, "cancelled", None)
        except (FetchError, CourseNotFound) as exc:
            message = getattr(exc, "message", str(exc))
            self._finish(run_id, "failed", f"{message}")
        except Exception as exc:  # noqa: BLE001 - recorded on the run for the user
            logger.exception("Import %s failed", run_id)
            self._finish(run_id, "failed", f"Unexpected error: {type(exc).__name__}")

    def _apply_metadata(self, run_id: str, parsed: ParsedCourse) -> None:
        max_bytes = self.settings.course_resource_max_bytes
        with self.session_factory() as session, session.begin():
            run = session.get(ImportRun, run_id)
            assert run is not None
            course = session.scalars(
                select(Course).where(
                    Course.provider == parsed.provider,
                    Course.provider_course_uid == parsed.provider_course_uid,
                )
            ).first()
            if course is None:
                course = Course(
                    provider=parsed.provider, provider_course_uid=parsed.provider_course_uid
                )
                session.add(course)
            course.course_number = parsed.course_number
            course.title = parsed.title
            course.term = parsed.term
            course.year = parsed.year
            course.level = parsed.level
            course.instructors = parsed.instructors
            course.description = parsed.description
            course.original_url = parsed.original_url
            course.license_url = parsed.license_url
            course.license_raw = parsed.license_raw
            course.attribution_text = parsed.attribution_text
            course.source_metadata = {
                **parsed.source_metadata,
                "hide_download": parsed.hide_download,
            }
            session.flush()
            run.course_id = course.id

            # Syllabus items.
            existing_items = {
                i.provider_uid: i
                for i in session.scalars(
                    select(SyllabusItem).where(SyllabusItem.course_id == course.id)
                )
            }
            items_by_uid: dict[str, SyllabusItem] = {}
            for page in parsed.pages:
                self._check(run_id)
                item = existing_items.get(page.uid)
                if item is None:
                    item = SyllabusItem(course_id=course.id, provider_uid=page.uid)
                    session.add(item)
                item.title = page.title
                item.item_type = page.item_type
                item.ocw_type = page.ocw_type
                item.description = page.description
                item.source_url = page.url
                item.removed_upstream = False
                if item.sequence_source != "user":
                    item.sequence_number = page.sequence_number
                    item.sequence_source = page.sequence_source
                item.source_metadata = {
                    "path": page.path,
                    "body_text": page.body_text,
                    "blocks": page.blocks,
                }
                item.source_hash = _hash([page.title, page.description, page.body_text])
                items_by_uid[page.uid] = item
            for uid, item in existing_items.items():
                self._check(run_id)
                if uid not in items_by_uid:
                    item.removed_upstream = True
            session.flush()
            for page in parsed.pages:
                self._check(run_id)
                parent = items_by_uid.get(page.parent_uid or "")
                items_by_uid[page.uid].parent_id = parent.id if parent else None

            # Resources.
            existing_res = {
                r.provider_uid: r
                for r in session.scalars(select(Resource).where(Resource.course_id == course.id))
            }
            # Imported assignment titles are copied from their problem resource. A title
            # that no longer matches that resource's previous title was edited by the
            # user, and a refresh must keep it (#49).
            previous_titles = {r.id: r.title for r in existing_res.values()}
            res_by_uid: dict[str, Resource] = {}
            counts: dict[str, int] = {"download": 0, "link": 0, "downloaded": 0}
            for pr in parsed.resources:
                self._check(run_id)
                res = existing_res.get(pr.uid)
                if res is None:
                    res = Resource(course_id=course.id, provider_uid=pr.uid)
                    session.add(res)
                elif not pr.metadata_fetched and res.source_metadata.get("metadata_fetched"):
                    # A quick scan must not erase details fetched by an earlier full scan.
                    if res.sequence_source != "user" and pr.sequence_number is not None:
                        res.sequence_number = pr.sequence_number
                        res.sequence_source = pr.sequence_source
                        if "sequence_page_uid" in pr.metadata:
                            res.source_metadata = {
                                **res.source_metadata,
                                "sequence_page_uid": pr.metadata["sequence_page_uid"],
                            }
                    res.removed_upstream = False
                    res.last_seen_run_id = run_id
                    res_by_uid[pr.uid] = res
                    continue
                res.title = pr.title
                res.kind = pr.kind
                if res.category_source != "user":
                    res.category = pr.category
                    res.category_source = pr.category_source
                if res.sequence_source != "user":
                    res.sequence_number = pr.sequence_number
                    res.sequence_source = pr.sequence_source
                res.learning_resource_types = pr.learning_resource_types
                res.original_url = pr.original_url
                res.source_file_url = pr.source_file_url
                res.external_urls = pr.external_urls
                res.expected_size_bytes = pr.expected_size_bytes
                res.expected_mime_type = pr.expected_mime_type
                res.rights_class = pr.rights_class
                res.rights_source = pr.rights_source
                res.license_name = pr.license_name
                res.license_url = pr.license_url
                res.license_raw = pr.license_raw
                res.attribution_text = pr.attribution_text
                res.source_metadata = {
                    **pr.metadata,
                    "description": pr.description,
                    "metadata_fetched": pr.metadata_fetched,
                    "hide_download": pr.hide_download,
                }
                res.source_hash = _hash([pr.title, pr.source_file_url, pr.expected_size_bytes])
                res.removed_upstream = False
                res.last_seen_run_id = run_id
                parent = items_by_uid.get(pr.parent_uid or "")
                res.syllabus_item_id = parent.id if parent else None
                res_by_uid[pr.uid] = res
            for uid, res in existing_res.items():
                self._check(run_id)
                if uid not in res_by_uid:
                    # Kept with its saved copy (#60), but no longer waiting to download.
                    res.removed_upstream = True
                    if res.download_status in {"selected", "downloading"}:
                        res.download_status = "downloaded" if res.file_id else "skipped"
            session.flush()

            for res in res_by_uid.values():
                self._check(run_id)
                proposal = proposed_action(
                    res, course_hides=parsed.hide_download, max_bytes=max_bytes
                )
                if res.download_status in {"downloaded", "downloading"} and res.file_id:
                    # A saved file stays saved (and is never counted as a link).
                    res.download_status = "downloaded"
                    counts["downloaded"] += 1
                    continue
                counts[proposal.action] = counts.get(proposal.action, 0) + 1
                if proposal.action == "link":
                    res.download_status = "link_only"
                    res.download_error = proposal.reason
                elif res.download_status in {"link_only", "discovered", "selected", "skipped"}:
                    res.download_status = (
                        "selected" if res.category in DEFAULT_SELECTED else "discovered"
                    )
                    res.download_error = None

            # Suggested assignments (never with invented deadlines).
            existing_asg = {
                a.provider_key: a
                for a in session.scalars(
                    select(Assignment).where(Assignment.course_id == course.id)
                )
            }
            for pa in parsed.assignments:
                self._check(run_id)
                problem = res_by_uid.get(pa.problem_uid)
                if problem is None:
                    continue
                asg = existing_asg.get(pa.provider_key)
                if asg is None:
                    asg = Assignment(course_id=course.id, provider_key=pa.provider_key)
                    session.add(asg)
                    asg.needs_review = True
                    asg.title = pa.title
                elif asg.title == previous_titles.get(asg.problem_resource_id or ""):
                    asg.title = pa.title  # still the source's title: follow the source
                asg.kind = pa.kind
                asg.sequence_number = pa.sequence_number
                if asg.pairing_source != "user":
                    solution = res_by_uid.get(pa.solution_uid or "")
                    asg.problem_resource_id = problem.id
                    asg.solution_resource_id = solution.id if solution else None
                    asg.pairing_source = pa.pairing_source
                parent = items_by_uid.get(pa.parent_uid or "")
                asg.syllabus_item_id = parent.id if parent else None
                session.flush()
                problem.assignment_id = asg.id
                solution = res_by_uid.get(pa.solution_uid or "")
                if solution is not None:
                    solution.assignment_id = asg.id

            # Suggestions the source no longer supports go away unless the user used them.
            current = {pa.provider_key for pa in parsed.assignments}
            for key, asg in existing_asg.items():
                self._check(run_id)
                if key in current or key.startswith("user:"):
                    continue
                touched = asg.completion_status != "not_started" or session.scalar(
                    select(func.count()).where(Submission.assignment_id == asg.id)
                )
                if touched:
                    asg.needs_review = True
                    continue
                for res in res_by_uid.values():
                    self._check(run_id)
                    if res.assignment_id == asg.id:
                        res.assignment_id = None
                session.delete(asg)

            run.status = "awaiting_selection"
            run.progress = {**run.progress, "phase": "awaiting_selection", "title": parsed.title}
            session.flush()
            all_res = list(session.scalars(select(Resource).where(Resource.course_id == course.id)))
            run.report = {
                "warnings": parsed.warnings,
                "inventory": {
                    "pages": len(parsed.pages),
                    "resources": len(parsed.resources),
                    "assignments": len(parsed.assignments),
                    "proposed": counts,
                    # Stored state of every row before this run's selection.
                    "states": inventory_states(all_res),
                },
                "unresolved": unresolved_rows(all_res, set()),
            }
            self._check(run_id)

    def _check_duplicate(self, session: Session, run: ImportRun) -> None:
        other = session.scalars(
            select(ImportRun).where(
                ImportRun.id != run.id,
                ImportRun.provider == run.provider,
                ImportRun.provider_course_uid == run.provider_course_uid,
                ImportRun.status.in_(ACTIVE_STATUSES | {"awaiting_selection"}),
            )
        ).first()
        if other is not None:
            raise ImportError_(
                "Another import for this course already exists.",
                code="import_running",
                status_code=409,
            )

    # ------------------------------------------------------------------ selection

    def select(self, run_id: str, resource_ids: list[str]) -> ImportRun:
        max_bytes = self.settings.course_resource_max_bytes
        with self._lock, self.session_factory() as session, session.begin():
            run = session.get(ImportRun, run_id)
            if run is None:
                raise ImportError_("Import not found.", code="not_found", status_code=404)
            if run.status not in {"awaiting_selection", "completed", "completed_with_errors"}:
                raise ImportError_(
                    f"The import is {run.status}; it cannot take a selection now.",
                    code="invalid_state",
                    status_code=409,
                )
            self._check_duplicate(session, run)
            if self._is_cancelled(run.id):
                raise ImportError_(
                    "Cancellation is still finishing.", code="invalid_state", status_code=409
                )
            course = session.get(Course, run.course_id)
            assert course is not None
            hides = bool(course.source_metadata.get("hide_download"))
            wanted = set(resource_ids)
            resources = session.scalars(select(Resource).where(Resource.course_id == course.id))
            refused = []
            for res in resources:
                proposal = proposed_action(res, course_hides=hides, max_bytes=max_bytes)
                if res.id in wanted:
                    if proposal.action == "download":
                        res.download_status = "selected"
                        res.download_error = None
                    elif proposal.action == "link":
                        refused.append(res.id)
                elif res.download_status in {"selected", "discovered"}:
                    # Failed and unavailable rows keep their state and reason: they stay
                    # visible as unresolved, with Retry as the way to try again.
                    res.download_status = (
                        "skipped" if proposal.action == "download" else res.download_status
                    )
            if refused:
                raise ImportError_(
                    "Some selected resources cannot be downloaded (restricted, unknown licence "
                    "or not a file); they stay as links.",
                    code="not_downloadable",
                    status_code=422,
                )
            self._enqueue(session, run, "download")
            run.finished_at = None
            run.error = None
            run.report = {**(run.report or {}), "selection_confirmed": True}
        self.submit("download", run_id)
        return self.get_run(run_id)

    # ------------------------------------------------------------------ phase B

    def run_downloads(self, run_id: str) -> None:
        with self.session_factory() as session:
            run = session.get(ImportRun, run_id)
            if run is None or run.status != "downloading":
                return
            course_id = run.course_id
            selected = [
                (r.id, r.source_file_url, r.title, r.expected_mime_type, r.expected_size_bytes)
                for r in session.scalars(
                    select(Resource)
                    .where(
                        Resource.course_id == course_id,
                        Resource.download_status == "selected",
                        Resource.removed_upstream.is_(False),
                    )
                    .order_by(Resource.category, Resource.title)
                )
            ]
        items: list[dict[str, Any]] = []
        total_bytes = 0
        estimate = DownloadEstimate([r[4] for r in selected], time.monotonic())
        last_write = 0.0

        def publish(phase: str, *, force: bool = False) -> None:
            nonlocal last_write
            now = time.monotonic()
            if not force and now - last_write < 1:
                return
            last_write = now
            with self.session_factory() as session, session.begin():
                run = session.get(ImportRun, run_id)
                if run is not None:
                    run.progress = {
                        **run.progress,
                        "phase": phase,
                        "done": len(items),
                        "total": len(selected),
                        "bytes_received": estimate.received,
                        "downloaded": sum(i["status"] == "downloaded" for i in items),
                        "eta_seconds": estimate.remaining(now) if phase == "downloading" else None,
                        "eta_updated_at": time.time(),
                        "sample_bytes": total_bytes,
                        "sample_seconds": estimate.successful_seconds,
                        "sample_count": estimate.successful,
                    }

        def received(size: int) -> None:
            estimate.received += size
            estimate.current += size
            publish("downloading")

        try:
            with cancellation_scope(self._cancel[run_id]):
                publish("downloading", force=True)
                for index, (res_id, url, title, mime, _) in enumerate(selected):
                    self._check(run_id)
                    estimate.done = index
                    estimate.current = 0
                    started = time.monotonic()
                    item: dict[str, Any] = {"resource_id": res_id, "title": title, "url": url}
                    if total_bytes >= self.settings.import_max_bytes_per_import:
                        item.update(
                            status="skipped", reason="The per-import size limit was reached."
                        )
                        self._mark(res_id, "skipped", item["reason"])
                    else:
                        try:
                            file_id, size = self._download_one(
                                res_id,
                                url or "",
                                title,
                                mime,
                                received,
                                lambda size, index=index: estimate.sizes.__setitem__(index, size),
                            )
                            total_bytes += size
                            estimate.successful += 1
                            estimate.successful_seconds += time.monotonic() - started
                            item.update(status="downloaded", file_id=file_id, size_bytes=size)
                        except ImportCancelled:
                            raise
                        except FetchError as exc:
                            self._check(run_id)
                            status = "unavailable" if exc.unavailable else "failed"
                            item.update(status=status, reason=exc.message, code=exc.code)
                            self._mark(res_id, status, exc.message)
                        except Exception as exc:  # noqa: BLE001
                            self._check(run_id)
                            logger.exception("Download of resource %s failed", res_id)
                            item.update(
                                status="failed", reason=f"Unexpected error: {type(exc).__name__}"
                            )
                            self._mark(res_id, "failed", item["reason"])
                    items.append(item)
                    estimate.done = index + 1
                    estimate.current = 0
                    if item["status"] == "downloaded":
                        self._check(run_id)
                        publish("processing", force=True)
                        processing_started = time.monotonic()
                        item["extraction"] = self._extract(file_id)
                        estimate.processing_seconds += time.monotonic() - processing_started
                    self._check(run_id)
                    publish("downloading", force=True)
        except ImportCancelled:
            pass
        self._complete(run_id, items, self._is_cancelled(run_id))

    def _download_one(
        self,
        res_id: str,
        url: str,
        title: str,
        mime: str | None,
        received: Callable[[int], None],
        set_size: Callable[[int], None],
    ) -> tuple[str, int]:
        self._mark(res_id, "downloading", None)
        max_bytes = self.settings.course_resource_max_bytes
        with self.fetcher.stream(url, max_bytes=max_bytes, policy=UrlPolicy()) as (
            response,
            chunks,
        ):
            declared = response.headers.get("content-length", "")
            if declared.isdigit() and int(declared) > 0:
                set_size(int(declared))

            def tracked():
                for chunk in chunks:
                    received(len(chunk))
                    yield chunk

            ingested = self.file_store.ingest(tracked(), max_bytes=max_bytes)
        # Once ingest has finalized a valid blob, commit its reference even if cancellation
        # arrives here. This avoids orphaning a valid file or replacing it with partial data.
        info = ingested.file
        owner = FileOwnerRef("resource", res_id)
        filename = url.rstrip("/").rsplit("/", 1)[-1][:255] or title[:255]
        with self.session_factory() as session, session.begin():
            res = session.get(Resource, res_id)
            assert res is not None
            old = res.file_id
            self.file_store.add_reference(
                session, info.id, owner, original_filename=filename, declared_mime=mime
            )
            res.file_id = info.id
            res.sha256 = info.sha256
            res.size_bytes = info.size_bytes
            res.download_status = "downloaded"
            res.download_error = None
            res.retrieved_at = utc_now()
            if old and old != info.id:
                self.file_store.remove_reference(session, old, owner)
        return info.id, info.size_bytes

    def _extract(self, file_id: str) -> dict[str, Any] | None:
        if self.extract is None:
            return None
        try:
            summary = self.extract(file_id)
        except ImportCancelled:
            raise
        except Exception as exc:  # noqa: BLE001 - extraction problems never fail the import
            logger.warning("Extraction of %s failed: %s", file_id, exc)
            return {"status": "failed"}
        return {
            "status": getattr(summary, "status", None),
            "extraction_id": getattr(summary, "id", None),
            "char_count": getattr(summary, "char_count", None),
        }

    def _complete(self, run_id: str, items: list[dict[str, Any]], cancelled: bool) -> None:
        """Write the report: this run's outcomes, and every inventory row once by state.

        ``report["downloads"]`` partitions the course's current resources: each row is
        in exactly one of downloaded (this run), already_downloaded, skipped,
        remaining (cancelled before its turn), link_only, unavailable or failed, and
        the counts add up to ``total``. ``unsupported`` is a subset of the downloaded
        files, not a separate row. ``report["this_run"]`` counts only what this run
        attempted; ``report["unresolved"]`` lists failed and unavailable rows, from
        this run or an earlier one, which Retry tries again.
        """
        with self._lock, self.session_factory() as session, session.begin():
            cancelled = cancelled or self._is_cancelled(run_id)
            run = session.get(ImportRun, run_id)
            assert run is not None
            resources = list(
                session.scalars(select(Resource).where(Resource.course_id == run.course_id))
            )
            if cancelled:
                # The unfinished part of the selection stays selected, so Retry resumes it.
                for r in resources:
                    if r.download_status == "downloading" and r.file_id:
                        r.download_status = "downloaded"  # the earlier file is still saved
                    elif r.download_status in {"selected", "downloading"}:
                        r.download_status = "selected"
                        r.download_error = None
            session.flush()

            outcome: dict[str, int] = {}
            unsupported = 0
            for item in items:
                outcome[item["status"]] = outcome.get(item["status"], 0) + 1
                if item["status"] == "downloaded" and (item.get("extraction") or {}).get(
                    "status"
                ) in {"unsupported", "rejected"}:
                    unsupported += 1
            downloaded_now = {i["resource_id"] for i in items if i["status"] == "downloaded"}
            attempted = {i["resource_id"] for i in items}

            current = [r for r in resources if not r.removed_upstream]
            states = inventory_states(resources)
            unresolved = unresolved_rows(resources, attempted)
            earlier = [u for u in unresolved if u["since"] == "earlier"]
            saved_now = sum(1 for r in current if r.id in downloaded_now and r.file_id)
            link_only = [
                {
                    "resource_id": r.id,
                    "title": r.title,
                    "reason": r.download_error,
                    "url": r.original_url,
                }
                for r in current
                if r.download_status == "link_only"
            ]
            report = dict(run.report or {})
            report["downloads"] = {
                "downloaded": saved_now,
                "already_downloaded": states["saved"] - saved_now,
                "skipped": states["not_selected"],
                "remaining": states["selected"],
                "link_only": states["link_only"],
                "unavailable": states["unavailable"],
                "failed": states["failed"],
                "unsupported": unsupported,
                "total": states["total"],
                "removed_upstream": states["removed_upstream"],
            }
            report["this_run"] = {
                "attempted": len(items),
                "downloaded": outcome.get("downloaded", 0),
                "failed": outcome.get("failed", 0),
                "unavailable": outcome.get("unavailable", 0),
                "skipped": outcome.get("skipped", 0),  # e.g. the per-import size limit
                "unsupported": unsupported,
                "not_started": states["selected"] if cancelled else 0,
            }
            report["unresolved_earlier"] = {
                "failed": sum(1 for u in earlier if u["status"] == "failed"),
                "unavailable": sum(1 for u in earlier if u["status"] == "unavailable"),
            }
            report["unresolved"] = unresolved[:500]
            report["items"] = items
            report["link_only"] = link_only[:500]
            if cancelled:
                run.status = "cancelled"
                report["status_reason"] = "Cancelled; Retry / resume continues the selection."
            elif unresolved:
                # Errors from this run or still unresolved from an earlier one: the run
                # stays retryable so they are never silently dropped.
                run.status = "completed_with_errors"
                report["status_reason"] = (
                    "Some downloads failed in this run."
                    if len(unresolved) > len(earlier)
                    else "Downloads that failed in an earlier run are still unresolved."
                )
            else:
                run.status = "completed"
                report.pop("status_reason", None)
            run.report = report
            run.finished_at = utc_now()
            run.progress = {
                **run.progress,
                "phase": run.status,
                "eta_seconds": None,
                "done": len(items),
                "downloaded": saved_now,
            }

    # ------------------------------------------------------------------ control

    def cancel(self, run_id: str) -> ImportRun:
        with self._lock, self.session_factory() as session, session.begin():
            run = session.get(ImportRun, run_id)
            if run is None:
                raise ImportError_("Import not found.", code="not_found", status_code=404)
            if run.status in {"awaiting_selection", "pending", "queued"}:
                run.status = "cancelled"
                run.error = None
                run.finished_at = utc_now()
                run.progress = {**run.progress, "phase": "cancelled"}
            elif run.status in ACTIVE_STATUSES:
                event = self._cancel.get(run_id)
                if event is not None:
                    event.set()
        return self.get_run(run_id)

    def retry(self, run_id: str) -> ImportRun:
        """Resume a failed, interrupted or cancelled run, or retry its failed downloads."""
        with self._lock, self.session_factory() as session, session.begin():
            run = session.get(ImportRun, run_id)
            if run is None:
                raise ImportError_("Import not found.", code="not_found", status_code=404)
            if run.status not in RESUMABLE_STATUSES:
                raise ImportError_(
                    f"The import is {run.status}; there is nothing to retry.",
                    code="invalid_state",
                    status_code=409,
                )
            self._check_duplicate(session, run)
            if self._is_cancelled(run.id):
                raise ImportError_(
                    "Cancellation is still finishing.", code="invalid_state", status_code=409
                )
            phase = "metadata"
            report = run.report or {}
            confirmed = report.get("selection_confirmed") or "downloads" in report
            if run.course_id is not None and report.get("inventory") and not confirmed:
                # Cancelled while waiting for a selection: ask for it again rather than
                # downloading the default selection unconfirmed.
                run.error = None
                run.finished_at = None
                run.status = "awaiting_selection"
                run.progress = {**run.progress, "phase": "awaiting_selection"}
                phase = "selection"
            elif run.course_id is not None and report.get("inventory"):
                failed = list(
                    session.scalars(
                        select(Resource).where(
                            Resource.course_id == run.course_id,
                            Resource.removed_upstream.is_(False),
                            Resource.download_status.in_(
                                ["failed", "downloading", "selected", "unavailable"]
                            ),
                        )
                    )
                )
                for res in failed:
                    res.download_status = "selected"
                    res.download_error = None
                if failed:
                    phase = "download"
            if phase != "selection":
                run.error = None
                run.finished_at = None
                self._enqueue(session, run, phase)
        if phase != "selection":
            self.submit(phase, run_id)
        return self.get_run(run_id)

    def mark_interrupted(self) -> int:
        return mark_interrupted(self.session_factory)

    # ------------------------------------------------------------------ reads

    def get_run(self, run_id: str) -> ImportRun:
        with self.session_factory() as session:
            run = session.get(ImportRun, run_id)
            if run is None:
                raise ImportError_("Import not found.", code="not_found", status_code=404)
            session.expunge(run)
            return self._present(run)

    # ------------------------------------------------------------------ helpers

    def _set_status(self, run_id: str, status: str) -> None:
        with self.session_factory() as session, session.begin():
            run = session.get(ImportRun, run_id)
            if run is not None:
                run.status = status
                run.progress = {**run.progress, "phase": status, "done": 0, "total": 0}

    def _finish(self, run_id: str, status: str, error: str | None) -> None:
        with self._lock, self.session_factory() as session, session.begin():
            if self._is_cancelled(run_id):
                status, error = "cancelled", None
            run = session.get(ImportRun, run_id)
            if run is not None:
                run.status = status
                run.error = error
                run.finished_at = utc_now()
                run.progress = {**run.progress, "phase": status}

    def _progress(self, run_id: str, phase: str, done: int, total: int) -> None:
        # Throttle writes: every 10 items and at the ends of a phase.
        if done not in (0, total) and done % 10:
            return
        with self.session_factory() as session, session.begin():
            run = session.get(ImportRun, run_id)
            if run is not None:
                run.progress = {**run.progress, "phase": phase, "done": done, "total": total}

    def _mark(self, res_id: str, status: str, error: str | None) -> None:
        with self.session_factory() as session, session.begin():
            res = session.get(Resource, res_id)
            if res is not None:
                res.download_status = status
                res.download_error = error


def mark_interrupted(session_factory: sessionmaker[Session]) -> int:
    """At startup: runs that were mid-flight when the app stopped become interrupted."""
    with session_factory() as session, session.begin():
        runs = list(
            session.scalars(
                select(ImportRun).where(ImportRun.status.in_(ACTIVE_STATUSES - {"queued"}))
            )
        )
        for run in runs:
            if run.status == "downloading":
                # Downloads only start from a selection the user confirmed.
                run.report = {**(run.report or {}), "selection_confirmed": True}
            run.status = "interrupted"
            run.error = "The app stopped while this import was running. Retry to resume."
            run.finished_at = utc_now()
            run.progress = {**run.progress, "phase": "interrupted", "eta_seconds": None}
        for res in session.scalars(
            select(Resource).where(Resource.download_status == "downloading")
        ):
            res.download_status = "failed" if not res.file_id else "downloaded"
        return len(runs)
