"""Generated summaries of course resources.

Stored apart from the course material: a summary never changes the resource, its
file or its extraction. Regenerating adds a new row, so earlier summaries are kept;
the newest is the current one. ``extraction_id`` records exactly which extracted
text was summarized, and ``operation_ids`` the ``ai_operations`` rows of the calls.
"""

import uuid
from datetime import datetime

from sqlalchemy import JSON, Boolean, CheckConstraint, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime, utc_now


class ResourceSummary(Base):
    __tablename__ = "resource_summaries"
    __table_args__ = (
        Index("idx_resource_summaries_resource_created", "resource_id", "created_at"),
        CheckConstraint("chunk_count >= 1", name="chunk_count_positive"),
        CheckConstraint("length(text) > 0", name="text_not_empty"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    # Derived data goes with its resource (and so with its course) when that is deleted.
    resource_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("resources.id", ondelete="CASCADE")
    )
    # The extraction that was summarized; kept as a reference even if that extraction
    # is later purged with its file.
    extraction_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("extractions.id", ondelete="SET NULL")
    )
    extraction_status: Mapped[str] = mapped_column(Text)
    source_partial: Mapped[bool] = mapped_column(Boolean, default=False)
    source_char_count: Mapped[int] = mapped_column(Integer)
    chunk_count: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    prompt_version: Mapped[str] = mapped_column(Text)
    provider_kind: Mapped[str] = mapped_column(Text)
    model: Mapped[str] = mapped_column(Text)  # the model that wrote the final summary
    operation_ids: Mapped[list[str]] = mapped_column("operation_ids_json", JSON, default=list)
    input_tokens: Mapped[int | None] = mapped_column(Integer)  # None if any call lacked usage
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
