"""OpenAI adapter, using the official ``openai`` SDK and its Responses API (D-016 A1).

The key and the endpoint are passed explicitly, so ``OPENAI_API_KEY`` and
``OPENAI_BASE_URL`` in the environment are never used. Requests are sent with
``store=False`` so OpenAI does not keep the conversation for later retrieval
(D-016 A6: full prompts and responses are not stored by default).
"""

from __future__ import annotations

import logging
from typing import Any

import openai

from app.ai.base import Clock, build_response, int_or_none, redact, retry_after_seconds
from app.ai.types import AIError, GenerateRequest, GenerateResponse, StopReason, Usage

logger = logging.getLogger(__name__)

BASE_URL = "https://api.openai.com/v1"
_INCOMPLETE: dict[str, StopReason] = {
    "max_output_tokens": "max_tokens",
    "content_filter": "refusal",
}


class OpenAIProvider:
    kind = "openai"
    external = True

    def __init__(
        self,
        api_key: str,
        *,
        max_retries: int = 2,
        http_client: openai.DefaultHttpxClient | None = None,
    ) -> None:
        if not api_key:
            raise AIError(
                "missing_credentials",
                "No OpenAI API key is set (APP_AI_OPENAI_API_KEY).",
                provider=self.kind,
            )
        self._key = api_key
        self._client = openai.OpenAI(
            api_key=api_key,
            base_url=BASE_URL,
            max_retries=max_retries,
            http_client=http_client,
        )

    def generate(self, request: GenerateRequest) -> GenerateResponse:
        params: dict[str, Any] = {
            "model": request.model,
            "input": [{"role": m.role, "content": m.text} for m in request.messages],
            "max_output_tokens": request.max_output_tokens,
            "store": False,
            "timeout": request.timeout_seconds,
        }
        if request.system:
            params["instructions"] = request.system
        clock = Clock.start()
        try:
            response = self._client.responses.create(**params)
        except openai.APIError as exc:
            raise self._error(exc, request) from None
        except ValueError as exc:  # the body was not JSON
            raise AIError(
                "malformed_response",
                "OpenAI returned a response that is not valid JSON.",
                provider=self.kind,
            ) from exc
        return self._normalize(response, request, clock)

    # -- translation ----------------------------------------------------------

    def _normalize(self, response: Any, request: GenerateRequest, clock: Clock) -> GenerateResponse:
        status = getattr(response, "status", None)
        output = getattr(response, "output", None)
        request_id = getattr(response, "_request_id", None)
        if not isinstance(status, str) or not isinstance(output, list):
            raise AIError(
                "malformed_response",
                "OpenAI returned a response without a status or output.",
                provider=self.kind,
                request_id=request_id,
            )
        if status == "failed":
            error = getattr(response, "error", None)
            message = redact(str(getattr(error, "message", "") or "no details"), [self._key])
            raise AIError(
                "provider_error",
                f"OpenAI could not complete the request: {message}",
                provider=self.kind,
                request_id=request_id,
            )
        texts: list[str] = []
        refused = False
        for item in output:
            if getattr(item, "type", None) != "message":
                continue  # reasoning and other items are not part of the answer
            for part in getattr(item, "content", None) or []:
                kind = getattr(part, "type", None)
                if kind == "output_text" and isinstance(getattr(part, "text", None), str):
                    texts.append(part.text)
                elif kind == "refusal":
                    refused = True
        if status == "completed":
            raw_stop, stop_reason = "completed", "complete"
        elif status == "incomplete":
            details = getattr(response, "incomplete_details", None)
            raw_stop = getattr(details, "reason", None) or "incomplete"
            stop_reason = _INCOMPLETE.get(raw_stop, "other")
        else:
            raise AIError(
                "malformed_response",
                f"OpenAI returned an unfinished response (status {status}).",
                provider=self.kind,
                request_id=request_id,
            )
        if refused or stop_reason == "refusal":
            raise AIError(
                "refusal",
                "The model declined this request.",
                provider=self.kind,
                request_id=request_id,
            )
        text = "".join(texts)
        if not text and stop_reason == "complete":
            raise AIError(
                "malformed_response",
                "OpenAI finished without returning any text.",
                provider=self.kind,
                request_id=request_id,
            )
        return build_response(
            provider=self.kind,
            model=getattr(response, "model", None) or request.model,
            text=text,
            stop_reason=stop_reason,
            stop_reason_raw=raw_stop,
            usage=_usage(getattr(response, "usage", None)),
            request_id=request_id,
            clock=clock,
        )

    def _error(self, exc: openai.APIError, request: GenerateRequest) -> AIError:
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
            "OpenAI request failed: %s (status %s, request %s)",
            type(exc).__name__,
            status,
            request_id,
        )
        if isinstance(exc, openai.APITimeoutError):
            return AIError(
                "timeout",
                f"OpenAI did not answer within {request.timeout_seconds:g} s.",
                **common,
            )
        if isinstance(exc, openai.APIConnectionError):
            return AIError("unavailable", "Could not connect to OpenAI.", **common)
        if isinstance(exc, openai.AuthenticationError | openai.PermissionDeniedError):
            return AIError(
                "auth_failed",
                "OpenAI rejected the API key; check APP_AI_OPENAI_API_KEY.",
                **common,
            )
        if isinstance(exc, openai.RateLimitError):
            return AIError(
                "rate_limited",
                "OpenAI's rate limit was reached; try again later.",
                retry_after_seconds=retry_after_seconds(headers),
                **common,
            )
        if isinstance(exc, openai.APIStatusError) and (status or 0) >= 500:
            return AIError("unavailable", f"OpenAI is unavailable ({status}).", **common)
        if isinstance(exc, openai.APIResponseValidationError):
            return AIError("malformed_response", "OpenAI returned an invalid response.", **common)
        return AIError("provider_error", f"OpenAI error: {message}", **common)


def _usage(usage: Any) -> Usage:
    if usage is None:
        return Usage()
    raw = usage.model_dump(mode="json") if hasattr(usage, "model_dump") else {}
    input_details = getattr(usage, "input_tokens_details", None)
    output_details = getattr(usage, "output_tokens_details", None)
    return Usage(
        input_tokens=int_or_none(getattr(usage, "input_tokens", None)),
        output_tokens=int_or_none(getattr(usage, "output_tokens", None)),
        cache_read_input_tokens=int_or_none(getattr(input_details, "cached_tokens", None)),
        reasoning_tokens=int_or_none(getattr(output_details, "reasoning_tokens", None)),
        raw=raw,
    )
