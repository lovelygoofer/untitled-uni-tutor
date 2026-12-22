"""Anthropic adapter, using the official ``anthropic`` SDK (D-016 A1, A10).

The key and the endpoint are always passed explicitly, so the SDK never falls back
to ``ANTHROPIC_API_KEY``, ``ANTHROPIC_BASE_URL``, saved CLI profiles or other
ambient credentials: only this application's configuration decides where a request
goes and which key it uses.

Provider-side refusal fallbacks are deliberately not enabled: D-016 A7 forbids
silent fallbacks, and a provider-side fallback counts as one.
"""

from __future__ import annotations

import logging
from typing import Any

import anthropic

from app.ai.base import Clock, build_response, int_or_none, redact, retry_after_seconds
from app.ai.types import AIError, GenerateRequest, GenerateResponse, StopReason, Usage

logger = logging.getLogger(__name__)

BASE_URL = "https://api.anthropic.com"
_STOP_REASONS: dict[str, StopReason] = {
    "end_turn": "complete",
    "stop_sequence": "complete",
    "max_tokens": "max_tokens",
    "model_context_window_exceeded": "max_tokens",
    "refusal": "refusal",
    "tool_use": "tool_use",
}


class AnthropicProvider:
    kind = "anthropic"
    external = True

    def __init__(
        self,
        api_key: str,
        *,
        max_retries: int = 2,
        http_client: anthropic.DefaultHttpxClient | None = None,
    ) -> None:
        if not api_key:
            raise AIError(
                "missing_credentials",
                "No Anthropic API key is set (APP_AI_ANTHROPIC_API_KEY).",
                provider=self.kind,
            )
        self._key = api_key
        self._client = anthropic.Anthropic(
            api_key=api_key,
            base_url=BASE_URL,
            max_retries=max_retries,
            http_client=http_client,
        )

    def generate(self, request: GenerateRequest) -> GenerateResponse:
        params: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_output_tokens,
            "messages": [{"role": m.role, "content": m.text} for m in request.messages],
            "timeout": request.timeout_seconds,
        }
        if request.system:
            params["system"] = request.system
        clock = Clock.start()
        try:
            message = self._client.messages.create(**params)
        except anthropic.APIError as exc:
            raise self._error(exc, request) from None
        except ValueError as exc:  # the body was not JSON
            raise AIError(
                "malformed_response",
                "Anthropic returned a response that is not valid JSON.",
                provider=self.kind,
            ) from exc
        return self._normalize(message, request, clock)

    # -- translation ----------------------------------------------------------

    def _normalize(self, message: Any, request: GenerateRequest, clock: Clock) -> GenerateResponse:
        content = getattr(message, "content", None)
        raw_stop = getattr(message, "stop_reason", None)
        request_id = getattr(message, "_request_id", None)
        if not isinstance(content, list) or not isinstance(raw_stop, str):
            raise AIError(
                "malformed_response",
                "Anthropic returned a response without content or a stop reason.",
                provider=self.kind,
                request_id=request_id,
            )
        # Only text blocks are the answer; thinking and other blocks are not shown.
        text = "".join(
            block.text
            for block in content
            if getattr(block, "type", None) == "text" and isinstance(block.text, str)
        )
        stop_reason = _STOP_REASONS.get(raw_stop, "other")
        if stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            category = getattr(details, "category", None)
            raise AIError(
                "refusal",
                "The model declined this request.",
                provider=self.kind,
                request_id=request_id,
                details={"category": category} if category else None,
            )
        if not text and stop_reason == "complete":
            raise AIError(
                "malformed_response",
                "Anthropic finished without returning any text.",
                provider=self.kind,
                request_id=request_id,
            )
        usage = getattr(message, "usage", None)
        return build_response(
            provider=self.kind,
            model=getattr(message, "model", None) or request.model,
            text=text,
            stop_reason=stop_reason,
            stop_reason_raw=raw_stop,
            usage=_usage(usage),
            request_id=request_id,
            clock=clock,
        )

    def _error(self, exc: anthropic.APIError, request: GenerateRequest) -> AIError:
        status = getattr(exc, "status_code", None)
        response = getattr(exc, "response", None)
        headers = getattr(response, "headers", None)
        request_id = getattr(exc, "request_id", None)
        message = redact(getattr(exc, "message", None) or str(exc), [self._key])
        common: dict[str, Any] = {
            "provider": self.kind,
            "status": status,
            "request_id": request_id,
        }
        logger.warning(
            "Anthropic request failed: %s (status %s, request %s)",
            type(exc).__name__,
            status,
            request_id,
        )
        if isinstance(exc, anthropic.APITimeoutError):
            return AIError(
                "timeout",
                f"Anthropic did not answer within {request.timeout_seconds:g} s.",
                **common,
            )
        if isinstance(exc, anthropic.APIConnectionError):
            return AIError("unavailable", "Could not connect to Anthropic.", **common)
        if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
            return AIError(
                "auth_failed",
                "Anthropic rejected the API key; check APP_AI_ANTHROPIC_API_KEY.",
                **common,
            )
        if isinstance(exc, anthropic.RateLimitError):
            return AIError(
                "rate_limited",
                "Anthropic's rate limit was reached; try again later.",
                retry_after_seconds=retry_after_seconds(headers),
                **common,
            )
        if isinstance(exc, anthropic.APIStatusError) and (status or 0) >= 500:
            return AIError("unavailable", f"Anthropic is unavailable ({status}).", **common)
        if isinstance(exc, anthropic.APIResponseValidationError):
            return AIError(
                "malformed_response", "Anthropic returned an invalid response.", **common
            )
        return AIError("provider_error", f"Anthropic error: {message}", **common)


def _usage(usage: Any) -> Usage:
    if usage is None:
        return Usage()
    raw = usage.model_dump(mode="json") if hasattr(usage, "model_dump") else {}
    return Usage(
        input_tokens=int_or_none(getattr(usage, "input_tokens", None)),
        output_tokens=int_or_none(getattr(usage, "output_tokens", None)),
        cache_read_input_tokens=int_or_none(getattr(usage, "cache_read_input_tokens", None)),
        cache_write_input_tokens=int_or_none(getattr(usage, "cache_creation_input_tokens", None)),
        raw=raw,
    )
