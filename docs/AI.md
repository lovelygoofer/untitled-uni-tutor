# AI providers

This is the provider foundation from [the AI integrations spec](specs/ai-integrations.md) and decision D-016. It sends plain text generation requests to Anthropic or OpenAI through their official SDKs, or to a deterministic fake provider. No feature uses it yet: summaries, course Q&A and grading come later and will call this layer rather than any vendor SDK.

AI is **off by default**. With no provider configured, everything else in the app works exactly as before.

## Configure a provider locally

All settings go in the repository-root `.env` (copy `.env.example`). That file is git-ignored; never commit it. Restart the backend after changing it.

**Anthropic**

```dotenv
APP_AI_PROVIDER=anthropic
APP_AI_ALLOW_EXTERNAL=true
APP_AI_ANTHROPIC_API_KEY=<your key>
APP_AI_ANTHROPIC_MODEL=claude-opus-5-5
```

**OpenAI**

```dotenv
APP_AI_PROVIDER=openai
APP_AI_ALLOW_EXTERNAL=true
APP_AI_OPENAI_API_KEY=<your key>
APP_AI_OPENAI_MODEL=<a model ID your account can use>
```

**Offline (no key, no network)**

```dotenv
APP_AI_PROVIDER=fake
```

The variables can also be set in the environment of the process that starts the backend, which takes priority over `.env`.

Check the result with `GET http://127.0.0.1:8000/api/ai/status`, sent with the local API headers described in [API.md](API.md#local-api-security-u5). It reports the provider, the model, whether external AI is allowed, `ready`, and whether each key is set. It never returns a key or any part of one.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `APP_AI_PROVIDER` | `none` | `none`, `fake`, `anthropic` or `openai`. |
| `APP_AI_ALLOW_EXTERNAL` | `false` | Must be `true` before anything is sent to Anthropic or OpenAI (D-016 A3). The fake provider ignores it. |
| `APP_AI_ANTHROPIC_API_KEY`, `APP_AI_OPENAI_API_KEY` | unset | Provider keys. An empty value counts as unset. |
| `APP_AI_ANTHROPIC_MODEL`, `APP_AI_OPENAI_MODEL`, `APP_AI_FAKE_MODEL` | unset, unset, `fake-model` | Model IDs. They are configuration rather than code because model names change; there is no built-in default for external providers. |
| `APP_AI_MAX_OUTPUT_TOKENS` | `4096` | Maximum output tokens per request (at most 64000). |
| `APP_AI_TIMEOUT_SECONDS` | `60` | Timeout for each attempt. |
| `APP_AI_MAX_RETRIES` | `2` | Extra attempts the official SDK makes for rate limits, timeouts and 5xx errors, with backoff. `0` disables retries. |

## How keys are protected

- Keys are read only from `.env` or the process environment, into `SecretStr` settings that do not print their value. They are not stored in SQLite, returned by any endpoint, sent to the frontend, or logged.
- The adapters always pass the key and the official endpoint to the SDK explicitly. Vendor variables such as `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL`, `OPENAI_API_KEY` or `OPENAI_BASE_URL`, and saved vendor CLI profiles, are therefore never used. Only this application's settings decide which key is sent and where it goes. Custom endpoints are not configurable yet.
- Provider error messages are redacted before they reach logs or errors: the configured key and anything shaped like an API key are replaced with `[redacted]`. This matters because OpenAI, for example, can echo a wrong key in its 401 message.
- OpenAI requests use `store=False`, so OpenAI does not keep the conversation for later retrieval (D-016 A6).

## For developers

```python
from app.ai.service import get_ai_service

response = get_ai_service().generate_text(
    "Explain recursion in one sentence.",
    system="You are a concise tutor.",
    max_output_tokens=200,  # optional; defaults come from settings
)
response.text, response.model, response.usage.input_tokens, response.latency_ms
```

- `app/ai/types.py` holds the provider-neutral types. `GenerateRequest` takes system instructions, messages, the model, the output limit and a timeout. `GenerateResponse` returns the provider, the model that actually served the request, the text, a normalized `stop_reason` and the raw one, `usage` (input, output, cache-read, cache-write and reasoning tokens when reported, plus the raw usage object), the provider's request ID, `started_at`/`finished_at` (UTC) and `latency_ms`.
- `stop_reason == "max_tokens"` (`response.truncated`) means the text was cut off at the limit. It is returned as is, so callers must not treat it as a finished answer.
- Every failure raises `AIError` with one `kind`. Its HTTP status and error code apply if a route lets it through.

  | `kind` | When | Status |
  |---|---|---|
  | `not_configured` | No provider, unknown provider, or no model set | 409 |
  | `consent_required` | External provider while `APP_AI_ALLOW_EXTERNAL=false`; nothing is sent | 403 |
  | `missing_credentials` | The provider needs a key and none is set; nothing is sent | 409 |
  | `auth_failed` | The provider rejected the key (401/403) | 502 |
  | `rate_limited` | 429 after retries; `retry_after_seconds` when the provider sent one | 429 |
  | `timeout` | No response within the timeout | 504 |
  | `unavailable` | Connection failure, 5xx or overloaded | 503 |
  | `refusal` | The model declined (a refusal stop reason or refusal content) | 422 |
  | `malformed_response` | Not JSON, wrong shape, unfinished status, or finished with no text | 502 |
  | `provider_error` | Any other provider error, such as an unknown model (400/404) | 502 |

  `missing_credentials` refines the spec's `auth_failed`, so a key that was never set can be told apart from one that was rejected.
- There is no automatic fallback to another provider or model (D-016 A7). Anthropic's provider-side refusal fallbacks are deliberately not enabled for the same reason.
- **Tests** never touch the network. Inject `FakeProvider` (scripted replies, scripted `AIError`s, truncation) through `AIService(settings, adapters={"fake": fake})` or by overriding the `get_ai_service` dependency. The adapter tests run the real SDKs against `httpx2.MockTransport` (`tests/test_ai_providers.py`).

## Not implemented yet

These parts of the spec come later, in its implementation order:

- the OS credential store (`keyring`, preferred by A4);
- per-task model profiles and routes, and the settings UI;
- consent per data category;
- the `ai_operations` records, cost estimates and the usage page;
- structured output, vision and PDF input, streaming, cancellation, token counting and capability checks;
- prompt templates and grounding.
