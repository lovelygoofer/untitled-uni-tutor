"""Submissions for assignments (docs/specs/grading.md section 4).

A submission starts as a ``draft`` whose files can change; submitting freezes it.
File bytes live in the shared FileStore (owner type ``submission_file``); each file
records the extraction used for it.
"""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime, utc_now


def _new_id() -> str:
    return str(uuid.uuid4())


class Submission(Base):
    __tablename__ = "submissions"
    __table_args__ = (
        UniqueConstraint("assignment_id", "attempt_number", name="uq_submissions_attempt"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    assignment_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("assignments.id", ondelete="CASCADE")
    )
    attempt_number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(Text, default="draft")  # draft/submitted/evaluated/reviewed
    notes: Mapped[str | None] = mapped_column(Text)
    solution_revealed_before_submission: Mapped[bool] = mapped_column(Boolean, default=False)
    submitted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now, onupdate=utc_now)


class SubmissionFile(Base):
    __tablename__ = "submission_files"
    __table_args__ = (Index("idx_submission_files_submission", "submission_id", "sequence"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    submission_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("submissions.id", ondelete="CASCADE")
    )
    file_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("stored_files.id", ondelete="RESTRICT")
    )
    sequence: Mapped[int] = mapped_column(Integer, default=1)
    original_filename: Mapped[str] = mapped_column(Text)
    declared_mime: Mapped[str | None] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(Integer)
    detected_kind: Mapped[str | None] = mapped_column(Text)
    extraction_id: Mapped[str | None] = mapped_column(String(36))
    extraction_status: Mapped[str] = mapped_column(Text, default="pending")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
