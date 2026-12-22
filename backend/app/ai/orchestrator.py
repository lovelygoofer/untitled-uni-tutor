"""AI orchestration: one entry point for every academic AI task.

``AIOrchestrator.generate(task, user, ...)``:

1. resolves the task's profile (``app/ai/tasks.py``);
2. validates it with ``AIService.check`` before anything is sent;
3. calls ``AIService.generate_text`` with exactly that provider, model and limits;
4. records one ``ai_operations`` row, whether the request succeeded or failed;
5. returns a ``TaskResult`` or raises the ``AIError``, which then carries the
   operation's ID in ``details["operation_id"]``.

A failed request is never retried with another provider or model (D-016 A7). The
SDK's own retries (``APP_AI_MAX_RETRIES``) repeat the same request to the same
model only.

Operation rows hold metadata only. Prompts, history, system instructions and
generated text are never written to the database or to logs.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from sqlalchemy.orm import Session

from app.ai.base import Clock, redact
from app.ai.pricing import CostEstimate, PriceTable, estimate_cost, load_price_table
from app.ai.service import EXTERNAL_PROVIDERS, AIService, get_ai_service
from app.ai.tasks import TASKS, TaskName, TaskProfile, check_task, resolve_profile
from app.ai.types import AIError, GenerateResponse, Message
from app.core.config import Settings
from app.db.session import get_session_factory
from app.models import AIOperation

logger = logging.getLogger(__name__)

MAX_FEATURE_REF_LENGTH = 200
MAX_ERROR_MESSAGE_LENGTH = 300


@dataclass(frozen=True)
class TaskResult:
    task: TaskName
    operation_id: str
    response: GenerateResponse
    cost: CostEstimate | None

    @property
    def text(self) -> str:
        return self.response.text

    def as_dict(self) -> dict[str, Any]:
        return {
            "task": self.task,
            "operation_id": self.operation_id,
            **self.response.as_dict(),
            "cost_estimate": self.cost.amount if self.cost else None,
            "cost_currency": self.cost.currency if self.cost else None,
            "price_table_version": self.cost.price_table_version if self.cost else None,
        }


class AIOrchestrator:
    def __init__(
        self,
        service: AIService,
        session_factory: Callable[[], Session],
        *,
        price_table: PriceTable | None = None,
        price_table_error: str | None = None,
    ) -> None:
        self.service = service
        self.settings: Settings = service.settings
        self._session_factory = session_factory
        self.price_table = price_table
        self.price_table_error = price_table_error

    @classmethod
    def from_settings(
        cls, service: AIService, session_factory: Callable[[], Session]
    ) -> AIOrchestrator:
        """Build with the price table named in settings, if any.

        A table that cannot be loaded is reported by ``status()`` and logged, and
        every cost is then unknown; requests themselves are not blocked by it.
        """
        path = service.settings.resolved_ai_price_table_file
        table = error = None
        if path is not None:
            try:
                table = load_price_table(path)
            except ValueError as exc:
                error = str(exc)
                logger.warning("AI price table not used: %s", error)
        return cls(service, session_factory, price_table=table, price_table_error=error)

    # -- public ----------------------------------------------------------------

    def profile(self, task: str) -> TaskProfile:
        return resolve_profile(self.settings, task)

    def generate(
        self,
        task: str,
        user: str,
        *,
        system: str | None = None,
        history: tuple[Message, ...] = (),
        feature_ref: str | None = None,
    ) -> TaskResult:
        """Run ``task`` with its profile. Raises ``AIError``; every call is recorded.

        ``ValueError`` (an unknown task or an over-long ``feature_ref``) is a
        programming error and is raised before anything is recorded or sent.
        """
        name = check_task(task)
        if feature_ref is not None and len(feature_ref) > MAX_FEATURE_REF_LENGTH:
            raise ValueError(f"feature_ref is longer than {MAX_FEATURE_REF_LENGTH} characters.")
        profile = self.profile(name)
        clock = Clock.start()
        try:
            problem = self.service.check(profile.provider, profile.model)
            if problem is not None:
                raise problem
            response = self.service.generate_text(
                user,
                system=system,
                history=history,
                provider=profile.provider,
                model=profile.model,
                max_output_tokens=profile.max_output_tokens,
                timeout_seconds=profile.timeout_seconds,
            )
        except AIError as error:
            operation_id = self._record_failure(profile, feature_ref, clock, error)
            error.details["operation_id"] = operation_id
            raise
        except Exception as exc:
            # A bug or an unexpected library error: record it without its message,
            # which could quote request content, and let it propagate.
            self._record_failure(
                profile,
                feature_ref,
                clock,
                AIError(
                    "provider_error",
                    f"Unexpected error ({type(exc).__name__}).",
                    provider=profile.provider,
                ),
            )
            raise
        cost = estimate_cost(self.price_table, response.provider, response.model, response.usage)
        operation_id = self._record_success(profile, feature_ref, response, cost)
        return TaskResult(task=name, operation_id=operation_id, response=response, cost=cost)

    def status(self) -> dict[str, Any]:
        """Safe configuration metadata: no keys, paths or request content."""
        tasks = {}
        for task in TASKS:
            profile = self.profile(task)
            problem = self.service.check(profile.provider, profile.model)
            tasks[task] = {
                **profile.as_dict(),
                "external": profile.provider in EXTERNAL_PROVIDERS,
                "ready": problem is None,
                "problem": None if problem is None else problem.kind,
            }
        table = self.price_table
        return {
            **self.service.status(),
            "tasks": tasks,
            "pricing": {
                "configured": self.settings.ai_price_table_file is not None,
                "loaded": table is not None,
                "error": self.price_table_error,
                "version": table.version if table else None,
                "currency": table.currency if table else None,
                "models": len(table.models) if table else 0,
            },
        }

    # -- records ---------------------------------------------------------------

    def _base_row(self, profile: TaskProfile, feature_ref: str | None) -> dict[str, Any]:
        return {
            "task": profile.task,
            "feature_ref": feature_ref,
            "provider_kind": None if profile.provider == "none" else profile.provider,
            "is_local": None
            if profile.provider == "none"
            else profile.provider not in EXTERNAL_PROVIDERS,
            "model_requested": profile.model,
            "settings": {
                "max_output_tokens": profile.max_output_tokens,
                "timeout_seconds": profile.timeout_seconds,
            },
        }

    def _record_failure(
        self, profile: TaskProfile, feature_ref: str | None, clock: Clock, error: AIError
    ) -> str:
        finished_at, latency_ms = clock.finish()
        return self._save(
            AIOperation(
                **self._base_row(profile, feature_ref),
                started_at=clock.started_at,
                finished_at=finished_at,
                latency_ms=latency_ms,
                outcome="failed",
                error_kind=error.kind,
                error_message=self._safe_message(error.message),
                provider_request_id=error.request_id,
            )
        )

    def _record_success(
        self,
        profile: TaskProfile,
        feature_ref: str | None,
        response: GenerateResponse,
        cost: CostEstimate | None,
    ) -> str:
        return self._save(
            AIOperation(
                **self._base_row(profile, feature_ref),
                model_served=response.model,
                started_at=response.started_at,
                finished_at=response.finished_at,
                latency_ms=response.latency_ms,
                outcome="succeeded",
                stop_reason=response.stop_reason,
                stop_reason_raw=response.stop_reason_raw,
                provider_request_id=response.request_id,
                input_tokens=response.usage.input_tokens,
                output_tokens=response.usage.output_tokens,
                usage=response.usage.as_dict(),
                cost_estimate=cost.amount if cost else None,
                cost_currency=cost.currency if cost else None,
                price_table_version=cost.price_table_version if cost else None,
            )
        )

    def _safe_message(self, message: str) -> str:
        keys = [
            key.get_secret_value()
            for key in (self.settings.ai_anthropic_api_key, self.settings.ai_openai_api_key)
            if key is not None
        ]
        return redact(message, keys)[:MAX_ERROR_MESSAGE_LENGTH]

    def _save(self, row: AIOperation) -> str:
        # Its own session and transaction, so the record survives even when the
        # calling feature rolls its own work back.
        with self._session_factory() as session:
            session.add(row)
            session.commit()
            return row.id


@lru_cache
def get_ai_orchestrator() -> AIOrchestrator:
    """The application's orchestrator; override this dependency in tests."""
    return AIOrchestrator.from_settings(get_ai_service(), get_session_factory())
