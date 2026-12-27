"""Course workspace: courses, syllabus, resources and assignments."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_db
from app.db.types import utc_now
from app.models.course import Assignment, Course, ImportRun, Resource, SyllabusItem
from app.models.submission import Submission, SubmissionFile
from app.schemas.courses import (
    AssignmentCreate,
    AssignmentPatch,
    SyllabusItemPatch,
    assignment_json,
    course_json,
    course_specifications,
    iso,
    official_syllabus,
    resource_json,
    run_json,
    syllabus_json,
)
from app.services.assignment_order import (
    CourseOrder,
    sort_assignment_queue,
    sort_course_assignments,
)
from app.services.deadlines import DeadlineError, personal_deadline_from
from app.services.extraction.outcome import latest_by_file
from app.services.files import (
    BlobMissingError,
    FileStoreError,
    StorageIntegrityError,
    StoredFileNotFoundError,
    get_file_store,
)
from app.services.files.store import FileStore
from app.services.files.types import FileOwnerRef
from app.services.grading.retention import remove_evaluations
from app.services.imports.service import ImportError_, ImportService, resource_state
from app.services.imports.worker import get_import_service
from app.services.ordering import sort_resources

router = APIRouter(tags=["courses"])

Db = Annotated[Session, Depends(get_db)]
Store = Annotated[FileStore, Depends(get_file_store)]
Service = Annotated[ImportService, Depends(get_import_service)]

INLINE_MIME = {"application/pdf", "text/plain", "image/png", "image/jpeg", "image/gif"}


def _course_or_404(db: Session, course_id: str) -> Course:
    course = db.get(Course, course_id)
    if course is None:
        raise AppError("Course not found.", code="not_found", status_code=404)
    return course


def _progress(db: Session, course_id: str) -> dict[str, int]:
    items = db.execute(
        select(SyllabusItem.completion_status, func.count())
        .where(SyllabusItem.course_id == course_id, SyllabusItem.removed_upstream.is_(False))
        .group_by(SyllabusItem.completion_status)
    ).all()
    asg = db.execute(
        select(Assignment.completion_status, func.count())
        .where(Assignment.course_id == course_id)
        .group_by(Assignment.completion_status)
    ).all()
    res = db.execute(
        select(Resource.download_status, func.count())
        .where(Resource.course_id == course_id, Resource.removed_upstream.is_(False))
        .group_by(Resource.download_status)
    ).all()
    removed = db.scalar(
        select(func.count()).where(
            Resource.course_id == course_id, Resource.removed_upstream.is_(True)
        )
    )
    items_d = dict(items)
    asg_d = dict(asg)
    res_d = dict(res)
    return {
        "syllabus_total": sum(items_d.values()),
        "syllabus_completed": items_d.get("completed", 0),
        "assignments_total": sum(asg_d.values()),
        "assignments_completed": asg_d.get("completed", 0),
        "resources_total": sum(res_d.values()),
        "resources_downloaded": res_d.get("downloaded", 0),
        "resources_removed": removed or 0,
    }


@router.get("/courses")
def list_courses(db: Db) -> dict[str, Any]:
    courses = db.scalars(select(Course).order_by(Course.imported_at.desc()))
    out = []
    for course in courses:
        last = db.scalars(
            select(ImportRun)
            .where(ImportRun.course_id == course.id)
            .order_by(ImportRun.started_at.desc())
        ).first()
        out.append(
            course_json(
                course,
                progress=_progress(db, course.id),
                last_import=run_json(last) if last else None,
            )
        )
    return {"courses": out}


def _assignment_order(
    db: Session, syllabus: list[SyllabusItem], assignments: list[Assignment]
) -> CourseOrder:
    problem_ids = {a.problem_resource_id for a in assignments if a.problem_resource_id}
    problems: list[Resource] = []
    if problem_ids:
        problems = list(db.scalars(select(Resource).where(Resource.id.in_(problem_ids))))
    return CourseOrder(syllabus, problems)


@router.get("/courses/{course_id}")
def get_course(course_id: str, db: Db) -> dict[str, Any]:
    """The course workspace: metadata, ordered syllabus, assignments and progress."""
    course = _course_or_404(db, course_id)
    items = db.scalars(
        select(SyllabusItem)
        .where(SyllabusItem.course_id == course_id)
        .order_by(SyllabusItem.sequence_number.is_(None), SyllabusItem.sequence_number)
    ).all()
    assignments = db.scalars(select(Assignment).where(Assignment.course_id == course_id)).all()
    assignments = sort_course_assignments(assignments, _assignment_order(db, items, assignments))
    last = db.scalars(
        select(ImportRun)
        .where(ImportRun.course_id == course_id)
        .order_by(ImportRun.started_at.desc())
    ).first()
    now = utc_now()
    return course_json(
        course,
        syllabus=[syllabus_json(i) for i in items],
        official_syllabus=official_syllabus(course, list(items)),
        specifications=course_specifications(course),
        assignments=[assignment_json(a, now=now) for a in assignments],
        deadline_status_as_of=iso(now),
        progress=_progress(db, course_id),
        last_import=run_json(last) if last else None,
    )


@router.get("/courses/{course_id}/resources")
def list_course_resources(
    course_id: str,
    db: Db,
    store: Store,
    category: Annotated[str | None, Query(max_length=60)] = None,
    syllabus_item_id: Annotated[str | None, Query(max_length=36)] = None,
) -> dict[str, Any]:
    _course_or_404(db, course_id)
    query = select(Resource).where(Resource.course_id == course_id)
    if category:
        query = query.where(Resource.category == category)
    if syllabus_item_id:
        query = query.where(Resource.syllabus_item_id == syllabus_item_id)
    resources = db.scalars(
        query.order_by(Resource.category, Resource.created_at, Resource.provider_uid, Resource.id)
    ).all()
    syllabus = db.scalars(select(SyllabusItem).where(SyllabusItem.course_id == course_id)).all()
    extractions = latest_by_file(db, {r.file_id for r in resources if r.file_id})
    return {
        "resources": [
            resource_json(
                r, extractions.get(r.file_id or ""), local_file=_local_file_present(store, r)
            )
            for r in sort_resources(resources, syllabus)
        ]
    }


def _local_file_present(store: FileStore, res: Resource) -> bool:
    """Whether a saved resource's bytes are really in local storage (#53).

    Only then can it be opened without a connection; a record whose blob is missing
    or damaged must not be presented as available offline.
    """
    if resource_state(res) != "saved" or not res.file_id:
        return False
    try:
        store.local_path(res.file_id)
    except FileStoreError:
        return False
    return True


@router.post("/courses/{course_id}/refresh", status_code=202)
def refresh_course(course_id: str, db: Db, service: Service) -> dict[str, Any]:
    """Re-read the course from its source; user progress and edits are kept."""
    course = _course_or_404(db, course_id)
    try:
        run = service.start(
            source_url=course.original_url, provider_course_uid=course.provider_course_uid
        )
    except ImportError_ as exc:
        raise AppError(exc.message, code=exc.code, status_code=exc.status_code) from exc
    return run_json(service.get_run(run.id))


@router.delete("/courses/{course_id}", status_code=204)
def delete_course(
    course_id: str,
    db: Db,
    store: Store,
    delete_evaluations: Annotated[bool, Query()] = False,
) -> None:
    """Remove a course, its rows and its submissions; files go when nothing else uses them.

    AI evaluations are academic records: if the course has any, the request is
    refused unless ``delete_evaluations=true`` confirms deleting them too.
    """
    course = _course_or_404(db, course_id)
    active = db.scalars(
        select(ImportRun).where(
            ImportRun.course_id == course_id,
            ImportRun.status.in_(["queued", "pending", "acquiring", "parsing", "downloading"]),
        )
    ).first()
    if active is not None:
        raise AppError("Cancel the running import first.", code="import_running", status_code=409)
    remove_evaluations(
        db,
        assignment_ids=list(
            db.scalars(select(Assignment.id).where(Assignment.course_id == course_id))
        ),
        confirmed=delete_evaluations,
        entity_type="course",
        entity_id=course_id,
    )
    for res in db.scalars(select(Resource).where(Resource.course_id == course_id)):
        if res.file_id:
            file_id = res.file_id
            res.file_id = None
            db.flush()
            store.remove_reference(db, file_id, FileOwnerRef("resource", res.id))
    submission_files = db.scalars(
        select(SubmissionFile)
        .join(Submission, Submission.id == SubmissionFile.submission_id)
        .join(Assignment, Assignment.id == Submission.assignment_id)
        .where(Assignment.course_id == course_id)
    ).all()
    for row in submission_files:
        file_id, row_id = row.file_id, row.id
        db.delete(row)
        db.flush()
        store.remove_reference(db, file_id, FileOwnerRef("submission_file", row_id))
    db.delete(course)
    db.commit()


# ---------------------------------------------------------------- resources


@router.get("/resources/{resource_id}/file")
def get_resource_file(resource_id: str, db: Db, store: Store) -> StreamingResponse:
    """The downloaded bytes. Never rendered as HTML: unknown types download as files."""
    res = db.get(Resource, resource_id)
    if res is None or not res.file_id:
        raise AppError("This resource has no downloaded file.", code="not_found", status_code=404)
    try:
        info = store.get(res.file_id)
        handle = store.open(res.file_id)
    except (StoredFileNotFoundError, BlobMissingError, StorageIntegrityError) as exc:
        # The record says the file was saved but its bytes are not usable (#53).
        raise AppError(
            "The saved copy of this file is missing or damaged in local storage. "
            "Download it again from the source when you are online.",
            code="local_file_missing",
            status_code=404,
        ) from exc
    mime = info.detected_mime or "application/octet-stream"
    filename = (res.source_file_url or res.title).rstrip("/").rsplit("/", 1)[-1]
    safe_name = "".join(c for c in filename if c.isalnum() or c in "._- ")[:150] or "resource"
    disposition = "inline" if mime in INLINE_MIME else "attachment"
    if mime not in INLINE_MIME:
        mime = "application/octet-stream"

    def chunks():
        with handle:
            while chunk := handle.read(64 * 1024):
                yield chunk

    return StreamingResponse(
        chunks(),
        media_type=mime,
        headers={
            "Content-Disposition": f'{disposition}; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Content-Length": str(info.size_bytes),
        },
    )


# ---------------------------------------------------------------- syllabus


@router.patch("/syllabus-items/{item_id}")
def patch_syllabus_item(item_id: str, body: SyllabusItemPatch, db: Db) -> dict[str, Any]:
    item = db.get(SyllabusItem, item_id)
    if item is None:
        raise AppError("Syllabus item not found.", code="not_found", status_code=404)
    if body.completion_status is not None:
        item.completion_status = body.completion_status
    if body.clear_scheduled_date:
        item.personal_scheduled_date = None
    elif body.personal_scheduled_date is not None:
        item.personal_scheduled_date = body.personal_scheduled_date.isoformat()
    db.commit()
    return syllabus_json(item)


# ---------------------------------------------------------------- assignments


@router.get("/assignments")
def list_assignments(
    db: Db, course_id: Annotated[str | None, Query(max_length=36)] = None
) -> dict[str, Any]:
    """Assignments across courses: nearest personal deadline first, then course order.

    Ties and unscheduled work stay grouped by course and follow the course's
    chronology (official dates, then source order); see services/assignment_order.
    """
    query = select(Assignment, Course).join(Course, Course.id == Assignment.course_id)
    if course_id:
        query = query.where(Assignment.course_id == course_id)
    rows = [(a, c) for a, c in db.execute(query).all()]
    course_ids = {c.id for _, c in rows}
    syllabus = (
        db.scalars(select(SyllabusItem).where(SyllabusItem.course_id.in_(course_ids))).all()
        if course_ids
        else []
    )
    order = _assignment_order(db, syllabus, [a for a, _ in rows])
    rows = sort_assignment_queue(rows, order)
    now = utc_now()
    return {
        "assignments": [
            assignment_json(
                a, now=now, course={"id": c.id, "course_number": c.course_number, "title": c.title}
            )
            for a, c in rows
        ],
        "deadline_status_as_of": iso(now),
    }


def _requested_deadline(body: AssignmentCreate | AssignmentPatch) -> datetime | None:
    try:
        return personal_deadline_from(
            absolute=body.personal_deadline,
            local=body.personal_deadline_local,
            zone_name=body.time_zone,
            occurrence=body.occurrence,
        )
    except DeadlineError as exc:
        raise AppError(exc.message, code=exc.code, status_code=422, details=exc.details) from exc


@router.post("/courses/{course_id}/assignments", status_code=201)
def create_assignment(course_id: str, body: AssignmentCreate, db: Db) -> dict[str, Any]:
    _course_or_404(db, course_id)
    deadline = _requested_deadline(body)
    if body.syllabus_item_id:
        item = db.get(SyllabusItem, body.syllabus_item_id)
        if item is None or item.course_id != course_id:
            raise AppError("Syllabus item not found.", code="not_found", status_code=404)
    asg = Assignment(
        course_id=course_id,
        provider_key=f"user:{uuid.uuid4()}",
        title=body.title,
        kind=body.kind,
        instructions=body.instructions,
        personal_deadline=deadline,
        syllabus_item_id=body.syllabus_item_id,
        pairing_source="user",
        needs_review=False,
    )
    db.add(asg)
    db.commit()
    return assignment_json(asg, now=utc_now())


@router.patch("/assignments/{assignment_id}")
def patch_assignment(assignment_id: str, body: AssignmentPatch, db: Db) -> dict[str, Any]:
    asg = db.get(Assignment, assignment_id)
    if asg is None:
        raise AppError("Assignment not found.", code="not_found", status_code=404)
    # Validate everything before changing anything, so a bad deadline never leaves
    # half of a patch applied.
    deadline = _requested_deadline(body)
    if body.clear_deadline and deadline is not None:
        raise AppError(
            "Send either a new deadline or clear_deadline, not both.",
            code="validation_error",
            status_code=422,
        )
    if body.title is not None:
        asg.title = body.title
    if body.instructions is not None:
        asg.instructions = body.instructions
    if body.clear_deadline:
        asg.personal_deadline = None
    elif deadline is not None:
        asg.personal_deadline = deadline
    if body.needs_review is not None:
        asg.needs_review = body.needs_review
    if body.completion_status is not None and body.completion_status != asg.completion_status:
        # Only a real change of status moves completed_at; re-sending the same status
        # (e.g. from a second control) keeps when the work was actually completed.
        asg.completion_status = body.completion_status
        asg.completed_at = utc_now() if body.completion_status == "completed" else None
    db.commit()
    return assignment_json(asg, now=utc_now())


@router.delete("/assignments/{assignment_id}", status_code=204)
def delete_assignment(
    assignment_id: str, db: Db, delete_evaluations: Annotated[bool, Query()] = False
) -> None:
    asg = db.get(Assignment, assignment_id)
    if asg is None:
        raise AppError("Assignment not found.", code="not_found", status_code=404)
    if not asg.provider_key.startswith("user:"):
        raise AppError(
            "Imported assignments cannot be deleted; mark them skipped instead.",
            code="not_deletable",
            status_code=409,
        )
    remove_evaluations(
        db,
        assignment_ids=[asg.id],
        confirmed=delete_evaluations,
        entity_type="assignment",
        entity_id=asg.id,
    )
    db.delete(asg)
    db.commit()
