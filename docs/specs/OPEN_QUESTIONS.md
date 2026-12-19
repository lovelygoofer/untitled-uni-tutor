# Open Questions for the Owner

**Open: E1–E10** (Tier-1 extraction, issue #30, PR #36) and **T1–T2** (text and caption parsers, issue #37), below. Every earlier question was answered by the owner on PR #26 (2026-12-18) and recorded in `docs/DECISIONS.md`. Each spec's decision table shows the owner's answer next to the original recommendation.

| Prefix | Specification | Issue | Recorded as |
|---|---|---|---|
| D1–D9 | [OCW course importer](ocw-importer.md) | #5 | D-013 |
| F1–F10 | [File ingestion, parsing and OCR](file-ingestion.md) | #6 | D-014 |
| G1–G10 | [Explainable hybrid grading](grading.md) | #8 | D-015 |
| A1–A10 | [Provider-independent AI integrations](ai-integrations.md) | #7 | D-016 |
| N1–N9 | [Advanced academic analytics](analytics.md) | #9 | D-017 |
| X1–X8 | [Isolated code execution](code-execution.md) | #10 | D-018 |
| U1–U7 | [Optional authentication and multi-user](auth-multi-user.md) | #11 | D-019 |
| C1–C8 | [Optional cloud deployment](cloud-deployment.md) | #12 | D-020 |
| Q1–Q3 | Process and implementation order | — | D-021 |
| E1–E10 | [Tier-1 extraction implementation](../EXTRACTION.md) | #30 | **open** (D-023 once answered) |
| T1–T2 | [Text, Markdown, code and caption parsers](../EXTRACTION.md) | #37 | **open** |

## Open: Tier-1 extraction implementation choices (E1–E10, issue #30)
Choices made while implementing #30 that the specs don't settle. None of them changes an accepted decision. Details are in `docs/EXTRACTION.md`. Until they are answered, they are recorded only as "pending" notes in `file-ingestion.md`.

| ID | Question | Recommendation (as implemented in PR #36) |
|---|---|---|
| E1 | Scope of #30 | #30 extracts PDF, DOCX and importer HTML only, as the issue says. Text, Markdown, code and WebVTT/SRT captions are detected at ingest but return `unsupported` until a follow-up issue and PR add their parsers. F10 (what Tier 1 contains) is unchanged. *The owner chose this split in the session on 2026-12-19; confirm here.* |
| E2 | Document metadata | Add `extractions.metadata_json` for what the parser reports (title, language, page count, PDF version, …; never the DOCX author). |
| E3 | Reusing identical work | Add `extractions.fingerprint`: a SHA-256 of the parser name and version, method and every limit. A call that isn't forced reuses the latest extraction with the same fingerprint unless its status is `failed`. Failed results are retried, since timeouts and crashes can be transient. `force=True` always creates a new row. |
| E4 | Deleting a file's derivatives | `extractions.file_id` and `extraction_blocks.extraction_id` use `ON DELETE CASCADE`, so purging a file removes its extractions and blocks (§4.2: deleted "with all its extractions"). Academic records that point at an extraction will use `RESTRICT`. |
| E5 | Warning codes | Add these codes to the §4 table: `no_text_layer`, `macro_enabled`, `unrecognized_format`, `unsupported_format`, `timeout`, `worker_crashed`. |
| E6 | Settings | Add `APP_WORK_DIR` (default `./data/tmp`; parser job folders go under `parse/<job>/`) and the extraction limits with the defaults in `docs/EXTRACTION.md` (timeout 120 s, memory 2048 MB, 1,000 PDF pages, 5 million output characters, and the DOCX and HTML limits). All are validated `APP_*` settings. |
| E7 | Parser file access | Add an internal `FileStore.local_path(file_id)` that gives the worker the blob's absolute path, after the same integrity checks as `open`. It is never exposed through an API. |
| E8 | Content sniffing | Use `filetype` (MIT) plus format checks for what it can't tell apart: the PDF header, DOCX vs macro-enabled zip, encrypted Office (OLE `EncryptedPackage`), UTF-8/16 text, VTT/SRT and HTML. A password-protected Office file is kind `docx` with MIME `application/x-encrypted-ooxml` and is reported `encrypted`. |
| E9 | Worker memory limit per platform | Linux: `RLIMIT_AS`. Windows: a Job Object with a per-process committed-memory limit (verified in Windows CI). macOS: no enforced limit; this is a documented limitation and macOS isn't a target platform. If a limit can't be applied, parsing still runs, bounded by the page, size and element limits (fail open). The alternative is to refuse to parse (fail closed). Process separation is not a sandbox on any platform. |
| E10 | lxml / GNU libiconv (LGPL-2.1) | Keep lxml. Its Linux and Windows wheels statically bundle libiconv, which creates no obligation for local pip installs. Choosing a way to distribute the app (installer, bundle) requires a separate licence compliance review first. `scripts/audit_dependencies.py` runs in CI and fails when a pin, a declared licence, a dependency or a bundled-binary licence marker changes from the reviewed baseline, so the finding can't silently change or spread. |

## Open: text, Markdown, code and caption parsers (T1–T2, issue #37)

| ID | Question | Recommendation |
|---|---|---|
| T1 | Choosing plain / Markdown / code | Add a `hints` argument to `Parser.parse`. It is chosen from the file's name: the `source_name` given to `extract`, else the oldest reference's `original_filename`. Names are metadata only, never paths. The hint is part of the fingerprint, so changing it creates a new extraction. |
| T2 | Very long lines | Add `APP_TEXT_MAX_LINE_CHARS` (default 100,000). Longer lines are cut, with warning `line_truncated` and status `partial`. |

## Answers that changed or tightened a recommendation
- **D9, F10 (added 2026-12-18):** reconcile the specs with the Phase 0 issues: Web mode is built first (#31), and Tier 1 also covers DOCX and importer HTML (#30). The G6 "not equivalent" case was confirmed as weak evidence.
- **A1, A2, A10:** official OpenAI and Anthropic SDK adapters plus the fake provider; no local-model runtime or OpenAI-compatible adapter yet.
- **A3:** consent for every submission sent externally, never remembered across a course.
- **A4:** the OS credential store is preferred; `.env` is the fallback.
- **D1:** never download the course package without the full consent screen.
- **F2:** the bundled PDFium binaries are audited too (first audit in the file-ingestion spec, §7).
- **G6:** a successful equivalence check never awards credit by itself; failed or inconclusive means "not checked".
- **N3, N9:** sample thresholds are heuristics; the model may only choose error categories from a fixed list.
- **X2, X6:** the WebAssembly runtime is only a candidate until the spike passes; never fall back to host subprocesses; fail closed if limits can't be enforced.
- **U5:** hardening before the first state-changing endpoint, treated as defence in depth.
- **C3, C5:** no recurring hosting costs without a separate decision; local backup/restore first.

Approval is at specification level only and does not authorize implementing optional or deferred features early.

## Asking new questions
When a new spec needs owner decisions, list them in a table here with a new prefix, an ID per question and a recommendation. The owner answers in a PR comment, one line per ID (`X1: ok`, `X2: no, use …`, `X3: ?`). The answers are then recorded in one PR that updates `docs/DECISIONS.md` and the spec's decision table together (D-021, Q3).
