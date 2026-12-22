"""AI orchestration, task profiles and ``ai_operations`` records.

Everything runs offline: the fake provider, small in-test adapters, or the real
Anthropic SDK against ``httpx2.MockTransport``. Keys are invented test strings.
"""

from __future__ import annotations

import json
import logging
from decimal import Decimal
from pathlib import Path
from typing import Any

import anthropic
import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.ai.base import Clock, build_response
from app.ai.orchestrator import AIOrchestrator, get_ai_orchestrator
from app.ai.pricing import PriceTable, estimate_cost, load_price_table
from app.ai.providers.anthropic import AnthropicProvider
from app.ai.providers.fake import FakeProvider, FakeReply
from app.ai.service import AIService
from app.ai.tasks import TASKS, resolve_profile
from app.ai.types import AIError, GenerateRequest, GenerateResponse, Message, Usage
from app.core.config import Settings, get_settings
from app.db.session import create_db_engine
from app.main import create_app
from app.models import AIOperation

ANTHROPIC_KEY = "sk-ant-test-orchestration-0123456789"
OPENAI_KEY = "sk-test-orchestration-abcdef0123456789"
SECRET = "PRIVATE-STUDENT-ANSWER-7f3a"  # marker that must never be persisted or logged
HEADERS = {"X-Requested-With": "untitled-uni-tutor", "Origin": "http://localhost:3000"}


def settings(**values: Any) -> Settings:
    base: dict[str, Any] = {
        "env": "test",
        "ai_provider": "fake",
        "ai_allow_external": False,
        "ai_anthropic_api_key": None,
        "ai_anthropic_model": None,
        "ai_openai_api_key": None,
        "ai_openai_model": None,
        "ai_fake_model": "fake-default",
        "ai_max_output_tokens": 1000,
        "ai_timeout_seconds": 30,
        "ai_price_table_file": None,
    }
    for task in TASKS:
        for name in ("provider", "model", "max_output_tokens", "timeout_seconds"):
            base[f"ai_{task}_{name}"] = None
    base.update(values)
    return Settings(**base)


@pytest.fixture
def sessions(migrated_database_url: str):
    engine = create_db_engine(migrated_database_url)
    yield sessionmaker(bind=engine)
    engine.dispose()


def orchestrator(sessions, s: Settings, **adapters: Any) -> AIOrchestrator:
    return AIOrchestrator.from_settings(AIService(s, adapters=adapters), sessions)


def rows(sessions) -> list[AIOperation]:
    with sessions() as session:
        return list(session.scalars(select(AIOperation).order_by(AIOperation.started_at)))


def raw_dump(sessions) -> str:
    """Every stored column of every operation row, as text."""
    with sessions() as session:
        result = session.execute(text("SELECT * FROM ai_operations")).mappings().all()
    return json.dumps([dict(r) for r in result], default=str)


class NoUsageProvider:
    """An adapter whose provider reports no token usage at all."""

    kind = "fake"
    external = False

    def generate(self, request: GenerateRequest) -> GenerateResponse:
        return build_response(
            provider="fake",
            model=request.model,
            text="answer",
            stop_reason="complete",
            stop_reason_raw="complete",
            usage=Usage(),
            request_id=None,
            clock=Clock.start(),
        )


class ExplodingProvider:
    kind = "fake"
    external = False

    def generate(self, request: GenerateRequest) -> GenerateResponse:
        raise RuntimeError(f"bug while handling {request.messages[-1].text}")


def write_prices(tmp_path: Path, models: list[dict[str, Any]], **extra: Any) -> Path:
    path = tmp_path / "prices.json"
    path.write_text(
        json.dumps({"version": "test-2026-12", "currency": "USD", "models": models, **extra})
    )
    return path


FAKE_PRICE = {
    "provider": "fake",
    "model": "fake-default",
    "input_per_million": 2,
    "output_per_million": 10,
}


# ---------------------------------------------------------------- profiles


def test_every_task_uses_the_global_configuration_by_default():
    s = settings()
    for task in TASKS:
        profile = resolve_profile(s, task)
        assert (profile.provider, profile.model) == ("fake", "fake-default")
        assert (profile.max_output_tokens, profile.timeout_seconds) == (1000, 30)
        assert profile.overrides == ()


def test_task_specific_overrides():
    s = settings(
        ai_anthropic_model="anthropic-default",
        ai_openai_model="openai-default",
        ai_assignment_evaluation_provider="anthropic",
        ai_assignment_evaluation_model="anthropic-strong",
        ai_assignment_evaluation_timeout_seconds=300,
        ai_course_qa_model="fake-qa",
        ai_explanation_provider="openai",
        ai_course_summary_max_output_tokens=2500,
    )
    grading = resolve_profile(s, "assignment_evaluation")
    assert (grading.provider, grading.model, grading.timeout_seconds) == (
        "anthropic",
        "anthropic-strong",
        300,
    )
    assert grading.max_output_tokens == 1000  # not overridden: global value
    assert grading.overrides == ("provider", "model", "timeout_seconds")
    # A model-only override applies to the global provider.
    qa = resolve_profile(s, "course_qa")
    assert (qa.provider, qa.model, qa.overrides) == ("fake", "fake-qa", ("model",))
    # A provider-only override uses that provider's configured model.
    explanation = resolve_profile(s, "explanation")
    assert (explanation.provider, explanation.model) == ("openai", "openai-default")
    summary = resolve_profile(s, "course_summary")
    assert (summary.provider, summary.max_output_tokens) == ("fake", 2500)


def test_unknown_task_is_a_programming_error(sessions):
    with pytest.raises(ValueError, match="Unknown AI task"):
        resolve_profile(settings(), "grading")
    with pytest.raises(ValueError):
        orchestrator(sessions, settings()).generate("homework_help", "hi")
    assert rows(sessions) == []  # nothing recorded, nothing sent


@pytest.mark.parametrize(
    "values",
    [
        {"ai_course_qa_provider": "gemini"},
        {"ai_course_qa_max_output_tokens": 0},
        {"ai_assignment_evaluation_timeout_seconds": -1},
        {"ai_explanation_max_output_tokens": 1_000_000},
    ],
)
def test_invalid_task_configuration_is_rejected_at_startup(values):
    with pytest.raises(ValidationError):
        settings(**values)


def test_blank_task_settings_in_env_files_mean_inherit(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        "APP_AI_PROVIDER=fake\nAPP_AI_COURSE_QA_PROVIDER=\nAPP_AI_COURSE_QA_MODEL=\n"
        "APP_AI_COURSE_QA_TIMEOUT_SECONDS=\nAPP_AI_EXPLANATION_MODEL=fake-explain\n"
    )
    s = Settings(_env_file=env, env="test")
    assert resolve_profile(s, "course_qa").overrides == ()
    assert resolve_profile(s, "explanation").model == "fake-explain"


# ---------------------------------------------------------------- orchestration


def test_generate_uses_the_task_profile_and_records_success(sessions):
    fake = FakeProvider([FakeReply(text="Recursion is self-reference.", model="fake-served")])
    s = settings(ai_course_qa_model="fake-qa", ai_course_qa_max_output_tokens=200)
    result = orchestrator(sessions, s, fake=fake).generate(
        "course_qa", "What is recursion?", system="Be brief.", feature_ref="course:12"
    )
    sent = fake.requests[-1]
    assert (sent.model, sent.max_output_tokens, sent.timeout_seconds) == ("fake-qa", 200, 30)
    assert sent.system == "Be brief."

    assert result.task == "course_qa" and result.text == "Recursion is self-reference."
    assert (result.response.provider, result.response.model) == ("fake", "fake-served")
    assert result.response.usage.input_tokens == 5 and result.response.latency_ms >= 0
    assert result.cost is None  # no price table configured
    data = result.as_dict()
    assert data["operation_id"] == result.operation_id and data["cost_estimate"] is None

    [row] = rows(sessions)
    assert row.id == result.operation_id
    assert (row.task, row.feature_ref, row.outcome) == ("course_qa", "course:12", "succeeded")
    assert (row.provider_kind, row.is_local) == ("fake", True)
    assert (row.model_requested, row.model_served) == ("fake-qa", "fake-served")
    assert row.settings == {"max_output_tokens": 200, "timeout_seconds": 30.0}
    assert (row.error_kind, row.error_message) == (None, None)
    assert (row.stop_reason, row.provider_request_id) == ("complete", "fake-1")
    assert (row.input_tokens, row.output_tokens) == (5, 3)
    assert row.usage["output_tokens"] == 3
    assert (row.cost_estimate, row.cost_currency, row.price_table_version) == (None, None, None)
    assert row.finished_at >= row.started_at and row.latency_ms >= 0


def test_history_is_passed_through(sessions):
    fake = FakeProvider()
    orchestrator(sessions, settings(), fake=fake).generate(
        "explanation",
        "And then?",
        history=(Message("user", "Explain loops"), Message("assistant", "A loop repeats.")),
    )
    assert [m.role for m in fake.requests[-1].messages] == ["user", "assistant", "user"]


@pytest.mark.parametrize(
    ("values", "kind"),
    [
        ({"ai_provider": "none"}, "not_configured"),
        ({"ai_course_summary_provider": "none"}, "not_configured"),
        (
            {"ai_course_summary_provider": "openai", "ai_allow_external": True},
            "missing_credentials",
        ),
        (
            {
                "ai_course_summary_provider": "openai",
                "ai_allow_external": True,
                "ai_openai_api_key": OPENAI_KEY,
            },
            "not_configured",  # no model for openai
        ),
        (
            {
                "ai_course_summary_provider": "anthropic",
                "ai_anthropic_api_key": ANTHROPIC_KEY,
                "ai_anthropic_model": "m",
            },
            "consent_required",
        ),
    ],
)
def test_invalid_configuration_is_refused_before_sending_and_recorded(sessions, values, kind):
    built: list[str] = []

    def factory(s: Settings):
        built.append("built")
        raise AssertionError("no client may be built for a refused request")

    s = settings(**values)
    orch = AIOrchestrator.from_settings(
        AIService(s, factories={"anthropic": factory, "openai": factory}), sessions
    )
    with pytest.raises(AIError) as caught:
        orch.generate("course_summary", SECRET)
    assert caught.value.kind == kind and built == []
    [row] = rows(sessions)
    assert (row.outcome, row.error_kind) == ("failed", kind)
    assert caught.value.details["operation_id"] == row.id
    assert row.input_tokens is None and row.model_served is None
    assert SECRET not in raw_dump(sessions)


def test_a_disabled_task_does_not_affect_other_tasks(sessions):
    orch = orchestrator(sessions, settings(ai_assignment_evaluation_provider="none"))
    with pytest.raises(AIError):
        orch.generate("assignment_evaluation", "x")
    assert orch.generate("course_summary", "x").text
    assert [r.outcome for r in rows(sessions)] == ["failed", "succeeded"]


@pytest.mark.parametrize(
    "error",
    [
        AIError("rate_limited", "slow down", provider="fake", retry_after_seconds=4),
        AIError("timeout", "no answer within 30 s", provider="fake"),
        AIError("unavailable", "overloaded", provider="fake", status=529),
        AIError("refusal", "declined", provider="fake", request_id="req_9"),
        AIError("malformed_response", "not JSON", provider="fake"),
    ],
)
def test_provider_failures_are_raised_and_recorded(sessions, error):
    fake = FakeProvider([error])
    with pytest.raises(AIError) as caught:
        orchestrator(sessions, settings(), fake=fake).generate("course_qa", "q")
    assert caught.value is error  # the provider's error, unchanged apart from details
    assert caught.value.retryable == (error.kind in {"rate_limited", "timeout", "unavailable"})
    [row] = rows(sessions)
    assert (row.outcome, row.error_kind, row.provider_kind) == ("failed", error.kind, "fake")
    assert row.model_requested == "fake-default"
    assert row.provider_request_id == error.request_id
    assert len(fake.requests) == 1  # not retried by the orchestrator


def test_no_silent_fallback_to_another_provider_or_model(sessions):
    """A failing task provider is never replaced by the global or another provider."""
    calls: list[httpx2.Request] = []

    def overloaded(request: httpx2.Request) -> httpx2.Response:
        calls.append(request)
        payload = {"type": "error", "error": {"type": "overloaded_error", "message": "busy"}}
        return httpx2.Response(529, json=payload)

    client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(overloaded))
    claude = AnthropicProvider(ANTHROPIC_KEY, max_retries=0, http_client=client)
    fake = FakeProvider()  # the global provider, available and healthy
    s = settings(
        ai_allow_external=True,
        ai_anthropic_api_key=ANTHROPIC_KEY,
        ai_anthropic_model="anthropic-default",
        ai_assignment_evaluation_provider="anthropic",
        ai_assignment_evaluation_model="anthropic-strong",
    )
    orch = orchestrator(sessions, s, fake=fake, anthropic=claude)
    with pytest.raises(AIError) as caught:
        orch.generate("assignment_evaluation", "grade this")
    assert caught.value.kind == "unavailable"
    assert fake.requests == []  # the healthy global provider was not used
    assert len(calls) == 1 and json.loads(calls[0].content)["model"] == "anthropic-strong"
    [row] = rows(sessions)
    assert (row.provider_kind, row.model_requested, row.is_local) == (
        "anthropic",
        "anthropic-strong",
        False,
    )
    assert (row.error_kind, row.model_served) == ("unavailable", None)


def test_unexpected_errors_are_recorded_without_their_message(sessions):
    with pytest.raises(RuntimeError):
        orchestrator(sessions, settings(), fake=ExplodingProvider()).generate("course_qa", SECRET)
    [row] = rows(sessions)
    assert (row.error_kind, row.error_message) == (
        "provider_error",
        "Unexpected error (RuntimeError).",
    )
    assert SECRET not in raw_dump(sessions)


def test_feature_ref_is_bounded(sessions):
    with pytest.raises(ValueError):
        orchestrator(sessions, settings()).generate("course_qa", "q", feature_ref="x" * 201)
    assert rows(sessions) == []


# ---------------------------------------------------------------- usage and cost


def test_missing_usage_is_stored_as_unknown(sessions, tmp_path):
    s = settings(ai_price_table_file=write_prices(tmp_path, [FAKE_PRICE]))
    result = orchestrator(sessions, s, fake=NoUsageProvider()).generate("course_qa", "q")
    assert result.cost is None  # priced model, but no token counts: unknown, not zero
    [row] = rows(sessions)
    assert (row.input_tokens, row.output_tokens, row.cost_estimate) == (None, None, None)
    assert row.usage["input_tokens"] is None


def test_cost_is_estimated_only_from_an_explicit_price_entry(sessions, tmp_path):
    s = settings(ai_price_table_file=write_prices(tmp_path, [FAKE_PRICE]))
    orch = orchestrator(
        sessions, s, fake=FakeProvider([FakeReply("x", input_tokens=1000, output_tokens=500)])
    )
    result = orch.generate("course_qa", "q")
    # 1000 * $2/M + 500 * $10/M = $0.007
    assert result.cost is not None and result.cost.amount == pytest.approx(0.007)
    [row] = rows(sessions)
    assert row.cost_estimate == pytest.approx(0.007)
    assert (row.cost_currency, row.price_table_version) == ("USD", "test-2026-12")

    # A model the table does not list: unknown.
    other = orchestrator(
        sessions,
        settings(ai_price_table_file=s.ai_price_table_file, ai_course_qa_model="fake-unpriced"),
        fake=FakeProvider(),
    ).generate("course_qa", "q")
    assert other.cost is None


def test_cost_unknown_when_tokens_have_no_price():
    table = PriceTable.model_validate(
        {"version": "v", "currency": "USD", "models": [{**FAKE_PRICE}]}
    )
    with_cache = Usage(input_tokens=10, output_tokens=10, cache_read_input_tokens=50)
    assert estimate_cost(table, "fake", "fake-default", with_cache) is None
    assert estimate_cost(table, "fake", "fake-default", Usage(input_tokens=10)) is None
    assert estimate_cost(None, "fake", "fake-default", with_cache) is None


def test_cost_respects_each_providers_cache_accounting():
    table = PriceTable.model_validate(
        {
            "version": "v",
            "currency": "EUR",
            "models": [
                {
                    "provider": p,
                    "model": "m",
                    "input_per_million": 10,
                    "output_per_million": 20,
                    "cache_read_per_million": 1,
                    "cache_write_per_million": 12.5,
                }
                for p in ("openai", "anthropic")
            ],
        }
    )
    # OpenAI reports cached tokens as part of input_tokens.
    openai_usage = Usage(input_tokens=1000, output_tokens=100, cache_read_input_tokens=400)
    cost = estimate_cost(table, "openai", "m", openai_usage)
    expected = (600 * 10 + 400 * 1 + 100 * 20) / Decimal(1_000_000)
    assert cost is not None and cost.amount == pytest.approx(float(expected))
    assert cost.currency == "EUR"
    # Anthropic reports cache reads and writes apart from input_tokens.
    anthropic_usage = Usage(
        input_tokens=1000,
        output_tokens=100,
        cache_read_input_tokens=400,
        cache_write_input_tokens=80,
    )
    cost = estimate_cost(table, "anthropic", "m", anthropic_usage)
    expected = (1000 * 10 + 400 * 1 + 80 * Decimal("12.5") + 100 * 20) / Decimal(1_000_000)
    assert cost is not None and cost.amount == pytest.approx(float(expected))
    # Inconsistent report (cached > input): unknown.
    bad = Usage(input_tokens=10, output_tokens=1, cache_read_input_tokens=50)
    assert estimate_cost(table, "openai", "m", bad) is None


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("{not json", "not valid JSON"),
        (json.dumps({"version": "v", "currency": "usd", "models": []}), "currency"),
        (
            json.dumps(
                {
                    "version": "v",
                    "currency": "USD",
                    "models": [{**FAKE_PRICE, "input_per_million": -1}],
                }
            ),
            "input_per_million",
        ),
        (
            json.dumps({"version": "v", "currency": "USD", "models": [FAKE_PRICE, FAKE_PRICE]}),
            "only once",
        ),
        (json.dumps({"version": "v", "currency": "USD", "models": [], "extra": 1}), "extra"),
    ],
)
def test_invalid_price_tables_are_reported_and_ignored(sessions, tmp_path, content, reason):
    path = tmp_path / "prices.json"
    path.write_text(content)
    with pytest.raises(ValueError, match=reason):
        load_price_table(path)
    s = settings(ai_price_table_file=path)
    orch = orchestrator(
        sessions, s, fake=FakeProvider([FakeReply("x", input_tokens=1, output_tokens=1)])
    )
    assert orch.generate("course_qa", "q").cost is None  # request works, cost unknown
    pricing = orch.status()["pricing"]
    assert pricing["configured"] is True and pricing["loaded"] is False
    assert reason.split()[0] in pricing["error"]
    assert str(tmp_path) not in json.dumps(pricing)  # the local path is not exposed


def test_missing_price_table_file_is_reported(sessions, tmp_path):
    orch = orchestrator(sessions, settings(ai_price_table_file=tmp_path / "absent.json"))
    assert "cannot be read" in orch.status()["pricing"]["error"]


# ---------------------------------------------------------------- privacy


def test_records_and_logs_never_contain_content_or_keys(sessions, caplog):
    s = settings(
        ai_allow_external=True,
        ai_anthropic_api_key=ANTHROPIC_KEY,
        ai_openai_api_key=OPENAI_KEY,
        ai_anthropic_model="m",
    )
    fake = FakeProvider(
        [
            f"generated text echoing {SECRET}",
            AIError("provider_error", f"bad request, key {OPENAI_KEY}", provider="fake"),
        ]
    )
    orch = orchestrator(sessions, s, fake=fake)
    with caplog.at_level(logging.DEBUG):
        result = orch.generate(
            "assignment_evaluation",
            f"Student answer: {SECRET}",
            system=f"Rubric {SECRET}",
            history=(Message("user", SECRET), Message("assistant", SECRET)),
            feature_ref="submission:5",
        )
        assert SECRET in result.text  # the caller gets the answer ...
        with pytest.raises(AIError):
            orch.generate("assignment_evaluation", SECRET)
    stored = raw_dump(sessions)  # ... but the database never sees it
    for value in (SECRET, ANTHROPIC_KEY, OPENAI_KEY, "Rubric"):
        assert value not in stored
        assert value not in caplog.text
    assert "[redacted]" in rows(sessions)[1].error_message
    assert len(rows(sessions)) == 2


def test_record_survives_the_callers_rollback(sessions):
    orch = orchestrator(sessions, settings())
    with sessions() as caller:
        caller.begin()
        result = orch.generate("course_qa", "q")
        caller.rollback()
    assert [r.id for r in rows(sessions)] == [result.operation_id]


def test_database_constraints_reject_inconsistent_rows(sessions):
    clock = Clock.start()
    with sessions() as session, pytest.raises(IntegrityError):
        session.add(
            AIOperation(
                task="course_qa",
                settings={},
                started_at=clock.started_at,
                finished_at=clock.started_at,
                outcome="failed",  # but no error_kind
            )
        )
        session.commit()
    with Session(sessions.kw["bind"]) as session, pytest.raises(IntegrityError):
        session.add(
            AIOperation(
                task="course_qa",
                settings={},
                started_at=clock.started_at,
                finished_at=clock.started_at,
                outcome="succeeded",
                cost_estimate=0.1,  # without a currency
            )
        )
        session.commit()


# ---------------------------------------------------------------- status


def test_status_reports_task_profiles_and_problems_without_secrets(tmp_path):
    s = settings(
        ai_allow_external=False,
        ai_anthropic_api_key=ANTHROPIC_KEY,
        ai_anthropic_model="anthropic-default",
        ai_assignment_evaluation_provider="anthropic",
        ai_explanation_provider="none",
        ai_course_qa_model="fake-qa",
        ai_price_table_file=write_prices(tmp_path, [FAKE_PRICE]),
    )
    app = create_app(s)
    app.dependency_overrides[get_settings] = lambda: s
    app.dependency_overrides[get_ai_orchestrator] = lambda: AIOrchestrator.from_settings(
        AIService(s), None
    )
    with TestClient(app, base_url="http://localhost:8000", headers=HEADERS) as client:
        response = client.get("/api/ai/status")
    assert response.status_code == 200
    body = response.json()
    tasks = body["tasks"]
    assert set(tasks) == set(TASKS)
    assert tasks["course_summary"] == {
        "task": "course_summary",
        "provider": "fake",
        "model": "fake-default",
        "max_output_tokens": 1000,
        "timeout_seconds": 30.0,
        "overrides": [],
        "external": False,
        "ready": True,
        "problem": None,
    }
    assert tasks["course_qa"]["model"] == "fake-qa"
    assert tasks["assignment_evaluation"]["problem"] == "consent_required"
    assert tasks["assignment_evaluation"]["external"] is True
    assert tasks["explanation"]["problem"] == "not_configured"
    assert body["pricing"] == {
        "configured": True,
        "loaded": True,
        "error": None,
        "version": "test-2026-12",
        "currency": "USD",
        "models": 1,
    }
    assert ANTHROPIC_KEY not in response.text and ANTHROPIC_KEY[-6:] not in response.text
    assert str(tmp_path) not in response.text


# ---------------------------------------------------------------- migration


def test_migration_0007_keeps_existing_data(database_url):
    from alembic import command
    from sqlalchemy import inspect

    from tests.conftest import make_alembic_config

    config = make_alembic_config(database_url)
    command.upgrade(config, "0006")
    engine = create_db_engine(database_url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO audit_events (id, event_type, created_at) "
                "VALUES ('keep-me', 'example', '2026-12-01 00:00:00')"
            )
        )
    command.upgrade(config, "head")
    assert "ai_operations" in inspect(engine).get_table_names()
    command.downgrade(config, "0006")
    assert "ai_operations" not in inspect(engine).get_table_names()
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id FROM audit_events")).scalars().all() == [
            "keep-me"
        ]
    engine.dispose()
