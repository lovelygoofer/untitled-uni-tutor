"""The adapter interface every provider implements, plus small shared helpers."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol, runtime_checkable

from app.ai.types import GenerateRequest, GenerateResponse, StopReason, Usage

MAX_ERROR_MESSAGE_CHARS = 500
# Common key shapes, redacted even when we do not know the exact value.
_KEY_PATTERN = re.compile(r"\b(sk-[A-Za-z0-9_\-]{8,}|sk-ant-[A-Za-z0-9_\-]{8,})\b")


@runtime_checkable
class ProviderAdapter(Protocol):
    """Talks to one provider. Implementations raise ``AIError`` for every failure."""

    kind: str
    #: True when calls leave this computer (D-016 A3 gates these).
    external: bool

    def generate(self, request: GenerateRequest) -> GenerateResponse: ...


def redact(text: str, secrets: Iterable[str | None] = ()) -> str:
    """Remove known secret values and anything shaped like an API key; cap the length."""
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[redacted]")
    text = _KEY_PATTERN.sub("[redacted]", text)
    if len(text) > MAX_ERROR_MESSAGE_CHARS:
        text = text[: MAX_ERROR_MESSAGE_CHARS - 1] + "…"
    return text


def retry_after_seconds(headers: Mapping[str, str] | None) -> float | None:
    """The ``retry-after`` header as seconds, when it is a plain number."""
    if not headers:
        return None
    value = headers.get("retry-after")
    try:
        seconds = float(value) if value is not None else None
    except ValueError:
        return None
    return seconds if seconds is not None and seconds >= 0 else None


@dataclass
class Clock:
    """Wall-clock start and finish plus a monotonic duration for one call."""

    started_at: datetime
    _start: float

    @classmethod
    def start(cls, now: Callable[[], datetime] | None = None) -> Clock:
        return cls((now or (lambda: datetime.now(UTC)))(), time.perf_counter())

    def finish(self) -> tuple[datetime, int]:
        elapsed_ms = max(0, round((time.perf_counter() - self._start) * 1000))
        return datetime.now(UTC), elapsed_ms


def build_response(
    *,
    provider: str,
    model: str,
    text: str,
    stop_reason: StopReason,
    stop_reason_raw: str | None,
    usage: Usage,
    request_id: str | None,
    clock: Clock,
) -> GenerateResponse:
    finished_at, latency_ms = clock.finish()
    return GenerateResponse(
        provider=provider,
        model=model,
        text=text,
        stop_reason=stop_reason,
        stop_reason_raw=stop_reason_raw,
        usage=usage,
        request_id=request_id,
        started_at=clock.started_at,
        finished_at=finished_at,
        latency_ms=latency_ms,
    )


def int_or_none(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None
