"""Imported courses and their content (docs/specs/ocw-importer.md section 5).

One ``courses`` row per imported *edition*. Fields that come from the provider are
owned by the provider and updated on refresh; user edits go to ``overrides_json``.
Downloaded bytes live in the shared FileStore; ``resources.file_id`` points there and
``resources`` keeps the source URL and provenance.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime, utc_now


def _new_id() -> str:
    return str(uuid.uuid4())


class Course(Base):
    __tablename__ = "courses"
    __table_args__ = (
        UniqueConstraint("provider", "provider_course_uid", name="uq_courses_provider_uid"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    provider: Mapped[str] = mapped_column(Text)
    provider_course_uid: Mapped[str] = mapped_column(Text)
    course_number: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    term: Mapped[str | None] = mapped_column(Text)
    year: Mapped[str | None] = mapped_column(Text)
    level: Mapped[str | None] = mapped_column(Text)
    instructors: Mapped[list[str]] = mapped_column("instructors_json", JSON, default=list)
    description: Mapped[str | None] = mapped_column(Text)  # plain text, never raw HTML
    original_url: Mapped[str] = mapped_column(Text)
    license_url: Mapped[str | None] = mapped_column(Text)
    license_raw: Mapped[str | None] = mapped_column(Text)
    attribution_text: Mapped[str | None] = mapped_column(Text)
    source_metadata: Mapped[dict[str, Any]] = mapped_column(
        "source_metadata_json", JSON, default=dict
    )
    imported_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)


class ImportRun(Base):
    __tablename__ = "import_runs"
    __table_args__ = (Index("idx_import_runs_course_started", "course_id", "started_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    course_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("courses.id", ondelete="CASCADE")
    )
    provider: Mapped[str] = mapped_column(Text)
    source_ref: Mapped[str] = mapped_column(Text)  # course root URL
    provider_course_uid: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(Text, default="web")  # web / package
    kind: Mapped[str] = mapped_column(Text, default="initial")  # initial / refresh / retry
    status: Mapped[str] = mapped_column(Text, default="pending")
    progress: Mapped[dict[str, Any]] = mapped_column("progress_json", JSON, default=dict)
    source_etag: Mapped[str | None] = mapped_column(Text)
    source_last_modified: Mapped[str | None] = mapped_column(Text)
    report: Mapped[dict[str, Any]] = mapped_column("report_json", JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class SyllabusItem(Base):
    __tablename__ = "syllabus_items"
    __table_args__ = (
        UniqueConstraint("course_id", "provider_uid", name="uq_syllabus_items_course_uid"),
        Index("idx_syllabus_course_sequence", "course_id", "sequence_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    course_id: Mapped[str] = mapped_column(String(36), ForeignKey("courses.id", ondelete="CASCADE"))
    parent_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("syllabus_items.id", ondelete="SET NULL")
    )
    provider_uid: Mapped[str] = mapped_column(Text)
    item_type: Mapped[str] = mapped_column(Text, default="section")
    ocw_type: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    sequence_number: Mapped[int | None] = mapped_column(Integer)
    sequence_source: Mapped[str | None] = mapped_column(Text)  # nav/page_links/natural_sort/user
    source_url: Mapped[str | None] = mapped_column(Text)
    original_deadline: Mapped[str | None] = mapped_column(Text)  # always NULL for OCW
    original_due_text: Mapped[str | None] = mapped_column(Text)
    original_due_session: Mapped[str | None] = mapped_column(Text)
    personal_scheduled_date: Mapped[str | None] = mapped_column(Text)  # ISO date
    completion_status: Mapped[str] = mapped_column(Text, default="not_started")
    source_metadata: Mapped[dict[str, Any]] = mapped_column(
        "source_metadata_json", JSON, default=dict
    )
    source_hash: Mapped[str | None] = mapped_column(String(64))
    overrides: Mapped[dict[str, Any]] = mapped_column("overrides_json", JSON, default=dict)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    removed_upstream: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)


class Assignment(Base):
    __tablename__ = "assignments"
    __table_args__ = (
        UniqueConstraint("course_id", "provider_key", name="uq_assignments_course_key"),
        Index("idx_assignments_course", "course_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    course_id: Mapped[str] = mapped_column(String(36), ForeignKey("courses.id", ondelete="CASCADE"))
    syllabus_item_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("syllabus_items.id", ondelete="SET NULL")
    )
    # Identity for idempotent imports: the problem resource's provider uid, or
    # "user:<uuid>" for assignments the user creates.
    provider_key: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text, default="problem_set")  # problem_set/exam/other
    instructions: Mapped[str | None] = mapped_column(Text)
    sequence_number: Mapped[int | None] = mapped_column(Integer)
    original_deadline: Mapped[str | None] = mapped_column(Text)  # never invented for OCW
    personal_deadline: Mapped[datetime | None] = mapped_column(UTCDateTime)
    problem_resource_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("resources.id", ondelete="SET NULL")
    )
    solution_resource_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("resources.id", ondelete="SET NULL")
    )
    pairing_source: Mapped[str | None] = mapped_column(Text)  # source/heuristic/user
    needs_review: Mapped[bool] = mapped_column(Boolean, default=True)
    completion_status: Mapped[str] = mapped_column(Text, default="not_started")
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)


class Resource(Base):
    __tablename__ = "resources"
    __table_args__ = (
        UniqueConstraint("course_id", "provider_uid", name="uq_resources_course_uid"),
        Index("idx_resources_course_category", "course_id", "category"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    course_id: Mapped[str] = mapped_column(String(36), ForeignKey("courses.id", ondelete="CASCADE"))
    syllabus_item_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("syllabus_items.id", ondelete="SET NULL")
    )
    assignment_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("assignments.id", ondelete="SET NULL")
    )
    provider_uid: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)  # document/video/image/captions/transcript/...
    category: Mapped[str] = mapped_column(Text, default="other")
    category_source: Mapped[str] = mapped_column(Text, default="heuristic")
    sequence_number: Mapped[int | None] = mapped_column(Integer)
    sequence_source: Mapped[str | None] = mapped_column(Text)  # nav/page_links/natural_sort/user
    learning_resource_types: Mapped[list[str]] = mapped_column(
        "learning_resource_types_json", JSON, default=list
    )
    original_url: Mapped[str | None] = mapped_column(Text)  # the resource's OCW page
    source_file_url: Mapped[str | None] = mapped_column(Text)
    external_urls: Mapped[dict[str, Any]] = mapped_column("external_urls_json", JSON, default=dict)
    expected_size_bytes: Mapped[int | None] = mapped_column(Integer)
    expected_mime_type: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None] = mapped_column(String(64))
    download_status: Mapped[str] = mapped_column(Text, default="discovered")
    download_error: Mapped[str | None] = mapped_column(Text)
    rights_class: Mapped[str] = mapped_column(Text, default="unknown")
    rights_source: Mapped[str | None] = mapped_column(Text)  # resource / course_fallback
    license_name: Mapped[str | None] = mapped_column(Text)
    license_url: Mapped[str | None] = mapped_column(Text)
    license_raw: Mapped[str | None] = mapped_column(Text)
    attribution_raw: Mapped[str | None] = mapped_column(Text)
    attribution_text: Mapped[str | None] = mapped_column(Text)
    file_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("stored_files.id", ondelete="RESTRICT")
    )
    source_metadata: Mapped[dict[str, Any]] = mapped_column(
        "source_metadata_json", JSON, default=dict
    )
    source_hash: Mapped[str | None] = mapped_column(String(64))
    overrides: Mapped[dict[str, Any]] = mapped_column("overrides_json", JSON, default=dict)
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False)
    removed_upstream: Mapped[bool] = mapped_column(Boolean, default=False)
    last_seen_run_id: Mapped[str | None] = mapped_column(String(36))
    retrieved_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)
