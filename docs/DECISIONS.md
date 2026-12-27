# Decision Log

## D-001 — Product baseline
**Accepted.** Local-first personal academic portal centered on MIT OCW course management and explainable AI-assisted grading. Student watches original lectures; AI supports administration, summaries, assessment, records.

## D-002 — Individual course imports
**Accepted.** Import only a user-selected course at a time; no bulk catalog import.

## D-003 — Selective downloads
**Accepted.** Present discovered resources and allow selective downloads. Retain external links for link-only, unsupported, unavailable, or non-downloadable resources.

## D-004 — Syllabus and personal scheduling
**Accepted.** Official syllabus is the reference; personal study dates/deadlines are customizable. Preserve source and personal deadlines separately.

## D-005 — Hybrid grading
**Accepted.** Use instructions, rubric, official solutions when available, and independent reasoning. If authoritative references are missing, independently evaluate and label provisional. Preserve evaluation history and support reassessment.

## D-006 — Broad submission formats
**Accepted.** Extensible parser support for documents, images, text, and code.

## D-007 — Provider-independent AI
**Accepted.** Internal adapter; provider/model configurable per task to balance cost and quality.

## D-008 — Storage and portability
**Accepted.** SQLite + local files; CSV for tabular import/export; JSON backup/restore for full-fidelity metadata.

## D-009 — Git workflow
**Accepted.** Feature branches and PRs; owner reviews and merges; agents do not merge their own PRs.

## D-010 — Project name
**Accepted.** The project is named **Untitled Uni Tutor**. Use this name consistently in documentation and user-facing application branding. The repository slug is `untitled-uni-tutor`.

## D-011 — First test course
**Accepted.** The first representative OCW test course is **MIT 18.01SC — Single Variable Calculus**. It is used for importer feasibility and fixtures only; the framework must not contain course-specific behavior.

## D-012 — Initial application framework
**Accepted.** Implementation choices made when the framework was built:
- **Versions:** Next.js 16.5, React 19.3, Tailwind CSS 4.3, TypeScript 5.9 (`eslint-config-next` does not yet support TypeScript 6+), Python 3.11+, FastAPI 0.168, SQLAlchemy 2.1, Alembic 1.20, Pydantic 2.14. Pinned in `backend/requirements*.txt` and `frontend/package-lock.json`.
- **Schema management:** Alembic migrations are the source of truth for the real database; `database/schema.sql` remains the logical reference. The first migration creates only `audit_events`. Course, syllabus, resource, assignment, submission and evaluation tables are added with the features that use them, so known open questions (editions, import runs, combinable evaluation labels, assignment lifecycle status) can be settled first.
- **Timestamps:** stored as UTC; models use timezone-aware datetimes and reject naive ones.
- **Configuration:** backend reads `APP_*` variables from the environment or the repository-root `.env`; relative paths resolve from the repository root. Only SQLite URLs are accepted. The frontend reads `NEXT_PUBLIC_API_BASE_URL` from `frontend/.env.local`.
- **Health check:** `GET /api/health` returns HTTP 200 while the API runs and reports database reachability and migration status in the body.
- **Errors:** all API errors use one JSON shape (`docs/API.md`).
- **Fonts:** system font stacks, so builds need no network access.

## D-013 — OCW course importer (`docs/specs/ocw-importer.md`, issue #5)
**Accepted** (owner answers on PR #26). Approved at specification level only; it does not authorize implementing optional or future parts early.
- **D1 — accepted with a condition.** Downloading the official course zip and keeping only selected files is consistent with D-003, but Package mode runs only after an explicit consent screen showing the full archive size, the temporary disk requirement, available disk space, the quota and the cleanup behaviour. Never downloaded silently. Web mode remains the fallback.
- **D2 — accepted.** First slice: courses on the current OCW platform that publish `data.json`; PDFs plus caption/transcript files; videos link-only by default, archive.org download optional.
- **D3 — accepted.** One in-process job worker with state in SQLite; no external queue.
- **D4 — accepted.** Refresh keeps user edits through `overrides_json` and flags conflicts for review.
- **D5 — accepted.** Rights classes with verbatim source data; `restricted` and `unknown` resources stay link-only in v1, with no user override.
- **D6 — accepted.** Size limits, quotas and retry policy as specified, configurable through `APP_*` settings.
- **D7 — accepted.** `httpx`, stdlib `zipfile` and `xml.etree`, `beautifulsoup4` with the built-in parser, `nh3`.
- **D8 — accepted.** The importer stores files only through the shared file store (D-014, F6).
- **D9 — accepted (added 2026-12-18, prompted by issue #31).** Web mode is built first and is the default until Package mode's consent screen, disk-space/quota checks and archive checks are implemented and tested; then Package mode becomes the default, with Web mode as the fallback. Package downloads stay disabled until then.

## D-014 — File ingestion, parsing and OCR (`docs/specs/file-ingestion.md`, issue #6)
**Accepted** (owner answers on PR #26). Approved at specification level only; it does not authorize implementing optional or future parts early.
- **F1 — accepted.** Tier 1 first (PDF text, TXT, Markdown, code, captions); DOCX and OCR in tier 2.
- **F2 — accepted with a condition.** `pypdfium2` instead of AGPL-licensed PyMuPDF, and the licensing of the pypdfium2 package **and its bundled PDFium binaries** must be audited, not only the Python wrapper. A first audit is in the spec (§7); it is repeated whenever the pinned version or platform wheel changes.
- **F3 — accepted.** No OCR engine enabled by default; RapidOCR as the optional local engine; vision through the AI layer with per-file consent.
- **F4 — accepted.** The block schema as specified; math as LaTeX only from vision or manual input, always labelled with its source.
- **F5 — accepted.** SQLite FTS5 now; semantic search deferred.
- **F6 — accepted.** One content-addressed `FileStore` shared by the importer, submissions and uploads.
- **F7 — accepted.** Process separation with time, page, pixel and size limits; explicitly not a sandbox.
- **F8 — accepted.** Trash, then explicit permanent deletion; reference-aware blob cleanup; academic records tombstoned, not cascaded. Originals stay immutable and extraction provenance is preserved.
- **F9 — accepted.** The active-extraction rule as specified; a worse reprocessing result never replaces a successful one.
- **F10 — accepted (added 2026-12-18, prompted by issue #30; amends F1).** Tier 1 = PDF, DOCX, HTML course pages from the importer, TXT/Markdown, captions and code. HTML uploads and submissions stay refused. Encrypted, malformed, truncated, partial and over-limit documents are reported with distinct warning codes, and extracted output is capped.

## D-015 — Explainable hybrid grading (`docs/specs/grading.md`, issue #8)
**Accepted** (owner answers on PR #26). Approved at specification level only; it does not authorize implementing optional or future parts early.
- **G1 — accepted.** 18.01SC problem sets and exams with official solutions, typed answers and text PDFs first; handwriting once the vision path is reliable; essays later; code only after isolated execution (D-018).
- **G2 — accepted.** Modes `points`, `verdict` and `feedback_only`; no invented numeric grades.
- **G3 — accepted.** Results saved as unreviewed; the user explicitly accepts; AI evaluation, user-accepted evaluation and official grade stay distinct; reassessment creates a new record.
- **G4 — accepted.** Basis flags, provisional reasons tagged by origin, and categorical confidence separately for source and model, replacing `status` and `REAL confidence`.
- **G5 — accepted.** Official solutions hidden by default; unlocked only by a genuinely submitted attempt or an explicit early reveal recorded in the audit log.
- **G6 — accepted with a clarification.** Symbolic/numerical equivalence checks are optional supporting evidence only. Numerical spot checks cannot prove equivalence. A successful check never automatically awards credit or accepts an evaluation. Failed or inconclusive checks mean "not checked", not "incorrect". Safe parsing (no `eval`), input limits, a separate process and a time limit are required. Confirmed 2026-12-18: a completed check that finds the expressions *not* equivalent is kept as weak evidence for the model, but never makes an answer "incorrect" by itself.
- **G7 — accepted.** User-confirmed question structure, solution links and point allocations before grading; AI may suggest.
- **G8 — accepted.** Each question evaluated and validated independently; totals computed in code.
- **G9 — accepted.** Every deduction has an evidence trail (answer step, solution or rubric step, reasoning) shown together.
- **G10 — accepted.** `RESTRICT` foreign keys and tombstones on permanent deletion.

## D-016 — Provider-independent AI integrations (`docs/specs/ai-integrations.md`, issue #7)
**Accepted, with changes to the original recommendations** (owner answers on PR #26). Approved at specification level only; it does not authorize implementing optional or future parts early.
- **A1 — changed.** First adapters: the official OpenAI SDK, the official Anthropic SDK, and a deterministic fake provider. The OpenAI-compatible/local-runtime adapter is deferred until a real local-model use case is selected; the provider interface stays extensible.
- **A2 — changed.** No local model runtime in the first implementation; keep the extension point so Ollama/LM Studio can be added later without redesign.
- **A3 — accepted, stricter.** External AI is off by default. Explicit consent is required for **every** submission sent externally and is never remembered across a course. Course-material consent may be remembered per course and revoked. Every action clearly names the provider and the data being sent.
- **A4 — changed.** API keys: prefer the OS credential store when available; environment variables or the git-ignored `.env` as fallback. Never in SQLite, browser storage, logs or source control.
- **A5 — accepted.** Per-operation token usage and clearly labelled estimated cost; usage page and optional soft budget, which warns or asks and never silently interrupts an operation.
- **A6 — accepted.** Full prompts and responses not stored by default; hashes, prompt and model metadata, source references and operation records are kept.
- **A7 — accepted.** No silent fallback; explicit fallback profiles only, with the actual provider and model disclosed and recorded.
- **A8 — accepted.** Cache summaries and Q&A only when all inputs and settings match; never cache grading results.
- **A9 — accepted.** Embeddings and semantic search deferred; FTS5 first.
- **A10 — changed.** Dependencies: official OpenAI SDK, official Anthropic SDK and `httpx`; `keyring` optional. No dependencies for deferred local inference or embeddings.

Specific default models remain open; they live in configuration, not code.

## D-017 — Advanced academic analytics (`docs/specs/analytics.md`, issue #9)
**Accepted** (owner answers on PR #26). Approved at specification level only; it does not authorize implementing optional or future parts early.
- **N1 — accepted.** Progress, next up, schedule adherence and workload, results per assignment, trends, topics to review, recurring errors; nothing predictive.
- **N2 — accepted.** Deterministic metrics first; AI explanations later, on request, labelled and checked.
- **N3 — accepted as heuristics.** The proposed minimum samples are initial, configurable heuristics, not scientifically validated cutoffs. Insufficient data is always shown as such, never implied as a trend.
- **N4 — accepted.** Tables first; the essential and deferred views as specified.
- **N5 — accepted.** Only user-accepted evaluations count by default, latest per submission; unreviewed AI results only through a labelled toggle.
- **N6 — accepted.** Live recalculation plus immutable user-saved snapshots.
- **N7 — accepted.** Cross-course comparison off by default; side by side only, for matching grading modes.
- **N8 — accepted.** CSV per table and a JSON report with formula versions and record IDs.
- **N9 — accepted.** An optional issue `category` from a small, versioned list; the grading model may only choose from the list and never invents categories.

## D-018 — Isolated code execution (`docs/specs/code-execution.md`, issue #10)
**Accepted, with two implementation gates** (owner answers on PR #26). Deferred to Phase 5. Approved at specification level only; it does not authorize implementing optional or future parts early.
- **X1 — accepted.** Python, standard library only, first.
- **X2 — accepted as a feasibility spike, not a commitment.** Wasmtime with CPython for WASI is the candidate. It is chosen only if the spike shows it works on the owner's Windows machine and enforces the required isolation and resource limits. If it cannot, code execution never falls back to ordinary host subprocess execution.
- **X3 — accepted.** Local only; a remote sandbox needs consent and a separate decision.
- **X4 — accepted.** Hash-pinned runtime manifest updated through PRs; old runtimes kept; dependencies vendored at build time, never installed at run time.
- **X5 — accepted.** Network access disabled, with no setting to enable it.
- **X6 — accepted as provisional defaults.** The proposed limits are tested against the actual runtime; hard limits are enforced; execution fails closed if a limit cannot be enforced.
- **X7 — accepted.** Runs are grading evidence only, never a score by themselves.
- **X8 — accepted.** Phase 5; the spike runs only when a course with programming assignments is chosen.

## D-019 — Optional authentication and multi-user support (`docs/specs/auth-multi-user.md`, issue #11)
**Decided** (owner answers on PR #26). The single-user local baseline is unchanged.
- **U1 — decided.** No immediate need for in-app profiles or remote access; remote access may be reconsidered if actually needed.
- **U2 — accepted.** Independent multi-user support deferred.
- **U3 — deferred.** No remote access until the owner explicitly requests it and the cloud/private-network design is settled.
- **U4 — accepted.** Separate Windows accounts are sufficient for separate people on this PC; document per-account data locations.
- **U5 — accepted, with timing.** Implement before the first state-changing API endpoint is exposed: Host validation, Origin checks, JSON-only requests and a custom header, as defence in depth (none is sufficient CSRF protection on its own). Non-loopback binding stays refused unless a separately approved authenticated remote mode exists.
- **U6 — accepted.** No authentication dependencies until authentication is actually approved.
- **U7 — accepted.** No multi-user schema fields now.

## D-020 — Optional cloud deployment (`docs/specs/cloud-deployment.md`, issue #12)
**Decided** (owner answers on PR #26). The local-first baseline is unchanged.
- **C1 — decided.** Other-device access is a possible future convenience, not a current requirement.
- **C2 — accepted.** Any future remote access is for the owner's own devices only, not multi-user hosting.
- **C3 — decided.** Prefer zero-cost private-network access to the home PC. No rented server or recurring hosting cost without a separate explicit decision.
- **C4 — accepted.** Self-hostable only; no managed service.
- **C5 — accepted.** No cloud deployment work now. Reliable local backup/restore is prioritized as part of D-008; profile R is revisited only if requested.
- **C6 — accepted.** SQLite on a persistent volume if a hosted profile is ever approved.
- **C7 — deferred.** Chosen only when deployment is requested; prefer VPN-provided certificates or Caddy with automatic TLS where appropriate.
- **C8 — accepted for any future hosted profile.** Online SQLite backup, full-fidelity JSON/file manifest, encrypted off-machine copies, 7 daily and 4 weekly retention, and a tested restore drill. Local backup/restore is implemented earlier, as part of D-008.

## D-021 — Decision process and implementation order
**Accepted** (owner answers Q1–Q3 on PR #26).
- **Q1 — accepted.** One decision-log entry per specification, from D-013, listing each decision ID and its outcome.
- **Q2 — decided.** Implementation order: shared `FileStore` and tier-1 extraction → OCW importer → course workspace (Phase 1) → AI integration layer → grading → analytics. The U5 hardening lands before the first state-changing endpoint. Code execution, remote authentication and cloud deployment stay deferred until there is a concrete need and their prerequisites are met.
- **Q3 — accepted.** Decisions are recorded in one PR that updates this log and every affected specification's decision table together.

## D-022 — Shared FileStore implementation choices (issue #29)
**Accepted** (owner review of PR #33). Details in `docs/STORAGE.md`.
- **FS1 — accepted.** Original filename and declared MIME type are stored per reference (`file_references`), not on `stored_files`. Source URL and other provenance stay on the owning record (e.g. `resources`).
- **FS2 — accepted.** No content sniffing in #29: `detected_kind = 'unknown'` and `detected_mime = NULL` until intake sniffing lands with #30.
- **FS3 — accepted.** `ingest(source, *, max_bytes)` handles bytes only; `add_reference(..., original_filename, declared_mime)` carries per-use metadata. The file-ingestion and importer specs show this interface.
- **FS4 — accepted.** Garbage collection runs at app startup with the normal grace period (never zero-age) and never blocks startup. Tests always use a temporary storage root.
- **FS5 — accepted.** Size limits are validated `APP_*` settings: `APP_UPLOAD_MAX_BYTES` (default 50 MiB) and `APP_COURSE_RESOURCE_MAX_BYTES` (default 200 MiB). Callers pass the applicable one as `max_bytes`.
- **FS6 — accepted.** Filename metadata containing NUL or longer than 1024 characters is refused; filenames are never used as paths.

## D-023 — Tier-1 extraction implementation choices (issue #30)
**Accepted** (owner approval of E1–E10 for PR #36, 2026-12-20, with a clarification on E9). This adds to D-014; it changes no earlier decision. Details in `docs/EXTRACTION.md` and `docs/specs/file-ingestion.md`.
- **E1 — accepted.** Issue #30 / PR #36 extracts PDF, DOCX and importer HTML. Plain text, Markdown, source code and WebVTT/SRT captions stay in the follow-up issue #37 / PR #38; until then they are detected at ingest and reported `unsupported`. F10 (what Tier 1 contains) is unchanged.
- **E2 — accepted.** `extractions.metadata_json` holds document metadata reported by the parser. The DOCX author is never collected.
- **E3 — accepted.** `extractions.fingerprint` is a SHA-256 of the parser name and version, the method and every relevant setting and limit. A call that is not forced reuses the latest extraction with the same fingerprint unless it `failed`; failed results are retried. `force=True` always creates a new record.
- **E4 — accepted.** Extractions and their blocks are deleted with their stored file (`ON DELETE CASCADE`), including corrections that reference an earlier extraction of the same file. Academic records that reference extractions use restrictive deletion (`RESTRICT`), as in §4.2 and F8.
- **E5 — accepted.** Warning codes added: `no_text_layer`, `macro_enabled`, `unrecognized_format`, `unsupported_format`, `timeout`, `worker_crashed`.
- **E6 — accepted.** `APP_WORK_DIR` (default `./data/tmp`; parser jobs under `parse/<job>/`) and the validated extraction limits with the defaults listed in `docs/EXTRACTION.md`.
- **E7 — accepted.** An internal `FileStore.local_path(file_id)`, with the same integrity checks as `open`, gives the parser worker a file path. It is never exposed through an API.
- **E8 — accepted.** Content sniffing uses `filetype` plus format-specific validation for formats it cannot tell apart.
- **E9 — accepted with a clarification.**
  - Linux uses `RLIMIT_AS`. Windows uses a Job Object with a per-process committed-memory limit.
  - macOS enforces no memory limit and is documented as unsupported for this target.
  - On Linux and Windows, if the configured memory limit cannot be applied, the extraction fails safely without parsing: status `failed`, warning `memory_limit_unavailable`.
  - Timeouts and file-size limits are not treated as equivalent to memory protection.
  - Process separation remains not a sandbox (F7).
- **E10 — accepted.**
  - Keep lxml. The finding that its wheels statically bundle GNU libiconv (LGPL-2.1) stays documented.
  - The repeatable dependency and bundled-binary audit (`backend/scripts/audit_dependencies.py`, run in CI) stays.
  - A separate licence compliance review is required before distributing a bundled application.

## D-024 — Text and caption parser implementation choices (issue #37)
**Accepted** (owner approval for PR #38, 2026-12-20).
- **T1 — accepted.** Derive plain/Markdown/code parser hints from `source_name`, otherwise the oldest reference's original filename. Names are metadata only, never paths. Include hints in the extraction fingerprint.
- **T2 — accepted.** `APP_TEXT_MAX_LINE_CHARS` defaults to 100,000; longer lines are truncated with `line_truncated` and `partial` status. Original files remain unchanged.

## D-025 — Dates in the interface (issue #47)
**Proposed** in the pull request for #47; accepted when the repository owner merges it. The rules are in `docs/API.md` and `frontend/ASSIGNMENTS.md`.
- **DL1.** Personal deadlines are entered and shown in UTC on every page, as introduced in PR #87. Daylight saving therefore never skips or repeats a time. The browser's local zone remains possible later; the backend already supports it (`personal_deadline_local`).
- **DL2.** Planned dates on course pages are calendar dates without a time zone.
- **DL3.** Deadlines and planned dates are saved only on request, and a failed save keeps what was typed.

## Open decisions
- Specific default AI models (configured, not coded; D-016).
- Detailed CSV schemas and JSON backup format (D-008); local backup/restore is prioritized (D-020, C5).
- Runtime for code execution, after the feasibility spike (D-018, X2).

## Course download management (v1.2.1)
**Accepted for implementation by the repository owner.** Preserve one active import phase
at a time. Users may confirm multiple individual editions; metadata discovery and explicitly
confirmed download selections enter the same FIFO queue, and a phase waiting for resource
selection does not occupy the worker. The queue is persisted in existing import run records,
not a separate download system. Users may move or remove waiting phases. No version bump.
