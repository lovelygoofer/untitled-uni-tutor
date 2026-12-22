"""The AI service: chooses provider, model and limits from configuration.

Product features call ``AIService.generate_text`` and never import a vendor SDK or
read provider settings themselves. Tests inject adapters (usually ``FakeProvider``)
through the constructor or by overriding ``get_ai_service``; nothing then touches
the network.

Rules applied here, before any request is sent:

* no provider chosen (``APP_AI_PROVIDER=none``, the default): ``not_configured``;
* an external provider while ``APP_AI_ALLOW_EXTERNAL`` is false: ``consent_required``
  (D-016 A3, external AI is off by default);
* no model for the provider: ``not_configured``; no key: ``missing_credentials``.

There is no fallback to another provider or model (D-016 A7).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import lru_cache
from typing import Any

from app.ai.base import ProviderAdapter
from app.ai.providers.fake import FakeProvider
from app.ai.types import AIError, GenerateRequest, GenerateResponse, Message
from app.core.config import Settings, get_settings

EXTERNAL_PROVIDERS = frozenset({"anthropic", "openai"})
_MODEL_SETTING = {
    "anthropic": "APP_AI_ANTHROPIC_MODEL",
    "openai": "APP_AI_OPENAI_MODEL",
    "fake": "APP_AI_FAKE_MODEL",
}

AdapterFactory = Callable[[Settings], ProviderAdapter]


def _anthropic(settings: Settings) -> ProviderAdapter:
    from app.ai.providers.anthropic import AnthropicProvider

    key = settings.ai_anthropic_api_key
    return AnthropicProvider(
        key.get_secret_value() if key else "", max_retries=settings.ai_max_retries
    )


def _openai(settings: Settings) -> ProviderAdapter:
    from app.ai.providers.openai import OpenAIProvider

    key = settings.ai_openai_api_key
    return OpenAIProvider(
        key.get_secret_value() if key else "", max_retries=settings.ai_max_retries
    )


DEFAULT_FACTORIES: dict[str, AdapterFactory] = {
    "fake": lambda settings: FakeProvider(),
    "anthropic": _anthropic,
    "openai": _openai,
}


class AIService:
    def __init__(
        self,
        settings: Settings,
        *,
        adapters: Mapping[str, ProviderAdapter] | None = None,
        factories: Mapping[str, AdapterFactory] | None = None,
    ) -> None:
        self.settings = settings
        self._adapters: dict[str, ProviderAdapter] = dict(adapters or {})
        self._factories = {**DEFAULT_FACTORIES, **(factories or {})}

    # -- public ----------------------------------------------------------------

    def generate_text(
        self,
        user: str,
        *,
        system: str | None = None,
        history: tuple[Message, ...] = (),
        provider: str | None = None,
        model: str | None = None,
        max_output_tokens: int | None = None,
        timeout_seconds: float | None = None,
    ) -> GenerateResponse:
        """Generate text with the configured (or the given) provider and model.

        Raises ``AIError`` for every failure, including configuration problems.
        """
        kind = provider or self.settings.ai_provider
        adapter = self._adapter(kind, model)
        request = GenerateRequest(
            model=model or self.default_model(kind) or "",
            messages=(*history, Message("user", user)),
            system=system,
            max_output_tokens=max_output_tokens or self.settings.ai_max_output_tokens,
            timeout_seconds=timeout_seconds or self.settings.ai_timeout_seconds,
        )
        return adapter.generate(request)

    def status(self) -> dict[str, Any]:
        """What is configured, for display. Never includes a key or part of one."""
        s = self.settings
        return {
            "provider": s.ai_provider,
            "model": self.default_model(s.ai_provider),
            "allow_external": s.ai_allow_external,
            "ready": self._ready(),
            "providers": {
                "anthropic": {
                    "external": True,
                    "key_set": s.ai_anthropic_api_key is not None,
                    "model": s.ai_anthropic_model,
                },
                "openai": {
                    "external": True,
                    "key_set": s.ai_openai_api_key is not None,
                    "model": s.ai_openai_model,
                },
                "fake": {"external": False, "key_set": None, "model": s.ai_fake_model},
            },
        }

    def default_model(self, kind: str) -> str | None:
        """The model configured for a provider (``APP_AI_<PROVIDER>_MODEL``)."""
        return {
            "anthropic": self.settings.ai_anthropic_model,
            "openai": self.settings.ai_openai_model,
            "fake": self.settings.ai_fake_model,
        }.get(kind)

    def check(self, kind: str, model: str | None = None) -> AIError | None:
        """Why a request to ``kind`` with ``model`` would be refused, or ``None``.

        Nothing is sent and no SDK client is built. ``model=None`` means the
        provider's default model. ``generate_text`` applies the same checks.
        """
        if kind == "none":
            return AIError(
                "not_configured",
                "No AI provider is configured. Set APP_AI_PROVIDER (see docs/AI.md).",
            )
        if kind not in self._factories and kind not in self._adapters:
            return AIError("not_configured", f"Unknown AI provider {kind!r}.", provider=kind)
        if kind in EXTERNAL_PROVIDERS and not self.settings.ai_allow_external:
            return AIError(
                "consent_required",
                f"External AI is turned off, so nothing is sent to {kind}. "
                "Set APP_AI_ALLOW_EXTERNAL=true to allow it.",
                provider=kind,
            )
        if (
            kind in EXTERNAL_PROVIDERS
            and kind not in self._adapters
            and getattr(self.settings, f"ai_{kind}_api_key") is None
        ):
            return AIError(
                "missing_credentials",
                f"No {kind} API key is set (APP_AI_{kind.upper()}_API_KEY).",
                provider=kind,
            )
        if not (model or self.default_model(kind)):
            return AIError(
                "not_configured",
                f"No model is configured for {kind}. Set {_MODEL_SETTING[kind]}.",
                provider=kind,
            )
        return None

    # -- resolution ------------------------------------------------------------

    def _adapter(self, kind: str, model: str | None) -> ProviderAdapter:
        problem = self.check(kind, model)
        if problem is not None:
            raise problem
        if kind not in self._adapters:
            self._adapters[kind] = self._factories[kind](self.settings)
        return self._adapters[kind]

    def _ready(self) -> bool:
        return self.check(self.settings.ai_provider) is None


@lru_cache
def get_ai_service() -> AIService:
    """The application's AI service; override this dependency in tests."""
    return AIService(get_settings())
