"""A deterministic provider for tests and offline development (spec §12).

With no script it answers every request with the same text for the same input, so
results are reproducible. A script lets a test choose each reply in turn, including
any ``AIError`` (to simulate rate limits, timeouts, refusals...) or a truncated
reply. Nothing here touches the network, and every request is recorded.
"""

from __future__ import annotations

import hashlib
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass

from app.ai.base import Clock, build_response
from app.ai.types import AIError, GenerateRequest, GenerateResponse, StopReason, Usage


@dataclass(frozen=True)
class FakeReply:
    """One scripted reply. ``model`` overrides the served model (default: requested)."""

    text: str
    stop_reason: StopReason = "complete"
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None


class FakeProvider:
    kind = "fake"
    external = False

    def __init__(self, script: Iterable[FakeReply | AIError | str] = ()) -> None:
        self._script: deque[FakeReply | AIError | str] = deque(script)
        self.requests: list[GenerateRequest] = []

    def queue(self, *replies: FakeReply | AIError | str) -> None:
        self._script.extend(replies)

    def generate(self, request: GenerateRequest) -> GenerateResponse:
        clock = Clock.start()
        self.requests.append(request)
        reply = self._script.popleft() if self._script else self._default(request)
        if isinstance(reply, AIError):
            raise reply
        if isinstance(reply, str):
            reply = FakeReply(text=reply)
        text = reply.text
        stop_reason = reply.stop_reason
        if reply.output_tokens is None and _words(text) > request.max_output_tokens:
            # Behave like a real provider: stop at the limit and say so.
            text = " ".join(text.split()[: request.max_output_tokens])
            stop_reason = "max_tokens"
        return build_response(
            provider=self.kind,
            model=reply.model or request.model,
            text=text,
            stop_reason=stop_reason,
            stop_reason_raw=stop_reason,
            usage=Usage(
                input_tokens=(
                    reply.input_tokens if reply.input_tokens is not None else _input_words(request)
                ),
                output_tokens=(
                    reply.output_tokens if reply.output_tokens is not None else _words(text)
                ),
            ),
            request_id=f"fake-{len(self.requests)}",
            clock=clock,
        )

    @staticmethod
    def _default(request: GenerateRequest) -> FakeReply:
        digest = hashlib.sha256(
            "\x1f".join([request.system or "", *(m.text for m in request.messages)]).encode()
        ).hexdigest()[:12]
        return FakeReply(text=f"Fake response {digest} to: {request.messages[-1].text}")


def _words(text: str) -> int:
    return len(text.split())


def _input_words(request: GenerateRequest) -> int:
    return _words(request.system or "") + sum(_words(m.text) for m in request.messages)
