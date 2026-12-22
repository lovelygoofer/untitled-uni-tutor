"""AI operations: one metadata row per AI request (docs/specs/ai-integrations.md §8).

Rows never hold a prompt, an uploaded document, a generated answer or an API key:
only which task ran, with which provider, model and limits, how it ended, the token
counts the provider reported, timing, and a cost estimate when one is reliable.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, CheckConstraint, Float, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime


class AIOperation(Base):
    __tablename__ = "ai_operations"
    __table_args__ = (
        Index("idx_ai_operations_started", "started_at"),
        Index("idx_ai_operations_task_started", "task", "started_at"),
        CheckConstraint("outcome IN ('succeeded', 'failed')", name="outcome_valid"),
        CheckConstraint(
            "(outcome = 'failed') = (error_kind IS NOT NULL)", name="error_kind_iff_failed"
        ),
        CheckConstraint("latency_ms IS NULL OR latency_ms >= 0", name="latency_non_negative"),
        CheckConstraint("input_tokens IS NULL OR input_tokens >= 0", name="input_tokens_valid"),
        CheckConstraint("output_tokens IS NULL OR output_tokens >= 0", name="output_tokens_valid"),
        CheckConstraint(
            "(cost_estimate IS NULL) = (cost_currency IS NULL)", name="cost_has_currency"
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    task: Mapped[str] = mapped_column(Text)
    # What the result belongs to, e.g. "course:12". Set by the calling feature.
    feature_ref: Mapped[str | None] = mapped_column(Text)
    provider_kind: Mapped[str | None] = mapped_column(Text)
    is_local: Mapped[bool | None] = mapped_column(Boolean)
    model_requested: Mapped[str | None] = mapped_column(Text)
    model_served: Mapped[str | None] = mapped_column(Text)
    # Generation limits used: max_output_tokens, timeout_seconds.
    settings: Mapped[dict[str, Any]] = mapped_column("settings_json", JSON)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime)
    finished_at: Mapped[datetime] = mapped_column(UTCDateTime)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(Text)
    error_kind: Mapped[str | None] = mapped_column(Text)
    error_message: Mapped[str | None] = mapped_column(Text)  # redacted, never content
    stop_reason: Mapped[str | None] = mapped_column(Text)
    stop_reason_raw: Mapped[str | None] = mapped_column(Text)
    provider_request_id: Mapped[str | None] = mapped_column(Text)
    input_tokens: Mapped[int | None] = mapped_column(Integer)
    output_tokens: Mapped[int | None] = mapped_column(Integer)
    # Normalized token counts plus the provider's raw usage numbers.
    usage: Mapped[dict[str, Any] | None] = mapped_column("usage_json", JSON)
    cost_estimate: Mapped[float | None] = mapped_column(Float)
    cost_currency: Mapped[str | None] = mapped_column(Text)
    price_table_version: Mapped[str | None] = mapped_column(Text)
