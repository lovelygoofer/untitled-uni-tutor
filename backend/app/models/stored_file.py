"""Stored files and the references that keep them alive.

See ``docs/specs/file-ingestion.md`` sections 4.1 and 4.2, and ``docs/STORAGE.md``.

* ``stored_files``: one row per distinct content (SHA-256). Facts about the bytes only.
* ``file_references``: one row per use of a stored file by some owner (a course
  resource, a submission file, an upload). The original filename and declared MIME
  type belong to the reference, because the same bytes can arrive under many names.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime, utc_now


def _new_id() -> str:
    return str(uuid.uuid4())


class StoredFile(Base):
    __tablename__ = "stored_files"
    __table_args__ = (
        CheckConstraint("size_bytes >= 0", name="size_bytes_non_negative"),
        CheckConstraint("length(sha256) = 64", name="sha256_length"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    sha256: Mapped[str] = mapped_column(String(64), unique=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # Filled by intake content sniffing (#30). Never derived from names or declared types.
    detected_mime: Mapped[str | None] = mapped_column(Text)
    detected_kind: Mapped[str] = mapped_column(Text, default="unknown")
    # POSIX path relative to the storage root, e.g. "blobs/ab/cd/<sha256>". Never absolute.
    storage_relpath: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)


class FileReference(Base):
    __tablename__ = "file_references"
    __table_args__ = (
        UniqueConstraint("file_id", "owner_type", "owner_id", name="uq_file_references_owner"),
        Index("idx_file_references_owner", "owner_type", "owner_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    # RESTRICT: a stored file can never be deleted while something still refers to it.
    file_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("stored_files.id", ondelete="RESTRICT"), index=True
    )
    owner_type: Mapped[str] = mapped_column(Text)
    owner_id: Mapped[str] = mapped_column(Text)
    # Metadata only: shown escaped, never used as a filesystem path.
    original_filename: Mapped[str | None] = mapped_column(Text)
    declared_mime: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
