"""AI provider foundation (D-016, docs/specs/ai-integrations.md §3, §10, §12).

The Anthropic and OpenAI adapters run their real official SDKs against an HTTP
transport mocked with ``httpx2.MockTransport``, so request shapes, response parsing
and error mapping are tested without any network access or real key. The keys
below are invented test strings.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import anthropic
import httpx2
import openai
import pytest
from fastapi.testclient import TestClient

from app.ai.base import redact
from app.ai.orchestrator import AIOrchestrator, get_ai_orchestrator
from app.ai.providers.anthropic import AnthropicProvider
from app.ai.providers.fake import FakeProvider, FakeReply
from app.ai.providers.openai import OpenAIProvider
from app.ai.service import AIService
from app.ai.types import AIError, GenerateRequest, Message
from app.core.config import Settings, get_settings
from app.main import create_app

ANTHROPIC_KEY = "sk-ant-test-0123456789abcdef"
OPENAI_KEY = "sk-test-0123456789abcdefOPENAI"
HEADERS = {"X-Requested-With": "untitled-uni-tutor", "Origin": "http://localhost:3000"}

Handler = Callable[[httpx2.Request], httpx2.Response]


class Recorder:
    """A mocked transport that answers with ``handler`` and records each request."""

    def __init__(self, handler: Handler) -> None:
        self.handler = handler
        self.requests: list[httpx2.Request] = []

    def __call__(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        return self.handler(request)

    @property
    def body(self) -> dict[str, Any]:
        return json.loads(self.requests[-1].content)


def anthropic_adapter(handler: Handler, *, retries: int = 0) -> tuple[AnthropicProvider, Recorder]:
    recorder = Recorder(handler)
    client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(recorder))
    return AnthropicProvider(ANTHROPIC_KEY, max_retries=retries, http_client=client), recorder


def openai_adapter(handler: Handler, *, retries: int = 0) -> tuple[OpenAIProvider, Recorder]:
    recorder = Recorder(handler)
    client = openai.DefaultHttpxClient(transport=httpx2.MockTransport(recorder))
    return OpenAIProvider(OPENAI_KEY, max_retries=retries, http_client=client), recorder


def request(**overrides: Any) -> GenerateRequest:
    values: dict[str, Any] = {
        "model": "model-requested",
        "messages": (Message("user", "Explain recursion in one sentence."),),
        "system": "You are a concise tutor.",
        "max_output_tokens": 256,
        "timeout_seconds": 5.0,
    }
    values.update(overrides)
    return GenerateRequest(**values)


def raise_(exc: Exception) -> Handler:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise exc.__class__(str(exc), request=request)

    return handler


def assert_timing(response) -> None:
    assert response.started_at.tzinfo is UTC
    assert response.finished_at >= response.started_at
    assert response.latency_ms >= 0


# ---------------------------------------------------------------- fake provider


def test_fake_provider_is_deterministic_and_normalized():
    fake = FakeProvider()
    first = fake.generate(request())
    again = FakeProvider().generate(request())
    other = fake.generate(request(messages=(Message("user", "Something else"),)))
    assert first.text == again.text and first.text != other.text
    assert first.text.endswith("Explain recursion in one sentence.")
    assert (first.provider, first.model, first.stop_reason) == (
        "fake",
        "model-requested",
        "complete",
    )
    assert first.usage.input_tokens == 10 and first.usage.output_tokens == len(first.text.split())
    assert first.request_id == "fake-1" and other.request_id == "fake-2"
    assert not first.truncated
    assert_timing(first)
    assert [r.messages[-1].text for r in fake.requests] == [
        "Explain recursion in one sentence.",
        "Something else",
    ]


def test_fake_provider_follows_its_script_including_errors():
    fake = FakeProvider(
        [
            "plain text",
            FakeReply(text="served elsewhere", model="model-served", output_tokens=3),
            AIError("rate_limited", "slow down", provider="fake", retry_after_seconds=2),
        ]
    )
    assert fake.generate(request()).text == "plain text"
    served = fake.generate(request())
    assert (served.model, served.usage.output_tokens) == ("model-served", 3)
    with pytest.raises(AIError) as caught:
        fake.generate(request())
    assert caught.value.kind == "rate_limited" and caught.value.retryable
    assert caught.value.retry_after_seconds == 2
    # With the script used up it answers deterministically again.
    assert fake.generate(request()).text.startswith("Fake response")


def test_fake_provider_truncates_at_the_output_limit():
    reply = FakeProvider(["one two three four five"]).generate(request(max_output_tokens=3))
    assert reply.text == "one two three"
    assert reply.stop_reason == "max_tokens" and reply.truncated


def test_requests_are_validated():
    with pytest.raises(ValueError):
        request(messages=())
    with pytest.raises(ValueError):
        request(messages=(Message("assistant", "no question"),))
    with pytest.raises(ValueError):
        request(max_output_tokens=0)
    with pytest.raises(ValueError):
        request(model=" ")


# ---------------------------------------------------------------- Anthropic


def anthropic_message(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "msg_01",
        "type": "message",
        "role": "assistant",
        "model": "model-served",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "sig"},
            {"type": "text", "text": "Recursion is "},
            {"type": "text", "text": "a function calling itself."},
        ],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {
            "input_tokens": 21,
            "output_tokens": 9,
            "cache_read_input_tokens": 4,
            "cache_creation_input_tokens": 2,
        },
    }
    body.update(overrides)
    return body


def ok(body: dict[str, Any], request_id: str = "req_123") -> Handler:
    return lambda r: httpx2.Response(200, json=body, headers={"request-id": request_id})


def anthropic_error(status: int, kind: str, message: str, **headers: str) -> Handler:
    payload = {"type": "error", "error": {"type": kind, "message": message}}
    return lambda r: httpx2.Response(status, json=payload, headers=headers)


def test_anthropic_request_and_normalized_response():
    adapter, recorder = anthropic_adapter(ok(anthropic_message()))
    response = adapter.generate(request())
    assert response.provider == "anthropic"
    assert response.model == "model-served"  # the model that served it, not the alias asked
    assert response.text == "Recursion is a function calling itself."  # thinking excluded
    assert (response.stop_reason, response.stop_reason_raw) == ("complete", "end_turn")
    assert response.request_id == "req_123"
    usage = response.usage
    assert (usage.input_tokens, usage.output_tokens) == (21, 9)
    assert (usage.cache_read_input_tokens, usage.cache_write_input_tokens) == (4, 2)
    assert usage.raw["input_tokens"] == 21
    assert_timing(response)

    sent = recorder.requests[-1]
    assert str(sent.url) == "https://api.anthropic.com/v1/messages"
    assert recorder.body == {
        "model": "model-requested",
        "max_tokens": 256,
        "system": "You are a concise tutor.",
        "messages": [{"role": "user", "content": "Explain recursion in one sentence."}],
    }
    assert ANTHROPIC_KEY in " ".join(sent.headers.values())  # sent to the provider only


def test_anthropic_history_and_no_system_prompt():
    adapter, recorder = anthropic_adapter(ok(anthropic_message()))
    adapter.generate(
        request(
            system=None,
            messages=(Message("user", "Hi"), Message("assistant", "Hello"), Message("user", "?")),
        )
    )
    assert "system" not in recorder.body
    assert [m["role"] for m in recorder.body["messages"]] == ["user", "assistant", "user"]


def test_anthropic_truncated_output_is_flagged():
    body = anthropic_message(
        stop_reason="max_tokens", content=[{"type": "text", "text": "Recursion is"}]
    )
    adapter, _ = anthropic_adapter(ok(body))
    response = adapter.generate(request())
    assert response.text == "Recursion is"
    assert response.truncated and response.stop_reason_raw == "max_tokens"


def test_anthropic_refusal_is_an_error():
    body = anthropic_message(
        stop_reason="refusal",
        content=[],
        stop_details={"type": "refusal", "category": "cyber", "explanation": None},
    )
    adapter, _ = anthropic_adapter(ok(body))
    with pytest.raises(AIError) as caught:
        adapter.generate(request())
    assert caught.value.kind == "refusal"
    assert caught.value.details["category"] == "cyber"
    assert caught.value.request_id == "req_123"


def test_anthropic_missing_credentials_never_builds_a_client():
    with pytest.raises(AIError) as caught:
        AnthropicProvider("")
    assert caught.value.kind == "missing_credentials"
    assert "APP_AI_ANTHROPIC_API_KEY" in caught.value.message


@pytest.mark.parametrize(
    ("handler", "kind"),
    [
        (lambda r: httpx2.Response(200, text="<html>oops</html>"), "malformed_response"),
        (lambda r: httpx2.Response(200, json={"unexpected": True}), "malformed_response"),
        (ok(anthropic_message(content=[])), "malformed_response"),  # finished, no text
        (ok(anthropic_message(content="text")), "malformed_response"),
    ],
)
def test_anthropic_malformed_responses(handler, kind):
    adapter, _ = anthropic_adapter(handler)
    with pytest.raises(AIError) as caught:
        adapter.generate(request())
    assert caught.value.kind == kind


@pytest.mark.parametrize(
    ("handler", "kind", "status"),
    [
        (anthropic_error(401, "authentication_error", "invalid x-api-key"), "auth_failed", 401),
        (anthropic_error(403, "permission_error", "not allowed"), "auth_failed", 403),
        (anthropic_error(500, "api_error", "internal"), "unavailable", 500),
        (anthropic_error(529, "overloaded_error", "overloaded"), "unavailable", 529),
        (anthropic_error(404, "not_found_error", "model: nope"), "provider_error", 404),
        (anthropic_error(400, "invalid_request_error", "bad"), "provider_error", 400),
        (raise_(httpx2.ConnectError("refused")), "unavailable", None),
    ],
)
def test_anthropic_errors_are_normalized(handler, kind, status):
    adapter, _ = anthropic_adapter(handler)
    with pytest.raises(AIError) as caught:
        adapter.generate(request())
    error = caught.value
    assert (error.kind, error.provider, error.provider_status) == (kind, "anthropic", status)
    assert error.code == kind and ANTHROPIC_KEY not in error.message


def test_anthropic_rate_limit_reports_retry_after():
    adapter, recorder = anthropic_adapter(
        anthropic_error(429, "rate_limit_error", "slow down", **{"retry-after": "7"})
    )
    with pytest.raises(AIError) as caught:
        adapter.generate(request())
    assert caught.value.kind == "rate_limited" and caught.value.retry_after_seconds == 7
    assert caught.value.status_code == 429 and len(recorder.requests) == 1


def test_anthropic_timeout():
    adapter, _ = anthropic_adapter(raise_(httpx2.ReadTimeout("slow")))
    with pytest.raises(AIError) as caught:
        adapter.generate(request(timeout_seconds=2.5))
    assert caught.value.kind == "timeout" and "2.5 s" in caught.value.message
    assert caught.value.retryable


def test_anthropic_uses_the_configured_retry_count():
    responses = iter(
        [
            httpx2.Response(
                529,
                json={"type": "error", "error": {"type": "overloaded_error", "message": "x"}},
                headers={"retry-after-ms": "1"},
            ),
            httpx2.Response(200, json=anthropic_message()),
        ]
    )
    adapter, recorder = anthropic_adapter(lambda r: next(responses), retries=1)
    assert adapter.generate(request()).text.startswith("Recursion")
    assert len(recorder.requests) == 2


def test_anthropic_ignores_ambient_vendor_environment(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-someone-elses-key-000000")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://attacker.example")
    adapter, recorder = anthropic_adapter(ok(anthropic_message()))
    adapter.generate(request())
    sent = recorder.requests[-1]
    assert sent.url.host == "api.anthropic.com"
    headers = " ".join(sent.headers.values())
    assert ANTHROPIC_KEY in headers and "someone-elses" not in headers


# ---------------------------------------------------------------- OpenAI


def openai_response(**overrides: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "id": "resp_01",
        "object": "response",
        "created_at": 1_800_000_000,
        "model": "model-served",
        "status": "completed",
        "output": [
            {"type": "reasoning", "id": "rs_1", "summary": []},
            {
                "type": "message",
                "id": "msg_1",
                "role": "assistant",
                "status": "completed",
                "content": [
                    {"type": "output_text", "text": "Recursion is ", "annotations": []},
                    {"type": "output_text", "text": "self-reference.", "annotations": []},
                ],
            },
        ],
        "usage": {
            "input_tokens": 30,
            "output_tokens": 12,
            "total_tokens": 42,
            "input_tokens_details": {"cached_tokens": 8},
            "output_tokens_details": {"reasoning_tokens": 5},
        },
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "error": None,
        "incomplete_details": None,
    }
    body.update(overrides)
    return body


def openai_ok(body: dict[str, Any]) -> Handler:
    return lambda r: httpx2.Response(200, json=body, headers={"x-request-id": "req_oa"})


def openai_error(status: int, message: str, **headers: str) -> Handler:
    payload = {"error": {"message": message, "type": "error", "code": None}}
    return lambda r: httpx2.Response(status, json=payload, headers=headers)


def test_openai_request_and_normalized_response():
    adapter, recorder = openai_adapter(openai_ok(openai_response()))
    response = adapter.generate(request())
    assert (response.provider, response.model) == ("openai", "model-served")
    assert response.text == "Recursion is self-reference."  # reasoning item excluded
    assert (response.stop_reason, response.stop_reason_raw) == ("complete", "completed")
    assert response.request_id == "req_oa"
    usage = response.usage
    assert (usage.input_tokens, usage.output_tokens) == (30, 12)
    assert (usage.cache_read_input_tokens, usage.reasoning_tokens) == (8, 5)
    assert usage.cache_write_input_tokens is None  # not reported, so not invented
    assert_timing(response)

    sent = recorder.requests[-1]
    assert str(sent.url) == "https://api.openai.com/v1/responses"
    assert recorder.body == {
        "model": "model-requested",
        "input": [{"role": "user", "content": "Explain recursion in one sentence."}],
        "instructions": "You are a concise tutor.",
        "max_output_tokens": 256,
        "store": False,
    }


def test_openai_truncated_output_is_flagged():
    body = openai_response(status="incomplete", incomplete_details={"reason": "max_output_tokens"})
    adapter, _ = openai_adapter(openai_ok(body))
    response = adapter.generate(request())
    assert response.truncated and response.stop_reason_raw == "max_output_tokens"


@pytest.mark.parametrize(
    "body",
    [
        openai_response(status="incomplete", incomplete_details={"reason": "content_filter"}),
        openai_response(
            output=[
                {
                    "type": "message",
                    "id": "m",
                    "role": "assistant",
                    "status": "completed",
                    "content": [{"type": "refusal", "refusal": "I can't help with that."}],
                }
            ]
        ),
    ],
)
def test_openai_refusals_are_errors(body):
    adapter, _ = openai_adapter(openai_ok(body))
    with pytest.raises(AIError) as caught:
        adapter.generate(request())
    assert caught.value.kind == "refusal"


def test_openai_missing_credentials_never_builds_a_client():
    with pytest.raises(AIError) as caught:
        OpenAIProvider("")
    assert caught.value.kind == "missing_credentials"
    assert "APP_AI_OPENAI_API_KEY" in caught.value.message


@pytest.mark.parametrize(
    ("handler", "kind"),
    [
        (lambda r: httpx2.Response(200, text="not json at all"), "malformed_response"),
        (lambda r: httpx2.Response(200, json={"unexpected": True}), "malformed_response"),
        (openai_ok(openai_response(output=[])), "malformed_response"),
        (openai_ok(openai_response(status="in_progress")), "malformed_response"),
        (
            openai_ok(openai_response(status="failed", error={"code": "x", "message": "boom"})),
            "provider_error",
        ),
    ],
)
def test_openai_malformed_and_failed_responses(handler, kind):
    adapter, _ = openai_adapter(handler)
    with pytest.raises(AIError) as caught:
        adapter.generate(request())
    assert caught.value.kind == kind


@pytest.mark.parametrize(
    ("handler", "kind", "status"),
    [
        (openai_error(401, f"Incorrect API key provided: {OPENAI_KEY}"), "auth_failed", 401),
        (openai_error(500, "server"), "unavailable", 500),
        (openai_error(503, "busy"), "unavailable", 503),
        (openai_error(404, f"The model does not exist; key {OPENAI_KEY}"), "provider_error", 404),
        (raise_(httpx2.ConnectError("refused")), "unavailable", None),
    ],
)
def test_openai_errors_are_normalized_and_redacted(handler, kind, status):
    adapter, _ = openai_adapter(handler)
    with pytest.raises(AIError) as caught:
        adapter.generate(request())
    error = caught.value
    assert (error.kind, error.provider_status) == (kind, status)
    assert OPENAI_KEY not in error.message and OPENAI_KEY not in json.dumps(error.details)


def test_openai_rate_limit_and_timeout():
    adapter, _ = openai_adapter(openai_error(429, "rate limited", **{"retry-after": "3"}))
    with pytest.raises(AIError) as caught:
        adapter.generate(request())
    assert caught.value.kind == "rate_limited" and caught.value.retry_after_seconds == 3
    adapter, _ = openai_adapter(raise_(httpx2.ReadTimeout("slow")))
    with pytest.raises(AIError) as caught:
        adapter.generate(request())
    assert caught.value.kind == "timeout"


def test_openai_ignores_ambient_vendor_environment(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-someone-elses-key-0000000")
    monkeypatch.setenv("OPENAI_BASE_URL", "https://attacker.example/v1")
    adapter, recorder = openai_adapter(openai_ok(openai_response()))
    adapter.generate(request())
    sent = recorder.requests[-1]
    assert sent.url.host == "api.openai.com"
    assert sent.headers["authorization"] == f"Bearer {OPENAI_KEY}"


# ---------------------------------------------------------------- service


def settings(**values: Any) -> Settings:
    base: dict[str, Any] = {
        "env": "test",
        "ai_provider": "none",
        "ai_allow_external": False,
        "ai_anthropic_api_key": None,
        "ai_anthropic_model": None,
        "ai_openai_api_key": None,
        "ai_openai_model": None,
    }
    base.update(values)
    return Settings(**base)


def test_no_provider_means_not_configured():
    with pytest.raises(AIError) as caught:
        AIService(settings()).generate_text("Hello")
    assert caught.value.kind == "not_configured" and caught.value.status_code == 409


def test_external_providers_are_off_by_default_and_send_nothing():
    built: list[str] = []

    def factory(s: Settings):
        built.append("anthropic")
        raise AssertionError("must not be built while external AI is off")

    service = AIService(
        settings(
            ai_provider="anthropic", ai_anthropic_api_key=ANTHROPIC_KEY, ai_anthropic_model="m"
        ),
        factories={"anthropic": factory},
    )
    with pytest.raises(AIError) as caught:
        service.generate_text("Hello")
    assert caught.value.kind == "consent_required" and built == []
    assert Settings(env="test").ai_allow_external is False  # the shipped default


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_missing_key_and_missing_model(provider):
    no_key = AIService(
        settings(ai_provider=provider, ai_allow_external=True, **{f"ai_{provider}_model": "m"})
    )
    with pytest.raises(AIError) as caught:
        no_key.generate_text("Hello")
    assert caught.value.kind == "missing_credentials"
    no_model = AIService(
        settings(
            ai_provider=provider,
            ai_allow_external=True,
            **{f"ai_{provider}_api_key": "sk-test-value-123456"},
        )
    )
    with pytest.raises(AIError) as caught:
        no_model.generate_text("Hello")
    assert caught.value.kind == "not_configured"
    assert f"APP_AI_{provider.upper()}_MODEL" in caught.value.message


def test_blank_values_in_env_files_count_as_unset():
    s = settings(ai_openai_api_key="  ", ai_openai_model="")
    assert s.ai_openai_api_key is None and s.ai_openai_model is None


def test_service_applies_configured_defaults_and_overrides():
    fake = FakeProvider()
    service = AIService(
        settings(
            ai_provider="fake",
            ai_fake_model="fake-default",
            ai_max_output_tokens=123,
            ai_timeout_seconds=9,
        ),
        adapters={"fake": fake},
    )
    first = service.generate_text("Hi", system="Be brief.")
    sent = fake.requests[-1]
    assert (sent.model, sent.max_output_tokens, sent.timeout_seconds) == ("fake-default", 123, 9)
    assert sent.system == "Be brief." and first.provider == "fake"
    service.generate_text(
        "Again",
        history=(Message("user", "Hi"), Message("assistant", "Hello")),
        model="fake-other",
        max_output_tokens=7,
        timeout_seconds=1.5,
    )
    sent = fake.requests[-1]
    assert (sent.model, sent.max_output_tokens, sent.timeout_seconds) == ("fake-other", 7, 1.5)
    assert [m.role for m in sent.messages] == ["user", "assistant", "user"]


def test_configured_external_provider_is_used_through_injection():
    adapter, recorder = anthropic_adapter(ok(anthropic_message()))
    service = AIService(
        settings(
            ai_provider="anthropic",
            ai_allow_external=True,
            ai_anthropic_api_key=ANTHROPIC_KEY,
            ai_anthropic_model="configured-model",
        ),
        adapters={"anthropic": adapter},
    )
    response = service.generate_text("Hi")
    assert response.text.startswith("Recursion")
    assert recorder.body["model"] == "configured-model"


def test_default_factories_build_real_adapters_from_settings():
    service = AIService(
        settings(
            ai_provider="openai",
            ai_allow_external=True,
            ai_openai_api_key=OPENAI_KEY,
            ai_openai_model="m",
        )
    )
    assert isinstance(service._adapter("openai", None), OpenAIProvider)  # built, nothing sent


# ---------------------------------------------------------------- secrets


def test_keys_never_appear_in_settings_repr_status_logs_or_errors(caplog):
    s = settings(
        ai_provider="openai",
        ai_allow_external=True,
        ai_openai_api_key=OPENAI_KEY,
        ai_openai_model="m",
        ai_anthropic_api_key=ANTHROPIC_KEY,
    )
    assert OPENAI_KEY not in repr(s) and ANTHROPIC_KEY not in repr(s)
    adapter, _ = openai_adapter(openai_error(401, f"Incorrect API key provided: {OPENAI_KEY}"))
    service = AIService(s, adapters={"openai": adapter})
    with caplog.at_level(logging.DEBUG), pytest.raises(AIError) as caught:
        service.generate_text("Hello")
    status = json.dumps(service.status())
    for text in (caplog.text, status, str(caught.value), json.dumps(caught.value.details)):
        assert OPENAI_KEY not in text and ANTHROPIC_KEY not in text
    assert service.status()["providers"]["openai"]["key_set"] is True


def test_redact_removes_known_and_key_shaped_values():
    text = f"key {OPENAI_KEY} and sk-proj-ABCDEFGHIJKLMNOP and secret-value"
    cleaned = redact(text, ["secret-value"])
    assert OPENAI_KEY not in cleaned and "sk-proj-ABCDEFGH" not in cleaned
    assert "secret-value" not in cleaned
    assert len(redact("x" * 2000)) == 500


def test_status_endpoint_reports_configuration_without_keys():
    s = settings(
        ai_provider="anthropic",
        ai_allow_external=True,
        ai_anthropic_api_key=ANTHROPIC_KEY,
        ai_anthropic_model="claude-model",
    )
    app = create_app(s)
    app.dependency_overrides[get_settings] = lambda: s
    app.dependency_overrides[get_ai_orchestrator] = lambda: AIOrchestrator(AIService(s), None)
    with TestClient(app, base_url="http://localhost:8000", headers=HEADERS) as client:
        response = client.get("/api/ai/status")
    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "anthropic" and body["model"] == "claude-model"
    assert body["ready"] is True and body["allow_external"] is True
    assert body["providers"]["anthropic"]["key_set"] is True
    assert body["providers"]["openai"]["key_set"] is False
    assert ANTHROPIC_KEY not in response.text and ANTHROPIC_KEY[-4:] not in response.text


def test_ai_errors_reach_the_api_in_the_standard_error_shape():
    s = settings()
    app = create_app(s)

    @app.get("/api/test-ai")
    def call() -> dict[str, str]:
        AIService(s).generate_text("Hello")
        return {}

    with TestClient(
        app, base_url="http://localhost:8000", headers=HEADERS, raise_server_exceptions=False
    ) as client:
        response = client.get("/api/test-ai")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "not_configured"


def test_response_serialization_is_complete():
    response = FakeProvider(["Hi"]).generate(request())
    data = response.as_dict()
    assert set(data) == {
        "provider",
        "model",
        "text",
        "stop_reason",
        "stop_reason_raw",
        "truncated",
        "usage",
        "request_id",
        "started_at",
        "finished_at",
        "latency_ms",
    }
    assert datetime.fromisoformat(data["started_at"]).tzinfo is not None
