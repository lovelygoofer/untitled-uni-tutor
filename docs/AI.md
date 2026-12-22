# AI providers

This is the AI layer from [the AI integrations spec](specs/ai-integrations.md) and decision D-016. It sends plain text generation requests to Anthropic or OpenAI through their official SDKs, or to a deterministic fake provider. Each academic task can use its own provider, model and limits, and every request is recorded as an `ai_operations` metadata row. No feature uses it yet: summaries, course Q&A and grading come later and will call the orchestrator rather than any vendor SDK.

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

## Task profiles

Every request belongs to one task: `course_summary`, `course_qa`, `assignment_evaluation` or `explanation`. Each task has its own optional settings; anything you leave unset uses the global setting above.

| Variable (replace `<TASK>` with `COURSE_SUMMARY`, `COURSE_QA`, `ASSIGNMENT_EVALUATION` or `EXPLANATION`) | When unset |
|---|---|
| `APP_AI_<TASK>_PROVIDER` | `APP_AI_PROVIDER`. Set it to `none` to switch AI off for this task only. |
| `APP_AI_<TASK>_MODEL` | The task's provider's model (`APP_AI_ANTHROPIC_MODEL`, `APP_AI_OPENAI_MODEL` or `APP_AI_FAKE_MODEL`). |
| `APP_AI_<TASK>_MAX_OUTPUT_TOKENS` | `APP_AI_MAX_OUTPUT_TOKENS` |
| `APP_AI_<TASK>_TIMEOUT_SECONDS` | `APP_AI_TIMEOUT_SECONDS` |

For example, to grade with a stronger Anthropic model and a longer timeout while everything else uses the global provider:

```dotenv
APP_AI_ASSIGNMENT_EVALUATION_PROVIDER=anthropic
APP_AI_ASSIGNMENT_EVALUATION_MODEL=claude-opus-5-5
APP_AI_ASSIGNMENT_EVALUATION_TIMEOUT_SECONDS=300
```

A task that uses an external provider still needs `APP_AI_ALLOW_EXTERNAL=true` and that provider's key. Invalid values (an unknown provider, a limit of 0, a timeout over 900 s) stop the backend at startup with a clear message. `GET /api/ai/status` shows each task's resolved profile, which values are task overrides, and whether the task is ready or why not (`not_configured`, `consent_required`, `missing_credentials`).

## Operation records

Every request made through the orchestrator, successful or not, adds one row to the `ai_operations` table. A row holds:

- the task and an optional reference to what it belongs to (for example `course:12`);
- the provider, whether it is local, and the model requested and served;
- the output limit and timeout used;
- start and finish time (UTC), duration, and `succeeded` or `failed`;
- the normalized error kind with a short redacted message;
- the stop reason, the provider's request ID, and input and output tokens with the full normalized usage;
- the cost estimate when one is possible (below).

Rows **never** contain the prompt, system instructions, conversation history, uploaded documents, the generated text or an API key. Error messages have keys removed and are capped at 300 characters. An unexpected internal error is recorded only by its type. Token counts the provider did not report are stored as empty, not as zero. Rows are written in their own transaction, so they remain even if the calling feature rolls its own work back.

## Cost estimates

No prices ship with the app, because they change and an outdated built-in price would look reliable when it is not. To get estimates, write a price table and point `APP_AI_PRICE_TABLE_FILE` at it (a relative path is resolved from the repository root; keep the file outside git if you like, it holds no secrets):

```json
{
  "version": "2026-12-22",
  "currency": "USD",
  "models": [
    {
      "provider": "anthropic",
      "model": "claude-opus-5-5",
      "input_per_million": 0.0,
      "output_per_million": 0.0,
      "cache_read_per_million": 0.0,
      "cache_write_per_million": 0.0
    }
  ]
}
```

Fill in the prices from the provider's current pricing page; the zeros above are placeholders. A cost is estimated only when the table lists the exact provider and **served** model, prices every kind of token the provider reported (a cache read without a `cache_read_per_million` price means unknown), and the input and output token counts are known. Otherwise the cost is recorded as unknown, never as zero. OpenAI counts cached tokens inside `input_tokens` and Anthropic reports them apart; the estimate handles both. Each estimate stores the table's `version` and currency. A table that cannot be read or is invalid is ignored (costs unknown), logged, and reported under `pricing.error` in `GET /api/ai/status`; it does not block requests. Restart the backend after editing it.

## How keys are protected

- Keys are read only from `.env` or the process environment, into `SecretStr` settings that do not print their value. They are not stored in SQLite, returned by any endpoint, sent to the frontend, or logged.
- The adapters always pass the key and the official endpoint to the SDK explicitly. Vendor variables such as `ANTHROPIC_API_KEY`, `ANTHROPIC_BASE_URL`, `OPENAI_API_KEY` or `OPENAI_BASE_URL`, and saved vendor CLI profiles, are therefore never used. Only this application's settings decide which key is sent and where it goes. Custom endpoints are not configurable yet.
- Provider error messages are redacted before they reach logs or errors: the configured key and anything shaped like an API key are replaced with `[redacted]`. This matters because OpenAI, for example, can echo a wrong key in its 401 message.
- OpenAI requests use `store=False`, so OpenAI does not keep the conversation for later retrieval (D-016 A6).

## For developers

Features call the orchestrator with a task, never a vendor SDK or `AIService` directly:

```python
from app.ai.orchestrator import get_ai_orchestrator

result = get_ai_orchestrator().generate(
    "explanation",
    "Explain recursion in one sentence.",
    system="You are a concise tutor.",
    feature_ref="course:12",  # optional: what the result belongs to
)
result.text, result.operation_id, result.response.model, result.response.usage, result.cost
```

- `generate(task, user, *, system=None, history=(), feature_ref=None)` resolves the task's profile, checks it with `AIService.check` (nothing is sent if it fails), calls `AIService.generate_text` with exactly that provider, model and limits, records the operation and returns a `TaskResult`: `task`, `operation_id`, the normalized `response` (below) and `cost` (`amount`, `currency`, `price_table_version`, or `None`). `result.as_dict()` flattens it for an API response.
- On failure it raises the `AIError`; `error.details["operation_id"]` names the recorded operation. An unknown task or a `feature_ref` over 200 characters raises `ValueError` before anything is recorded or sent.
- **No fallback:** a failed request is never retried with another provider or model, not even the global one. The SDK's own retries (`APP_AI_MAX_RETRIES`) repeat the same request to the same model.
- `AIService.generate_text` and `AIService.check(provider, model)` remain available as the lower layer.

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
- **Tests** never touch the network. Inject `FakeProvider` (scripted replies, scripted `AIError`s, truncation) through `AIOrchestrator.from_settings(AIService(settings, adapters={"fake": fake}), session_factory)`, or override the `get_ai_orchestrator` dependency. The adapter tests run the real SDKs against `httpx2.MockTransport` (`tests/test_ai_providers.py`); orchestration, profiles, records and pricing are in `tests/test_ai_orchestration.py`.

## Not implemented yet

These parts of the spec come later, in its implementation order:

- the OS credential store (`keyring`, preferred by A4);
- task profiles stored in SQLite and edited in a settings UI (they are environment settings for now), and explicit, recorded fallback profiles;
- consent per data category (`consent_ref`);
- the usage page, monthly budget and CSV export;
- the remaining `ai_operations` columns from the spec: `attempts` (the SDKs retry internally and do not report a count), `prompt_name`/`prompt_version`/`prompt_hash` (no prompt templates yet), `input_hash` (no result caching yet) and `cancelled` outcomes;
- structured output, vision and PDF input, streaming, cancellation, token counting and capability checks;
- prompt templates and grounding.
