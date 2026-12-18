# Open Questions for the Owner

Every decision from every specification, in one place. **Nothing here is decided until the owner answers.** Once answered, the decisions go into `docs/DECISIONS.md` and each spec's decision table is updated from "Pending" to the answer.

## How to answer
Reply in a comment on the pull request that adds this file, one line per decision, using its ID:

```
D1: ok
D3: no, use <your choice>
F2: ok, but <change>
A1: ?   <- want more detail before deciding
```

- `ok` means "accept the recommendation as written".
- Anything else is taken as your decision or a change to the recommendation.
- IDs you leave out stay **Pending**. You can answer in several comments.
- You can answer a whole spec at once, e.g. `G*: ok` or `G*: ok except G6: no`.

| Prefix | Specification | Issue | Status of the spec |
|---|---|---|---|
| D | [OCW course importer](ocw-importer.md) | #5 | merged (revision 2) |
| F | [File ingestion, parsing and OCR](file-ingestion.md) | #6 | merged (revision 2) |
| G | [Explainable hybrid grading](grading.md) | #8 | merged (revision 2) |
| A | [Provider-independent AI integrations](ai-integrations.md) | #7 | proposed (separate PR) |
| N | [Advanced academic analytics](analytics.md) | #9 | proposed (separate PR) |
| X | [Isolated code execution](code-execution.md) | #10 | proposed (separate PR) |
| U | [Optional authentication and multi-user](auth-multi-user.md) | #11 | proposed (separate PR) |
| C | [Optional cloud deployment](cloud-deployment.md) | #12 | proposed (separate PR) |

Links to the proposed specs work once their PRs are merged; until then, read them in their PRs.

## Answer these first
These decide the shape of the next implementation work (Phase 0 and the file store it depends on):

- **D1, D3, D8, F6** — how the importer gets and stores course files, and how background jobs run.
- **F1, F2** — which formats come first and the PDF library.
- **A1, A3, A4** — which AI provider comes first, consent, and where keys live (grading can't start without these).
- **U5** — small local security hardening that can be done right away.

---

## D — OCW course importer (#5)
| ID | Question | Recommendation |
|---|---|---|
| D1 | Is downloading the official course zip, then keeping only the selected files, consistent with D-003 "selective downloads"? | Yes, with the consent screen, quota and cleanup. Package mode by default, Web mode as fallback. |
| D2 | Which OCW patterns are supported first? | Courses on the current OCW platform that publish `data.json`. PDFs plus caption/transcript files. Videos link-only by default, archive.org download optional. |
| D3 | How do background jobs run? | One in-process worker with job state in SQLite. No external queue. |
| D4 | Does a refresh keep user edits? | Yes, through `overrides_json`, with conflicts flagged for review. |
| D5 | How are rights handled? | Rights classes with verbatim source data kept. `restricted` and `unknown` are link-only, with no user override in the first version. |
| D6 | Size limits and retry policy? | As in the spec (§6.2–6.4), all configurable through `APP_*` settings. |
| D7 | Libraries? | `httpx`, stdlib `zipfile` and `xml.etree`, `beautifulsoup4` with the built-in parser, `nh3`. |
| D8 | Where are imported files stored? | In the shared file store from the file-ingestion spec; no importer-specific layout. |

## F — File ingestion, parsing and OCR (#6)
| ID | Question | Recommendation |
|---|---|---|
| F1 | Which formats are in the first release? | Tier 1: PDF text, TXT, Markdown, code, captions. DOCX and OCR in tier 2. |
| F2 | Which PDF library? | `pypdfium2` (permissive licence) instead of the AGPL-licensed PyMuPDF; update `ARCHITECTURE.md`. |
| F3 | Default local OCR engine? | None enabled by default; RapidOCR as the optional local engine; vision through the AI layer with per-file consent. |
| F4 | How are tables, equations, handwriting and code represented? | The block schema in the spec. Math as LaTeX only from vision or manual input, always labelled with its source. |
| F5 | Search index? | SQLite FTS5 now; semantic search deferred. |
| F6 | One shared file store? | Yes: a content-addressed store used by the importer, submissions and uploads. |
| F7 | How do parsers run? | Process separation with time, page, pixel and size limits. Explicitly not a sandbox. |
| F8 | Deletion and retention? | Trash, then explicit permanent deletion; reference-aware blob cleanup; academic records tombstoned rather than cascaded away. |
| F9 | Which extraction is "active"? | The rule in §4.3: a worse reprocessing result never replaces a successful one. |

## G — Explainable hybrid grading (#8)
| ID | Question | Recommendation |
|---|---|---|
| G1 | Which assignment types come first? | 18.01SC problem sets and exams with official solutions, from typed answers and text PDFs first. Handwriting once the vision path is reliable. Essays later. Code only after #10. |
| G2 | How to grade when no points exist? | Three modes: `points` (known maximum, labelled), `verdict` (no point scale), `feedback_only`. No invented numeric grades. |
| G3 | What makes a result final? | Saved as unreviewed; the user explicitly accepts. AI evaluation, user-accepted evaluation and official grade are kept distinct. Reassessment creates a new record. |
| G4 | Schema changes to `evaluations`? | Basis flags, provisional reasons tagged by origin, and categorical confidence separately for source and model, replacing `status` and `REAL confidence`. |
| G5 | When are official solutions shown? | Hidden by default; unlocked by a genuinely submitted attempt (never a draft) or an explicit early reveal recorded in the audit log. |
| G6 | Optional SymPy equivalence check? | Yes, as supporting evidence only, with safe parsing, a separate process and limits. A failed check never means "wrong". |
| G7 | Must the user confirm the structure before grading? | Yes: question and part boundaries, solution links and point allocations. AI may suggest. |
| G8 | Grade question by question? | Yes; each question validated independently; totals computed in code. |
| G9 | Evidence trail? | Every deduction references the answer step, the solution or rubric step and the reasoning, shown together. |
| G10 | Retention of academic records? | `RESTRICT` foreign keys and tombstones on permanent deletion. |

## A — AI integrations (#7)
| ID | Question | Recommendation |
|---|---|---|
| A1 | Which providers first? | `anthropic` (official SDK) + `openai_compatible` (covers local runtimes such as Ollama and LM Studio, and compatible hosted services) + a `fake` provider for tests. |
| A2 | Local models in the first contract? | Yes, through `openai_compatible` on `localhost`, marked local. |
| A3 | Consent before sending personal work to a provider? | External AI off by default; consent per category; submissions asked every time unless remembered for a course; every AI button names where data goes. |
| A4 | Where do API keys live? | Environment variable / `.env` by default; optional OS credential store via `keyring`. Never in SQLite or the browser. |
| A5 | Which usage and cost information is shown? | Tokens and estimated cost per result; a usage page by day, task and course with CSV export; optional soft monthly budget. Costs from an editable price table, labelled as estimates. |
| A6 | Store full prompts and responses? | Off by default; metadata, hashes and source references always stored. |
| A7 | Fall back to another model on failure? | No silent fallback. Optional explicit fallback profile per task, always recorded and shown. |
| A8 | Cache AI results? | Summaries and Q&A only, when every input matches; never grading. |
| A9 | Embeddings / semantic search? | Deferred; FTS5 for now. |
| A10 | New dependencies? | `anthropic`, `httpx`, optional `keyring`. |

## N — Analytics (#9)
| ID | Question | Recommendation |
|---|---|---|
| N1 | Which metrics are useful for a self-directed student? | Progress, next up, schedule adherence and workload, results per assignment, trends, topics to review, recurring errors. Nothing predictive. |
| N2 | Deterministic first? | Yes. AI explanations later, on request, labelled and checked. |
| N3 | Minimum sample sizes? | Trend: 5 evaluations over 3 weeks. Topic: 3 items from 2 assignments. Recurring error: 3 items from 2 assignments. Adherence: 3 deadlines. Configurable heuristics. |
| N4 | Essential vs decorative views? | Tables first (results table is the core view); progress, workload, adherence, trends when allowed. Radar charts, heat maps, streaks and composite scores deferred. |
| N5 | Which evaluations count? | Only user-accepted ones by default, latest per submission; unreviewed AI results only through a labelled toggle. |
| N6 | Recalculate or keep history? | Live recalculation, plus user-saved snapshots that never change. |
| N7 | Compare across courses? | Off by default; side by side only, for matching grading modes. |
| N8 | Export format? | CSV per table and a JSON report with formula versions and record IDs. |
| N9 | Add finer error categories to grading issues? | Yes, an optional `category` from a fixed, versioned list (a small change to the grading schema). |

## X — Isolated code execution (#10)
| ID | Question | Recommendation |
|---|---|---|
| X1 | First language? | Python, standard library only. |
| X2 | Isolation technology on Windows? | WebAssembly (Wasmtime + CPython for WASI) first, after a feasibility spike on your machine. A hardened container runner (Docker/Podman on WSL 2) later for other languages. Windows Sandbox and plain subprocesses rejected. |
| X3 | Local or remote sandbox? | Local only. Remote only with consent and a separate decision. |
| X4 | How are runtimes and dependencies updated? | Hash-pinned manifest changed through PRs; old runtimes kept; packages vendored at build time, never installed at run time. |
| X5 | Network access in runs? | Always off, with no setting to turn it on in the first release. |
| X6 | Default limits? | 10 s, 256 MB, 64 KB output per stream, 200 files, 50 MB disk; global maxima cap assignments. |
| X7 | Role in grading? | Evidence only, never a score by itself. |
| X8 | When? | Phase 5, and the spike only when a course with programming assignments is chosen. |

## U — Authentication and multi-user (#11)
| ID | Question | Recommendation |
|---|---|---|
| U1 | Which need: profiles on one device, remote access by you, or independent users? | None urgently. Profiles are solved by Windows accounts; remote access is the only one worth designing; independent users have no use case. |
| U2 | Support independent users? | Defer (effectively no for now), and record it so it isn't silently reopened. |
| U3 | Remote access by the owner? | Defer until C is decided. If wanted: one owner account, Argon2id, server-side sessions, HTTPS, only through a private network. |
| U4 | Are separate Windows accounts enough for separate people? | Yes. Document per-account data folders in the README. |
| U5 | Local hardening now? | Yes, a small PR: refuse non-loopback binding without auth, Host header check, JSON-only plus custom header for state-changing requests. |
| U6 | Libraries if authentication is ever needed? | `argon2-cffi` or `pwdlib`; an established WebAuthn library for passkeys. |
| U7 | Prepare the schema for multi-user now? | No; keep scoping in services. |

## C — Cloud deployment (#12)
| ID | Question | Recommendation |
|---|---|---|
| C1 | What is the concrete use case? | Using the app from your other devices. |
| C2 | Own devices or multi-user hosting? | Own devices only. |
| C3 | Budget and privacy? | Prefer the free option (reach the home PC over a private VPN); if a server, a small fixed-price one you choose, with encrypted backups. |
| C4 | Self-hosted, managed or both? | Self-hostable only. |
| C5 | Build anything now? | No. Backup/restore commands when D-008 is implemented; remote access together with U3 when you want it; a server profile only after that. |
| C6 | Database when hosted? | SQLite on a persistent volume. |
| C7 | Reverse proxy and TLS? | A proxy with automatic certificates (Caddy is simplest) or the VPN's own certificates, chosen when needed. |
| C8 | Backups? | Online SQLite backup + JSON/manifest backup; daily, 7 daily + 4 weekly, encrypted, second location; restore drill required. |

---

## Questions that aren't tied to one spec
| ID | Question | Recommendation |
|---|---|---|
| Q1 | Should answered decisions be recorded in `docs/DECISIONS.md` as D-013 onwards, one entry per spec (e.g. "D-013 — OCW importer decisions D1–D8")? | Yes, one entry per spec listing each decision, so the log stays readable. |
| Q2 | Implementation order after the answers? | File store and extraction tier 1 (#6) → importer (#5) → workspace (Phase 1) → AI layer (#7) → grading (#8) → analytics (#9). U5 can be done at any time. #10, #11 and #12 wait. |
| Q3 | Should agents open one PR per decision group when recording decisions, or one PR for all? | One PR that records all answered decisions and updates each spec's table, so the log and the specs change together. |
