"""Course discovery and import endpoints (docs/specs/ocw-importer.md §8)."""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_db
from app.models.course import Course, ImportRun, Resource, SyllabusItem
from app.schemas.courses import (
    SelectionRequest,
    StartImportRequest,
    course_json,
    resource_json,
    run_json,
)
from app.services.extraction.outcome import latest_by_file
from app.services.imports.service import ImportError_, ImportService, proposed_action
from app.services.imports.worker import get_import_service
from app.services.ordering import sort_resources

router = APIRouter(tags=["imports"])

Service = Annotated[ImportService, Depends(get_import_service)]
Db = Annotated[Session, Depends(get_db)]


def _app_error(exc: ImportError_) -> AppError:
    return AppError(exc.message, code=exc.code, status_code=exc.status_code)


@router.get("/providers/ocw/search")
def search_ocw(
    service: Service, q: Annotated[str, Query(min_length=1, max_length=300)]
) -> dict[str, Any]:
    """Find OCW editions by course number, title words or course URL."""
    try:
        return {"query": q, "candidates": service.search(q)}
    except ImportError_ as exc:
        raise _app_error(exc) from exc


@router.post("/imports", status_code=202)
def start_import(body: StartImportRequest, service: Service) -> dict[str, Any]:
    """Start importing a confirmed edition. Joins an import already running for it."""
    try:
        run = service.start(
            source_url=body.source_url,
            provider_course_uid=body.provider_course_uid,
            mode=body.mode,
            full_scan=body.full_scan,
        )
    except ImportError_ as exc:
        raise _app_error(exc) from exc
    return run_json(service.get_run(run.id))


@router.get("/imports")
def list_imports(
    service: Service, limit: Annotated[int, Query(ge=1, le=200)] = 50
) -> dict[str, Any]:
    runs = service.list_runs(limit)
    return {"imports": [run_json(r) for r in runs]}


def _run_or_404(db: Session, run_id: str) -> ImportRun:
    run = db.get(ImportRun, run_id)
    if run is None:
        raise AppError("Import not found.", code="not_found", status_code=404)
    return run


@router.get("/imports/{run_id}")
def get_import(run_id: str, service: Service) -> dict[str, Any]:
    try:
        return run_json(service.get_run(run_id))
    except ImportError_ as exc:
        raise _app_error(exc) from exc


@router.get("/imports/{run_id}/inventory")
def get_inventory(run_id: str, db: Db, service: Service) -> dict[str, Any]:
    """Every discovered resource with its rights, availability and proposed action."""
    run = _run_or_404(db, run_id)
    if run.course_id is None:
        return {"run": run_json(run), "course": None, "resources": []}
    course = db.get(Course, run.course_id)
    assert course is not None
    hides = bool(course.source_metadata.get("hide_download"))
    max_bytes = service.settings.course_resource_max_bytes
    resources = db.scalars(
        select(Resource)
        .where(Resource.course_id == course.id)
        .order_by(Resource.category, Resource.created_at, Resource.provider_uid, Resource.id)
    ).all()
    syllabus = db.scalars(select(SyllabusItem).where(SyllabusItem.course_id == course.id)).all()
    extractions = latest_by_file(db, {r.file_id for r in resources if r.file_id})
    items = []
    for res in sort_resources(resources, syllabus):
        proposal = proposed_action(res, course_hides=hides, max_bytes=max_bytes)
        items.append(
            resource_json(
                res,
                extractions.get(res.file_id or ""),
                proposed_action=proposal.action,
                proposal_reason=proposal.reason,
            )
        )
    return {"run": run_json(run), "course": course_json(course), "resources": items}


@router.post("/imports/{run_id}/selection")
def submit_selection(run_id: str, body: SelectionRequest, service: Service) -> dict[str, Any]:
    """Download the chosen resources; everything else stays a link."""
    try:
        return run_json(service.select(run_id, body.resource_ids))
    except ImportError_ as exc:
        raise _app_error(exc) from exc


@router.post("/imports/{run_id}/retry")
def retry_import(run_id: str, service: Service) -> dict[str, Any]:
    try:
        return run_json(service.retry(run_id))
    except ImportError_ as exc:
        raise _app_error(exc) from exc


@router.post("/imports/{run_id}/cancel")
def cancel_import(run_id: str, service: Service) -> dict[str, Any]:
    try:
        return run_json(service.cancel(run_id))
    except ImportError_ as exc:
        raise _app_error(exc) from exc


@router.post("/imports/{run_id}/move")
def move_import(run_id: str, service: Service, direction: Literal["up", "down"]) -> dict[str, Any]:
    try:
        return run_json(service.move(run_id, direction))
    except ImportError_ as exc:
        raise _app_error(exc) from exc
