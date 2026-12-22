"""Task profiles: which provider, model and limits each kind of academic task uses.

A task's profile comes from its ``APP_AI_<TASK>_*`` settings. Every value it leaves
unset falls back to the global AI configuration: ``APP_AI_PROVIDER``, then that
provider's ``APP_AI_<PROVIDER>_MODEL``, ``APP_AI_MAX_OUTPUT_TOKENS`` and
``APP_AI_TIMEOUT_SECONDS``. Resolution only reads settings; it sends nothing.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal, get_args

from app.core.config import Settings

TaskName = Literal["course_summary", "course_qa", "assignment_evaluation", "explanation"]
TASKS: tuple[TaskName, ...] = get_args(TaskName)
_MODEL_SETTING = {
    "anthropic": "ai_anthropic_model",
    "openai": "ai_openai_model",
    "fake": "ai_fake_model",
}


@dataclass(frozen=True)
class TaskProfile:
    task: TaskName
    provider: str
    model: str | None
    max_output_tokens: int
    timeout_seconds: float
    # Which values come from the task's own settings rather than the global ones.
    overrides: tuple[str, ...] = field(default=())

    def as_dict(self) -> dict[str, Any]:
        return {
            "task": self.task,
            "provider": self.provider,
            "model": self.model,
            "max_output_tokens": self.max_output_tokens,
            "timeout_seconds": self.timeout_seconds,
            "overrides": list(self.overrides),
        }


def check_task(task: str) -> TaskName:
    if task not in TASKS:
        raise ValueError(f"Unknown AI task {task!r}; expected one of {', '.join(TASKS)}.")
    return task  # type: ignore[return-value]


def resolve_profile(settings: Settings, task: str) -> TaskProfile:
    """The effective profile for ``task``. Raises ``ValueError`` for an unknown task."""
    name = check_task(task)

    def own(setting: str) -> Any:
        return getattr(settings, f"ai_{name}_{setting}")

    fields = ("provider", "model", "max_output_tokens", "timeout_seconds")
    overrides = tuple(f for f in fields if own(f) is not None)
    provider = own("provider") or settings.ai_provider
    model_setting = _MODEL_SETTING.get(provider)
    default_model = getattr(settings, model_setting) if model_setting else None
    return TaskProfile(
        task=name,
        provider=provider,
        model=own("model") or default_model,
        max_output_tokens=own("max_output_tokens") or settings.ai_max_output_tokens,
        timeout_seconds=own("timeout_seconds") or settings.ai_timeout_seconds,
        overrides=overrides,
    )
