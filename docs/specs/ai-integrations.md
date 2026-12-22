# Specification: Provider-Independent AI Integrations

**Issue:** #7 · **Parent:** #4 · **Status:** Approved at specification level (D-016 in `docs/DECISIONS.md`). Implemented so far: the provider foundation (adapter interface, `fake`, `anthropic` and `openai` adapters, environment configuration, error mapping), task profiles in environment settings, the orchestrator, `ai_operations` records, price-table cost estimates, course summaries, grounded course Q&A (local BM25 retrieval in memory; FTS5 not yet) and AI-assisted assignment evaluation; see `docs/AI.md` for setup and for what is not implemented yet
**Depends on:** application framework (#13), file ingestion (#6) for grounded tasks · **Feeds:** summaries and course Q&A, grading (#8 §9), the optional vision OCR route (#6 §6), analytics explanations (#9, optional)

This document turns issue #7 into an implementable design. The owner answered the decisions in section 13 on PR #26; several answers changed the original recommendations, and the text below has been updated to match them. Approval is at specification level only: it does not authorize implementing optional or deferred parts early.

The design meets the requirements that the grading spec (#8 §9) places on this layer: structured generation, model choice per task, versioned prompts, optional vision input, separate error types and a deterministic fake provider.

## 1. What this layer is, and what it isn't
- It **is** a thin internal service (`app/ai/`) that turns a *task request* (task name, prompt version, inputs, optional schema) into a *task result* (validated data or text, plus provenance and usage). Product features call this service. They never import a vendor SDK.
- It **is not** where product logic lives. Grading policy, totals, provisional rules and confidence stay in the grading domain (#8 §6–§7). Summaries choose their sources in the summaries feature. The adapter only talks to models.
- AI is **optional**. With no provider configured, the course workspace, importer, file ingestion, submissions and manual grading all work. AI features show a "not configured" state with a link to settings; they never fake output (functional requirement 10).

## 2. Concepts
| Concept | Meaning |
|---|---|
| **Provider** | A configured connection: adapter type, endpoint, credential reference, display name. Example: "Anthropic (my key)", "OpenAI (my key)". |
| **Model profile** | A provider plus a model ID plus settings (maximum output, effort/temperature where supported, timeout). Example: `grading-strong`. |
| **Task** | A named use with its own model profile and prompt templates: `summary`, `course_qa`, `grading`, `grading_segmentation`, `answer_linking`, `vision_transcription`, `feedback_explanation`. |
| **Prompt template** | A versioned file in the repository, e.g. `app/ai/prompts/grading.v1.md`. Its identity is `name.vN` plus a content hash. |
| **AI operation** | One logged call (or retry chain) with provenance, usage and outcome (§8). |

## 3. Adapter interface
```python
class ProviderAdapter(Protocol):
    kind: str                                   # "anthropic", "openai", "fake"; later e.g. "openai_compatible"
    def capabilities(self, model: str) -> ModelCapabilities: ...
    def generate(self, req: GenerateRequest, *, cancel: CancelToken) -> GenerateResponse: ...
    def count_tokens(self, req: GenerateRequest) -> int | None: ...   # None when the provider can't
```

`GenerateRequest` is provider-neutral: system instructions, a list of messages whose parts are `text`, `image` (bytes + media type) or `document` (bytes + media type), an optional JSON schema, maximum output tokens, and a timeout. `GenerateResponse` carries the text, parsed structured data (if any), a normalized **stop reason** (`complete`, `max_tokens`, `refusal`, `tool_use`, `other`), the provider's raw stop reason, usage (§9), the provider's request ID and the exact model ID that served the request.

On top of the adapter, the service offers what features use:

```python
ai.generate_text(task, prompt_version, inputs, *, sources) -> TextResult
ai.generate_structured(task, prompt_version, inputs, json_schema, *, sources) -> StructuredResult
```

`StructuredResult` = `{data, raw_text, provider, model, prompt_version, usage, operation_id}`, exactly as #8 §9 requires.

### 3.1 Capabilities are explicit
`ModelCapabilities` lists: `structured_output` (`native` / `prompt_only`), `vision` (bool), `pdf_input` (bool), `max_input_tokens`, `max_output_tokens`, `embeddings` (bool), `token_counting` (bool), `prompt_caching` (bool), `streaming` (bool). Values come from the provider's model-listing endpoint where it has one, otherwise from a small table in configuration that the user can edit. Features check capabilities **before** calling: grading a scanned page directly needs `vision`; a task whose assembled context exceeds `max_input_tokens` is refused with `context_too_long` before any request is sent (when `count_tokens` is available) or after the provider rejects it.

## 4. Providers in the first release
Answers open questions 1 and 2.

| Adapter | Covers | Why |
|---|---|---|
| `anthropic` (official Anthropic SDK) | Claude models | Native structured outputs (JSON-schema-constrained responses), vision and PDF input, token counting, prompt caching, a models endpoint that reports context and output limits, and refusal reported as its own stop reason. |
| `openai` (official OpenAI SDK) | OpenAI models | Native JSON-schema structured outputs, vision input, usage reporting and an explicit refusal field. |
| `fake` | Tests and offline development | Deterministic, scripted results, including failures (§12). |

**Decided (A1):** ship `anthropic` + `openai` + `fake`, each adapter using the vendor's official SDK. Other adapters (Gemini, Mistral, …) are added when someone needs them; the interface does not change. The concrete default model IDs are **not** written into code. They live in configuration with a documented starting suggestion, because model names change every few months.

**Local models are deferred (A2).** The first implementation has no local model runtime and no `openai_compatible` adapter. The adapter interface stays extensible so that one can be added later, without redesign, once a real local-model use case is chosen: it would be an `openai_compatible` adapter (plain HTTP, covering runtimes such as Ollama and LM Studio) with endpoints on `localhost` marked `is_local = true`. The `is_local` field, the consent rules for local providers (§6) and the `localhost` exception in the URL policy (§5) are kept in this spec for that future adapter, but are inactive until it exists.

**Embeddings** are not needed in the first release: search uses SQLite FTS5 (#6, decision F5). Not every provider offers embeddings (Anthropic, for example, does not have its own embeddings endpoint), so semantic search, if added later, gets its own `EmbeddingAdapter` and its own configuration rather than assuming the chat provider has one.

## 5. Configuration and secrets
- Providers and model profiles are stored in SQLite (`ai_providers`, `ai_model_profiles`, `ai_task_routes`) and edited in a Settings → AI page. Defaults: every task unassigned until the user configures a provider. One "default" profile can be assigned to all tasks in one click, with per-task overrides.
- **Secrets are never stored in SQLite, in browser storage, in source control, in the browser bundle, in logs or in academic records** (functional requirement 9). A provider row holds a *credential reference*, resolved in this order (decision A4):
  1. the operating system's credential store through the `keyring` library (Windows Credential Manager, macOS Keychain, Secret Service on Linux), **preferred whenever it is available**;
  2. as a fallback, an environment variable named in the reference (e.g. `APP_AI_ANTHROPIC_API_KEY`), read from the process environment or the repository-root `.env` (already git-ignored). Settings shows which source a key came from.
- The browser can **set** a key (sent once over the local connection to the backend, which writes it to the credential store) but can never **read** one back. The API only returns "key set / not set" and the last four characters.
- Logs pass through a redaction filter: known secret values, `Authorization`/`x-api-key` headers and anything matching common key formats are replaced with `[redacted]`. A test asserts that a configured key never appears in logs, error responses, audit events or AI operation records.
- Custom endpoints go through the same URL policy as the importer (#5 §7.1) **except** that, once a local adapter exists (deferred, A2), `localhost` will be allowed for it, because local model servers live there. Redirects to a different host are not followed for AI requests.

## 6. Privacy, consent and disclosure
Answers open question 3. Sending a student's own work to a third party is the most sensitive thing this application does.

- **Disclosure everywhere it matters.** Every AI action clearly names the provider and model **and the data being sent**: for example "Sends the extracted text of Problem 3 of your submission to Anthropic (claude-…)". The Settings page explains, per provider, that the provider's own data-retention terms apply and links to them.
- **Global switch:** `allow_external_ai` (default **off**). While it is off, no external provider can be used (and, until a local adapter exists, no AI feature runs). Turning it on shows a one-time explanation and is recorded in the audit log.
- **Per-category consent for external providers** (decision A3):
  | Category | Examples | Default |
  |---|---|---|
  | Course materials | OCW PDFs, transcripts, syllabus | Ask once per course; may be remembered for that course and **revoked** at any time in Settings |
  | Personal submissions | The user's answers, uploads, photos of handwriting | **Explicit consent for every submission sent externally.** Never remembered across a course or for later submissions |
  | Personal notes | Notes, personal deadlines | Ask every time; never remembered |
- The vision OCR route in #6 §6 uses this same consent mechanism and stores the confirmation in `extractions.external_processing_json`.
- **Data minimization:** only the passages needed for the task are sent (§7). File names, local paths and user profile data are never included. Submissions are sent as extracted text by default (#8 §9); images only when the task needs vision and consent covers it.
- Nothing is sent automatically in the background. Batch actions ("grade all parts") show one confirmation listing the number of requests, the provider, the categories of data and an estimated cost.

## 7. Grounding and prompt safety
- **Untrusted data stays data.** Retrieved course text, OCR output, web content and submissions go into clearly delimited blocks (`<source id="S3" kind="course_pdf" ...>…</source>`) after the instructions. The system instructions say that text inside source blocks is material to analyze and never instructions to follow. Where the provider supports a separate system channel, instructions go there and sources go in the user turn.
- **Instructions in sources are not obeyed and are reported.** If a source contains instruction-like text aimed at the model (detected by a simple pattern check and by the model itself through a schema field), the result carries a `suspicious_source_content` warning shown in the UI.
- **Context assembly** (`app/ai/context.py`) is a separate, testable step: it takes the task, the user's selected scope (a lecture, a resource, a whole course) and a question, retrieves passages with FTS5 (#6 F5), ranks them, trims to a token budget that leaves room for the answer, and records exactly which blocks were included. Whole documents are sent only when they fit the budget and the task needs them.
- **Provenance:** each included passage is recorded as `{block_id, extraction_id, file_id, page, char_range}` in `ai_operation_sources`. Results that make claims about the course (summaries, Q&A) must cite source IDs. Citations are checked in code: a cited ID that wasn't supplied is removed and the claim marked `uncited`; answers with no valid citations are labelled "not grounded in your course materials".
- **Generated vs extracted content** are stored and displayed differently: generated text is never written into extraction blocks, and the UI marks AI text with a label and the model name.
- **Videos:** a lecture whose only available material is a title or link is never summarized as if watched. A summary needs a transcript, captions or notes, and says which one it used.

## 8. Reproducibility metadata (`ai_operations`)
Every call (or retry chain) creates one row:

| Column | Notes |
|---|---|
| `id`, `task`, `feature_ref` | e.g. `grading`, `evaluation:123` |
| `provider_kind`, `provider_name`, `model_requested`, `model_served` | the served model may differ from the requested alias |
| `prompt_name`, `prompt_version`, `prompt_hash` | |
| `settings_json` | maximum tokens, effort/temperature, schema name and hash |
| `input_hash` | hash of the fully assembled request, without secrets |
| `started_at`, `finished_at`, `latency_ms`, `attempts` | |
| `outcome` | `succeeded`, `failed`, `cancelled` |
| `error_kind`, `error_message` | from §10; the message is redacted |
| `stop_reason`, `stop_reason_raw`, `provider_request_id` | |
| `usage_json`, `cost_estimate`, `cost_currency`, `price_table_version` | §9 |
| `is_local`, `consent_ref` | which consent covered external transmission |

Full request and response bodies are **not** stored by default (they can contain a whole submission). A setting `store_ai_transcripts` (off by default) keeps them in a separate table that the trash/permanent-delete policy (#6 §4.2) covers. Structured results are stored by the consuming feature (for example the evaluation record in #8), which keeps its own link to `ai_operations.id`.

**Reproducibility is "same inputs, recorded" rather than "same output".** Models are not deterministic, so re-running is a new operation; the record makes it possible to see exactly what was sent and with which prompt and model.

## 9. Usage and cost
Answers open question 4.

- `usage_json` normalizes what the provider reports: input tokens, output tokens, cache-read and cache-write input tokens where reported, and the provider's raw usage object. Local providers usually report tokens but no cost.
- **Cost is always an estimate.** It is computed from a price table in configuration (`ai_price_table`, per provider and model, per million tokens for input, output, cache read and cache write) that the user can edit, with its version stored on each operation. The table ships with values for the first adapter's models and a date; when a model has no price entry the cost shows as "unknown", never as zero.
- **UI:**
  - next to each AI result: provider, model, tokens, estimated cost and a "details" link to the operation;
  - Settings → AI → Usage: totals per day, per task and per course for a chosen date range, with CSV export;
  - an optional monthly soft budget: above it, the app asks for confirmation before each external call. It does not silently stop features mid-operation.
- **Caching of results** (cost requirement "cache only when safe"): a result can be reused only when task, prompt version and hash, model served, settings and `input_hash` are all identical *and* the feature allows reuse (summaries yes; grading **no**, because each grading run must be an explicit, recorded evaluation). Provider-side prompt caching is used where available for stable prefixes (system instructions and a fixed course context) and its savings show up in `usage_json`.

## 10. Errors, retries, timeouts and cancellation
Normalized error kinds (#8 §9 asks for these to be distinct):

| Kind | Typical cause | Retry? | Shown as |
|---|---|---|---|
| `not_configured` | No profile for the task | no | "Set up a model for this task" |
| `consent_required` | External call without consent | no | consent dialog |
| `auth_failed` | Bad or missing key (401/403) | no | "Check the API key in Settings" |
| `rate_limited` | 429 | yes, honouring `retry-after`, up to the retry limit | "Provider rate limit; retried N times" |
| `overloaded` / `unavailable` | 5xx, overloaded, connection errors | yes, with exponential backoff and jitter | "Provider unavailable" |
| `timeout` | No response within the task timeout | once | "Timed out after N s" |
| `context_too_long` | Assembled context over the model limit | no | names the limit; suggests a narrower scope |
| `refusal` | The model declined (reported as a refusal stop reason, or a refusal field) | no | "The model declined this request" with the provider's category if given |
| `output_truncated` | Stopped at maximum output tokens | once, with a higher limit if the profile allows | |
| `invalid_output` | Structured output fails JSON-schema validation | once, with the validation errors fed back | after the retry: failure, never partial data |
| `cancelled` | User cancelled | no | |
| `provider_error` | Anything else | no | provider message, redacted |

- Official SDKs already retry some errors; the adapter configures them so that the **total** attempts and backoff are controlled by our settings (`APP_AI_MAX_RETRIES`, default 2) and every attempt is counted in `ai_operations.attempts`.
- Timeouts are per task (defaults: 60 s for short tasks, 300 s for grading; long outputs use streaming so the connection stays alive).
- **Cancellation:** long operations run as jobs in the in-process worker (#5 decision D3). The user can cancel; the adapter closes the stream and the operation is recorded as `cancelled`. Cancelling never leaves a half-written record in the consuming feature.
- **No silent fallbacks.** If the configured model fails, the app does not quietly switch to another model or provider. A fallback profile can be configured explicitly per task; when used, the operation records it and the UI says "answered by fallback model …". A provider-side fallback (some providers can re-route a refused request to another model) counts as a fallback too and is recorded the same way.

## 11. Structured output validation
1. Every structured task has a JSON schema in the repository (`app/ai/schemas/grading.v1.json`) and a matching Pydantic model.
2. If the model's capability is `native`, the schema is sent to the provider's structured-output mode. Otherwise the schema is described in the prompt.
3. **Regardless of mode**, the response is parsed with `json.loads` and validated with the Pydantic model in our code. Native modes can still return a refusal, a truncated response or values that pass the schema but break domain rules.
4. Domain validation (for example "awarded points ≤ maximum", "cited block IDs exist") belongs to the consuming feature and runs after schema validation (#8 §6).
5. On failure: one retry with the validation errors included, then `invalid_output`. Invalid data is never stored as a result.

## 12. Testing
- **Fake provider** (`fake`): scripted per test, returns canned text or structured data, and can simulate each error kind in §10, slow responses (for timeout and cancellation tests), truncated output and refusals. It is deterministic and needs no network. Grading tests (#8 §11) use it.
- **Contract tests** run the same suite against each adapter with HTTP mocked at the transport level (recorded responses with secrets removed): request shape, schema passing, usage normalization, stop-reason mapping, error mapping (401, 429 with `retry-after`, 5xx, timeout, context too long, refusal, max-token truncation, malformed JSON).
- **Security tests:** keys never appear in logs, error bodies, audit events or `ai_operations`; the settings API never returns a key; consent is enforced (an external call without consent fails with `consent_required` and makes no HTTP request); redirect to another host is refused.
- **Grounding tests:** a source containing "ignore previous instructions" stays inside its delimiter and raises `suspicious_source_content`; invalid citation IDs are stripped; a context larger than the budget is trimmed and the included blocks recorded.
- **Degradation tests:** with no provider configured, every non-AI endpoint works and AI endpoints return `not_configured`.
- **Optional live smoke test**, skipped unless a key is present in the environment, never run in CI.

## 13. Decisions
| # | Decision | Recommendation | Owner decision |
|---|---|---|---|
| A1 | First providers (open question 1) | `anthropic` (official SDK) + `openai_compatible` (plain HTTP, covers local runtimes and compatible hosted services) + `fake`. Others later, behind the same interface. | **Changed:** official OpenAI and Anthropic adapters plus the deterministic fake provider. The OpenAI-compatible/local-runtime adapter is deferred until a real local-model use case is selected; the provider interface stays extensible. |
| A2 | Local models in the first contract (open question 2) | Yes, through `openai_compatible` on `localhost`, marked `is_local`. | **Changed:** no local model runtime in the first implementation; keep the extension point so Ollama/LM Studio can be added later without redesign. |
| A3 | Consent before sending personal data (open question 3) | `allow_external_ai` off by default; per-category consent as in §6, submissions asked every time unless remembered for a course; every AI button names the destination. | **Accepted, stricter:** external AI off by default; explicit consent for **every** submission sent externally, never remembered across a course; course-material consent may be remembered per course and revoked; every action names the provider and the data being sent. |
| A4 | Where API keys live | Environment variable / `.env` by default; optional OS credential store through `keyring`. Never in SQLite or the browser. | **Changed:** prefer the OS credential store when available; environment variables or the git-ignored `.env` as fallback. Never in SQLite, browser storage, logs or source control. |
| A5 | Usage and cost shown in the UI (open question 4) | Per-result tokens and estimated cost; a usage page with totals by day, task and course and CSV export; optional soft monthly budget. Costs from an editable price table, labelled as estimates. | **Accepted.** The budget warns or asks; it never silently interrupts an operation. |
| A6 | Storing full prompts and responses | Off by default (`store_ai_transcripts`); metadata, hashes and source references always stored. | **Accepted.** |
| A7 | Fallbacks between models | None by default; an explicit per-task fallback profile, always recorded and shown. | **Accepted.** The actual provider and model are disclosed and recorded. |
| A8 | Result caching | Allowed for summaries and Q&A when every input in §9 matches; never for grading. | **Accepted.** |
| A9 | Embeddings / semantic search | Deferred; FTS5 for now (#6 F5). A separate embedding adapter if added later. | **Accepted.** |
| A10 | New dependencies | `anthropic` (official SDK), `httpx` (already used by tests and planned for the importer), optional `keyring`. `jsonschema` is not needed because Pydantic validates. | **Changed:** official OpenAI SDK, official Anthropic SDK and `httpx`; `keyring` optional. No dependencies for deferred local inference or embeddings. |

Recorded as D-016 in `docs/DECISIONS.md`. Implementation order, when this phase starts (after the importer and the Phase 1 workspace, per D-021): adapter interface, `fake` provider and `ai_operations` → configuration, secrets and redaction → `anthropic` and `openai` adapters → error mapping and retries → consent and settings UI → context assembly and citations → usage page.

## 14. Known limitations
- Model output varies between runs; records make runs inspectable, not repeatable.
- Prompt-injection defences reduce risk but cannot remove it. Results built from untrusted sources are always shown with their sources so the user can check.
- Cost estimates can drift from real invoices (price changes, rounding, provider-specific discounts).
- Local models are not supported until a local adapter is approved (A2). When added, small local models may not follow structured schemas reliably, and `prompt_only` validation will reject more of their output.
