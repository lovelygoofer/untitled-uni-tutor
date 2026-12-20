# Open Questions for the Owner

**Nothing is open right now.** T1–T2 (issue #37) were approved on 2026-12-20 and recorded as D-024. E1–E10 (Tier-1 extraction, issue #30) were approved by the owner on 2026-12-20 and recorded as D-023. Every earlier question was answered by the owner on PR #26 (2026-12-18) and recorded in `docs/DECISIONS.md`. Each spec's decision table shows the owner's answer next to the original recommendation.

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
| E1–E10 | [Tier-1 extraction implementation](../EXTRACTION.md) | #30 | D-023 |
| T1–T2 | [Text, Markdown, code and caption parsers](../EXTRACTION.md) | #37 | D-024 |

## Resolved: text, Markdown, code and caption parsers (T1–T2, issue #37)

| ID | Question | Accepted decision |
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
- **E9 (2026-12-20):** on Linux and Windows, an extraction fails safely (`memory_limit_unavailable`) when the memory limit can't be applied, instead of parsing without it (the recommendation was to continue). macOS is unsupported for this target.
- **C3, C5:** no recurring hosting costs without a separate decision; local backup/restore first.

Approval is at specification level only and does not authorize implementing optional or deferred features early.

## Asking new questions
When a new spec needs owner decisions, list them in a table here with a new prefix, an ID per question and a recommendation. The owner answers in a PR comment, one line per ID (`X1: ok`, `X2: no, use …`, `X3: ?`). The answers are then recorded in one PR that updates `docs/DECISIONS.md` and the spec's decision table together (D-021, Q3).
