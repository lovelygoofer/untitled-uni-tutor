"""Request models and JSON shapes for courses, imports and coursework."""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

from app.models.course import Assignment, Course, ImportRun, Resource, SyllabusItem
from app.models.extraction import Extraction
from app.services.deadlines import (
    deadline_status,
    describe_official,
    parse_calendar_date,
)
from app.services.extraction.outcome import error_of, outcome_of
from app.services.imports.service import resource_state

CompletionStatus = Literal["not_started", "in_progress", "completed", "skipped"]


def _timestamp_text(value: Any) -> Any:
    # Numbers are refused: pydantic would read them as Unix seconds or milliseconds
    # depending on their size, which is a guess (#47).
    if value is not None and not isinstance(value, str | datetime):
        raise ValueError("Send the deadline as an ISO 8601 string with an offset.")
    return value


# A calendar date, exactly YYYY-MM-DD; never a timestamp shifted through UTC.
CalendarDate = Annotated[date, BeforeValidator(parse_calendar_date)]
Timestamp = Annotated[datetime, BeforeValidator(_timestamp_text)]
LocalDeadline = Field(default=None, max_length=19)
TimeZoneName = Field(default=None, min_length=1, max_length=64)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartImportRequest(StrictModel):
    provider: Literal["ocw"] = "ocw"
    source_url: str = Field(min_length=1, max_length=2048)
    provider_course_uid: str = Field(min_length=1, max_length=200)
    mode: Literal["web", "package"] = "web"
    full_scan: bool = False


class SelectionRequest(StrictModel):
    resource_ids: list[str] = Field(default_factory=list, max_length=20000)
    include_videos: bool = False


class SyllabusItemPatch(StrictModel):
    completion_status: CompletionStatus | None = None
    personal_scheduled_date: CalendarDate | None = None
    clear_scheduled_date: bool = False


class AssignmentPatch(StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    instructions: str | None = Field(default=None, max_length=20000)
    # A personal deadline is either an instant with an offset, or a local wall-clock
    # time (YYYY-MM-DDTHH:MM) with its IANA time zone; see services/deadlines.py.
    personal_deadline: Timestamp | None = None
    personal_deadline_local: str | None = LocalDeadline
    time_zone: str | None = TimeZoneName
    occurrence: Literal["earlier", "later"] | None = None
    clear_deadline: bool = False
    completion_status: CompletionStatus | None = None
    needs_review: bool | None = None


class AssignmentCreate(StrictModel):
    title: str = Field(min_length=1, max_length=500)
    kind: Literal["problem_set", "exam", "project", "other"] = "other"
    instructions: str | None = Field(default=None, max_length=20000)
    personal_deadline: Timestamp | None = None
    personal_deadline_local: str | None = LocalDeadline
    time_zone: str | None = TimeZoneName
    occurrence: Literal["earlier", "later"] | None = None
    syllabus_item_id: str | None = None


def iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def run_json(run: ImportRun) -> dict[str, Any]:
    return {
        "id": run.id,
        "course_id": run.course_id,
        "provider": run.provider,
        "provider_course_uid": run.provider_course_uid,
        "source_url": run.source_ref,
        "mode": run.mode,
        "kind": run.kind,
        "status": run.status,
        "progress": run.progress,
        "report": run.report,
        "error": run.error,
        "started_at": iso(run.started_at),
        "finished_at": iso(run.finished_at),
    }


def course_json(course: Course, **extra: Any) -> dict[str, Any]:
    return {
        "id": course.id,
        "provider": course.provider,
        "provider_course_uid": course.provider_course_uid,
        "course_number": course.course_number,
        "title": course.title,
        "term": course.term,
        "year": course.year,
        "level": course.level,
        "instructors": course.instructors,
        "description": course.description,
        "original_url": course.original_url,
        "license_url": course.license_url,
        "attribution_text": course.attribution_text,
        "imported_at": iso(course.imported_at),
        "updated_at": iso(course.updated_at),
        **extra,
    }


def resource_json(
    res: Resource,
    extraction: Extraction | None = None,
    *,
    local_file: bool | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """A resource. ``state`` says whether it is saved, a link, unavailable or failed.

    Extraction fields describe the saved file's newest extraction; they are null
    when nothing is saved or nothing was extracted from it. ``local_file`` says
    whether the saved bytes were found in local storage (so the file can be opened
    offline); it is null where it was not checked.
    """
    state = resource_state(res)
    extraction_status = extraction.status if extraction and state == "saved" else None
    return {
        "id": res.id,
        "title": res.title,
        "kind": res.kind,
        "category": res.category,
        "sequence_number": res.sequence_number,
        "sequence_source": res.sequence_source,
        "learning_resource_types": res.learning_resource_types,
        "original_url": res.original_url,
        "source_file_url": res.source_file_url,
        "external_urls": res.external_urls,
        "expected_size_bytes": res.expected_size_bytes,
        "expected_mime_type": res.expected_mime_type,
        "size_bytes": res.size_bytes,
        "download_status": res.download_status,
        "download_error": res.download_error,
        "state": state,
        "extraction_status": extraction_status,
        "extraction_outcome": outcome_of(extraction_status),
        "extraction_error": error_of(extraction_status, extraction),
        "rights_class": res.rights_class,
        "rights_source": res.rights_source,
        "license_name": res.license_name,
        "license_url": res.license_url,
        "attribution_text": res.attribution_text,
        "file_id": res.file_id,
        "local_file": local_file,
        "syllabus_item_id": res.syllabus_item_id,
        "assignment_id": res.assignment_id,
        "removed_upstream": res.removed_upstream,
        "metadata_fetched": bool(res.source_metadata.get("metadata_fetched", True)),
        **extra,
    }


def syllabus_json(item: SyllabusItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "parent_id": item.parent_id,
        "title": item.title,
        "item_type": item.item_type,
        "description": item.description,
        "body_text": item.source_metadata.get("body_text"),
        "sequence_number": item.sequence_number,
        "sequence_source": item.sequence_source,
        "source_url": item.source_url,
        "original_deadline": item.original_deadline,
        "original_deadline_info": describe_official(item.original_deadline),
        "personal_scheduled_date": item.personal_scheduled_date,
        "completion_status": item.completion_status,
        "removed_upstream": item.removed_upstream,
    }


def assignment_json(asg: Assignment, *, now: datetime, **extra: Any) -> dict[str, Any]:
    """An assignment; ``now`` is the one clock every assignment in a response uses."""
    return {
        "id": asg.id,
        "course_id": asg.course_id,
        "syllabus_item_id": asg.syllabus_item_id,
        "title": asg.title,
        "kind": asg.kind,
        "instructions": asg.instructions,
        "sequence_number": asg.sequence_number,
        "original_deadline": asg.original_deadline,
        "original_deadline_info": describe_official(asg.original_deadline),
        "personal_deadline": iso(asg.personal_deadline),
        "deadline_status": deadline_status(asg.completion_status, asg.personal_deadline, now),
        "problem_resource_id": asg.problem_resource_id,
        "solution_resource_id": asg.solution_resource_id,
        "pairing_source": asg.pairing_source,
        "needs_review": asg.needs_review,
        "completion_status": asg.completion_status,
        "completed_at": iso(asg.completed_at),
        "source": "user" if asg.provider_key.startswith("user:") else "provider",
        **extra,
    }
