"""Request models and JSON shapes for courses, imports and coursework."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.course import Assignment, Course, ImportRun, Resource, SyllabusItem

CompletionStatus = Literal["not_started", "in_progress", "completed", "skipped"]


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
    personal_scheduled_date: date | None = None
    clear_scheduled_date: bool = False


class AssignmentPatch(StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    instructions: str | None = Field(default=None, max_length=20000)
    personal_deadline: datetime | None = None
    clear_deadline: bool = False
    completion_status: CompletionStatus | None = None
    needs_review: bool | None = None


class AssignmentCreate(StrictModel):
    title: str = Field(min_length=1, max_length=500)
    kind: Literal["problem_set", "exam", "project", "other"] = "other"
    instructions: str | None = Field(default=None, max_length=20000)
    personal_deadline: datetime | None = None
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


def resource_json(res: Resource, **extra: Any) -> dict[str, Any]:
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
        "rights_class": res.rights_class,
        "rights_source": res.rights_source,
        "license_name": res.license_name,
        "license_url": res.license_url,
        "attribution_text": res.attribution_text,
        "file_id": res.file_id,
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
        "personal_scheduled_date": item.personal_scheduled_date,
        "completion_status": item.completion_status,
        "removed_upstream": item.removed_upstream,
    }


def assignment_json(asg: Assignment, **extra: Any) -> dict[str, Any]:
    return {
        "id": asg.id,
        "course_id": asg.course_id,
        "syllabus_item_id": asg.syllabus_item_id,
        "title": asg.title,
        "kind": asg.kind,
        "instructions": asg.instructions,
        "sequence_number": asg.sequence_number,
        "original_deadline": asg.original_deadline,
        "personal_deadline": iso(asg.personal_deadline),
        "problem_resource_id": asg.problem_resource_id,
        "solution_resource_id": asg.solution_resource_id,
        "pairing_source": asg.pairing_source,
        "needs_review": asg.needs_review,
        "completion_status": asg.completion_status,
        "completed_at": iso(asg.completed_at),
        "source": "user" if asg.provider_key.startswith("user:") else "provider",
        **extra,
    }
