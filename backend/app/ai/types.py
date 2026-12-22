"""Provider-neutral request, response and error types (docs/specs/ai-integrations.md §3, §10).

Nothing here imports a vendor SDK. Product code builds a ``GenerateRequest``, gets a
``GenerateResponse`` back, and catches ``AIError``; adapters translate to and from
each vendor's own types.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from app.core.errors import AppError

StopReason = Literal["complete", "max_tokens", "refusal", "tool_use", "other"]

ErrorKind = Literal[
    "not_configured",  # no provider or model chosen
    "consent_required",  # an external provider while external AI is turned off
    "missing_credentials",  # the provider needs a key and none is set; no request is sent
    "auth_failed",  # the provider rejected the key (401/403)
    "rate_limited",  # 429, after the SDK's own retries
    "timeout",  # no response within the timeout
    "unavailable",  # connection errors, 5xx, overloaded
    "refusal",  # the model declined the request
    "malformed_response",  # the provider answered with something we cannot use
    "provider_error",  # any other provider error (4xx such as an unknown model)
    "output_truncated",  # a feature needed the full answer but it stopped at the limit
    "invalid_output",  # structured output failed validation (after the allowed retry)
]

# HTTP status used if an AIError reaches the API unhandled. Upstream failures are
# 502/503/504 so they are never confused with a problem in the local request.
_STATUS: dict[str, int] = {
    "not_configured": 409,
    "consent_required": 403,
    "missing_credentials": 409,
    "auth_failed": 502,
    "rate_limited": 429,
    "timeout": 504,
    "unavailable": 503,
    "refusal": 422,
    "malformed_response": 502,
    "provider_error": 502,
    "output_truncated": 502,
    "invalid_output": 502,
}
RETRYABLE_KINDS = frozenset({"rate_limited", "timeout", "unavailable"})


@dataclass(frozen=True)
class Message:
    role: Literal["user", "assistant"]
    text: str


@dataclass(frozen=True)
class GenerateRequest:
    """One text generation call. ``model`` is the exact provider model ID."""

    model: str
    messages: tuple[Message, ...]
    system: str | None = None
    max_output_tokens: int = 4096
    timeout_seconds: float = 60.0

    def __post_init__(self) -> None:
        if not self.model.strip():
            raise ValueError("model must not be empty")
        if not self.messages:
            raise ValueError("at least one message is required")
        if self.messages[-1].role != "user":
            raise ValueError("the last message must come from the user")
        if self.max_output_tokens <= 0:
            raise ValueError("max_output_tokens must be positive")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")


@dataclass(frozen=True)
class Usage:
    """Token counts as the provider reported them; None when it did not report one."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    cache_read_input_tokens: int | None = None
    cache_write_input_tokens: int | None = None
    reasoning_tokens: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_input_tokens": self.cache_read_input_tokens,
            "cache_write_input_tokens": self.cache_write_input_tokens,
            "reasoning_tokens": self.reasoning_tokens,
            "raw": self.raw,
        }


@dataclass(frozen=True)
class GenerateResponse:
    """A normalized result. ``model`` is the model that served the request.

    ``stop_reason`` is ``max_tokens`` when the output was cut off at the limit; the
    text is then incomplete and callers must not treat it as a finished answer.
    """

    provider: str
    model: str
    text: str
    stop_reason: StopReason
    stop_reason_raw: str | None
    usage: Usage
    request_id: str | None
    started_at: datetime
    finished_at: datetime
    latency_ms: int

    @property
    def truncated(self) -> bool:
        return self.stop_reason == "max_tokens"

    def as_dict(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "text": self.text,
            "stop_reason": self.stop_reason,
            "stop_reason_raw": self.stop_reason_raw,
            "truncated": self.truncated,
            "usage": self.usage.as_dict(),
            "request_id": self.request_id,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat(),
            "latency_ms": self.latency_ms,
        }


class AIError(AppError):
    """A failed AI call, with one of the normalized kinds in ``ErrorKind``.

    Messages are written by us or redacted (app/ai/base.redact): they never contain a
    key. ``kind`` is also the error code the API returns.
    """

    def __init__(
        self,
        kind: ErrorKind,
        message: str,
        *,
        provider: str | None = None,
        status: int | None = None,
        retry_after_seconds: float | None = None,
        request_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        info: dict[str, Any] = {"provider": provider, **(details or {})}
        if status is not None:
            info["provider_status"] = status
        if retry_after_seconds is not None:
            info["retry_after_seconds"] = retry_after_seconds
        if request_id is not None:
            info["provider_request_id"] = request_id
        super().__init__(message, code=kind, status_code=_STATUS[kind], details=info)
        self.kind: ErrorKind = kind
        self.provider = provider
        self.provider_status = status
        self.retry_after_seconds = retry_after_seconds
        self.request_id = request_id

    @property
    def retryable(self) -> bool:
        return self.kind in RETRYABLE_KINDS
