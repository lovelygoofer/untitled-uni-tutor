"""Extractions: derived text and structure for a stored file (spec section 4).

``extractions`` has one row per extraction attempt; rows are never edited after they
are written. ``extraction_blocks`` holds the normalized content. The original bytes
stay untouched in the FileStore; ``extractions.file_id`` is the provenance link.

Deleting a ``stored_files`` row (only possible once nothing references it, spec
section 4.2) deletes its extractions and their blocks with it.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime, utc_now


def _new_id() -> str:
    return str(uuid.uuid4())


class Extraction(Base):
    __tablename__ = "extractions"
    __table_args__ = (
        Index("idx_extractions_file_created", "file_id", "created_at"),
        Index("idx_extractions_file_fingerprint", "file_id", "fingerprint"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    file_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("stored_files.id", ondelete="CASCADE")
    )
    parser: Mapped[str] = mapped_column(Text)  # e.g. "pdf-native"
    parser_version: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text)  # native / ocr / vision / manual
    status: Mapped[str] = mapped_column(Text)
    page_count: Mapped[int | None] = mapped_column(Integer)
    pages_with_text: Mapped[int | None] = mapped_column(Integer)
    char_count: Mapped[int] = mapped_column(Integer, default=0)
    completeness: Mapped[float | None] = mapped_column(Float)
    # OCR/vision only; always NULL for native extraction (spec section 6).
    recognition_confidence_raw: Mapped[float | None] = mapped_column(Float)
    recognition_confidence_source: Mapped[str | None] = mapped_column(Text)
    warnings: Mapped[list[dict[str, Any]]] = mapped_column("warnings_json", JSON, default=list)
    settings: Mapped[dict[str, Any]] = mapped_column("settings_json", JSON, default=dict)
    # Document metadata reported by the parser (title, page size, language, ...).
    document_metadata: Mapped[dict[str, Any]] = mapped_column("metadata_json", JSON, default=dict)
    external_processing: Mapped[dict[str, Any] | None] = mapped_column(
        "external_processing_json", JSON
    )
    # A correction is derived from an earlier extraction of the same file; it goes with
    # the file like every other derivative (D-023, E4), so this must not block the purge.
    based_on_extraction_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("extractions.id", ondelete="CASCADE")
    )
    # SHA-256 of parser, parser version and settings: same file + same fingerprint
    # means the same deterministic result, so the work can be reused.
    fingerprint: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime)


class ExtractionBlock(Base):
    __tablename__ = "extraction_blocks"
    __table_args__ = (
        UniqueConstraint("extraction_id", "sequence", name="uq_extraction_blocks_sequence"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_new_id)
    extraction_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("extractions.id", ondelete="CASCADE")
    )
    sequence: Mapped[int] = mapped_column(Integer)
    block_type: Mapped[str] = mapped_column(Text)
    text: Mapped[str] = mapped_column(Text, default="")
    location: Mapped[dict[str, Any]] = mapped_column("location_json", JSON, default=dict)
    confidence: Mapped[float | None] = mapped_column(Float)
    attrs: Mapped[dict[str, Any] | None] = mapped_column("attrs_json", JSON)
