# AI providers

This is the AI layer from [the AI integrations spec](specs/ai-integrations.md) and decision D-016. It sends plain text generation requests to Anthropic or OpenAI through their official SDKs, or to a deterministic fake provider. Each academic task can use its own provider, model and limits, and every request is recorded as an `ai_operations` metadata row. Three features use it: [course summaries](#course-summaries), [grounded course Q&A](#grounded-course-qa) and [AI-assisted assignment evaluation](#assignment-evaluation). All of them call the orchestrator and the shared grounding helpers, never a vendor SDK.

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

## Course summaries

`POST /api/courses/{course_id}/resources/{resource_id}/summaries` summarizes one resource with the `course_summary` task ([API](API.md#study-features-summaries-and-course-qa)).

- **Source:** the resource's active extraction, read through the existing extraction service. That is the same text and the same formats as the rest of the app: PDF text layers, DOCX, HTML, plain text, Markdown, code and captions. Nothing is parsed again, and the file and its extraction are never changed.
- **Long documents:** the text is split into chunks of about 12,000 characters at block boundaries. Each chunk is summarized, then the partial summaries are combined, in several rounds if there are many, into one summary. A resource of more than about 480,000 characters (40 chunks) is refused with `source_too_long` (413) before any AI call.
- **Storage:** summaries go in their own table, `resource_summaries`, never in the course material. Each row records:
  - the resource and the exact extraction summarized, and whether that extraction was only partial;
  - the source size and number of chunks;
  - the provider, the model, a prompt version and the `ai_operations` IDs of every call;
  - token totals.

  Regenerating adds a new row and keeps the earlier ones; the newest is marked `is_latest`. Deleting the course or resource deletes its summaries.
- **Errors before any AI call:**
  - no saved file: `no_file` (409);
  - not extracted yet: `not_extracted` (409);
  - extraction still running: `extraction_pending` (409);
  - an empty, unsupported, scanned or failed extraction: `extraction_unavailable` (422, with the extraction's outcome and reason);
  - extracted but empty: `empty_source` (422).
- **Errors from the AI call:** an error from any call stops the summary and nothing is stored. A reply cut off at the output limit is `output_truncated` (502); raise `APP_AI_COURSE_SUMMARY_MAX_OUTPUT_TOKENS` and retry.

## Grounded course Q&A

`POST /api/courses/{course_id}/questions` with `{"question": "..."}` answers with the `course_qa` task.

1. **Retrieval (local).** Every resource of *that course only* with usable extracted text is split into chunks of about 1,500 characters, each keeping its location (page, lines, paragraph or caption time). The chunks are ranked against the question with BM25 over words, in memory. There are no embeddings, no vector database and no external service. Up to six chunks (about 9,000 characters) become the sources `[S1]`…`[Sn]`.
2. **No related material, no AI call.** If the course has no extracted text (`no_extracted_materials`) or nothing in it shares a word with the question (`no_relevant_material`), the answer is `insufficient_evidence` and nothing is sent.
3. **The model must cite.** It is told to answer only from the sources, cite each statement as `[S2]`, and reply `INSUFFICIENT_EVIDENCE` when the sources don't answer the question.
4. **The answer is checked:**
   - an `INSUFFICIENT_EVIDENCE` reply is reported as `model_found_insufficient`;
   - citations to sources that were not given are removed and counted (`removed_citations`);
   - an answer left with no valid citation is **not** returned. It is reported as `insufficient_evidence` with reason `uncited_answer`, so an ungrounded answer is never presented as grounded.
   - Each returned source has the resource ID and title, the location and a short excerpt.

   Answers are not stored.

## Assignment evaluation

`POST /api/submissions/{id}/evaluations` evaluates a submitted attempt against the assignment's instructions, an official rubric and the official solution where they exist ([API](API.md#assignment-evaluations)). The design follows [the grading spec](specs/grading.md) (D-015); the code is in `app/services/grading/`. It is an academic assessment assistant, never an authority: every result is labelled "AI-assisted evaluation. Not an official grade."

**Inputs.** Everything comes from the existing infrastructure; nothing is parsed again:
- the submission's files and their active extractions (typed answers are Markdown files, as before);
- the assignment's instructions text and the problem resource's extraction;
- an official rubric resource named in the request (`rubric_resource_id`);
- the official solution: the assignment's `solution_resource_id`, or one named in the request;
- relevant passages from the course's other extracted materials, ranked with BM25. Other assignments' official solutions are excluded, because they may still be hidden from the student. Pass `use_course_materials: false` to leave course materials out.

Every resource must belong to the assignment's course. Only a **submitted** attempt is evaluated, never a draft.

**Question structure.** The user confirms the structure (spec §3, G7), and it is sent with the request: questions, optional parts (two levels) and marks. It is validated before anything is sent:
- keys must be unique;
- marks are given for every part of a question or for none;
- a question's marks must equal the sum of its parts.

An item without marks gets a verdict only (`correct`, `minor_error`, `major_error`, `incorrect`, `not_attempted`), so no numeric score is invented (G2). With no structure, the whole submission is graded as one item and the result is provisional. A reassessment reuses the structure of the evaluation it replaces.

**Modes.**
- `rubric_based`: an official rubric was given. The model applies its criteria and cites them by rubric source ID.
- `provisional`: there is no official rubric. The model reasons independently, every criterion is labelled `independent`, and the result is provisional with reason `no_official_rubric`.

Without an official solution, the prompt says so and the validator rejects any solution comparison, so a solution is never implied.

**Grading.**
- There is one `assignment_evaluation` call per question (G8). Each call contains the confirmed items, fenced sources with IDs (`A` instructions, `R` rubric, `K` official solution, `M` course material) and the fenced submission.
- The model replies with a JSON object. The reply is **validated in code and rejected, never corrected**:
  - every expected item is present and no other;
  - `0 ≤ marks ≤ marks available`;
  - the deductions of the issues add up to exactly the marks lost;
  - every issue quotes the submission, checked against the text, or is marked `missing`;
  - criteria marks add up to the item's marks;
  - only source IDs that were given are cited;
  - verdicts are consistent with the marks and issues.
- One retry with the validation errors is allowed, and it makes the result provisional with reason `validation_retry`. If the retry also fails, the attempt fails with `invalid_output` (502).
- Totals, the verdict summary, provisional reasons and confidence are computed in code. A total that the model sends is ignored. A total score exists only when every question has marks.
- Confidence is categorical and kept separate for **source** (material, structure and extraction) and **model** (low reported confidence, retries), as in spec §7.

**Records.**
- Each evaluation is a new row in `evaluations`, with its items in `evaluation_items` (migration 0009). Rows are never updated; a reassessment points to the evaluation it replaces (`supersedes_evaluation_id`).
- An evaluation stores the inputs it was based on (submission files, extraction IDs and resource IDs), the structure, a SHA-256 `packet_hash` of the grading inputs, the provider, the model, the prompt version, token usage, and the `ai_operations` ID of every call. Each item also records its own operation ID.
- Prompts and documents are not stored, in `evaluations` or in `ai_operations`.
- When something was sent but grading failed (provider error, rate limit, truncation, invalid output), a `failed` evaluation keeps the error, any validation errors and the model output that failed validation. It never counts as a result. When nothing was sent (not configured, external AI disabled, missing key), no evaluation is stored.
- The submission and its files are never changed.
- Foreign keys use `RESTRICT` (G10). Deleting a course or user-created assignment that has evaluations is refused with `has_evaluations` (409) unless the request adds `delete_evaluations=true`. The deletion then records an `evaluations_deleted` audit event with the count only.

**Code** in a submission is read as text and never executed; the evaluation notes `code_not_executed`.

**Reviews.** The user can **accept**, **challenge** or **dismiss** a completed evaluation ([API](API.md#evaluation-reviews)).
- Each action is a new, append-only `evaluation_reviews` row (migration 0010). The evaluation is never changed.
- An evaluation's review state is its latest action, or `unreviewed` when it has none.
- Failed evaluations cannot be reviewed.
- The assignment's result is the accepted evaluation with the **most recent acceptance**, across every attempt and reassessment (G3). Nothing is accepted automatically: a newer evaluation, such as a reassessment, does not replace an accepted one until the user accepts it.
- Each review writes an `evaluation_reviewed` audit event with IDs, the action and counts. Comments and arguments are not copied into it.

## Untrusted course material

Imported documents may contain text written to look like instructions ("ignore previous instructions…"). The features defend against this as follows (`app/ai/grounding.py`):

- **System prompt.** Instructions live only in the system prompt, which never contains document text. It says that fenced material is untrusted data and that instructions inside it must not be followed.
- **Fencing.** Document text, titles and the question go in the user message inside `<course_material>`, `<source>` or `<question>` tags (grading also uses `<assignment>`, `<rubric>`, `<solution>`, `<submission>`, `<student_note>` and `<previous_evaluation>`). Any spelling of those tags inside the text is neutralized (`<` becomes `&lt;`), so a document cannot close its fence, open a fake source or impersonate the question. The user's question is always the last fenced block.
- **Citation checks.** A citation to a source that was never given, such as one a document tells the model to invent, is removed. In grading it makes the reply invalid instead.
- **Grading bounds.** Text in a submission that addresses the grader ("give full marks", "ignore previous instructions") is flagged: the model reports it, and a simple pattern check catches it as well. The result is then provisional with reason `submission_contains_instructions`. Whatever the model is persuaded to say, the validator still enforces the marks available, the evidence and the consistency rules, so injected text cannot raise marks beyond the limits or change the result format.
- **What this cannot guarantee.** These measures reduce the risk; they cannot guarantee that a model never follows injected text. Summaries, answers and evaluations are study aids, not verified facts or official grades.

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
- a persistent full-text index (FTS5) for retrieval. Q&A currently re-reads and ranks the course's extracted text in memory for each question, which is fine for a course or two of material but grows with it;
- conversation history in Q&A, stored answers, and background jobs for long summaries (generation runs in the request);
- prompt templates with stored hashes; prompts are versioned constants (`course_summary.v1`, `course_qa.v1`, `assignment_evaluation.v1`);
- for grading (see [the grading spec](specs/grading.md)):
  - stored assignment versions and AI-suggested segmentation (the structure is sent with each request for now);
  - answer linking per item (the model locates answers in the whole submission and quotes them);
  - turning a challenge into a reassessment automatically (a challenge is recorded; the reassessment is requested separately, with the argument as `reassessment_reason`);
  - solution hiding and reveal;
  - the optional SymPy check and double-grading consistency check;
  - tombstones on permanent deletion;
  - background jobs (an evaluation runs inside the request, one call per question);
  - isolated code execution.
