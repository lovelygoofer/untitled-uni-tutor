# Development Roadmap

## Phase 0 — Foundation and OCW importer (immediate)
- Initialize repository, frontend/backend, linting, formatting, tests.
- Configure local settings and `.env.example`.
- Set up SQLite, SQLAlchemy, migrations.
- Model courses, editions, resources, syllabus.
- Build a basic dashboard shell.
- Implement OCW discovery and edition confirmation.
- Parse syllabus/resources for representative course pages.
- Build resource inventory and selective downloads.
- Preserve URLs, attribution, license metadata.
- Add import report, retry, and saved HTML fixtures.

**Exit criteria:** app runs locally; user searches by code/name/URL, confirms edition, imports syllabus/resource metadata, selects permitted resources, downloads them, and sees the course workspace. Failures are reported safely. Importer tests do not rely solely on live OCW.

**Out of scope:** AI grading, complex analytics, full calendar, multiple providers, visual polish.

## Phase 1 — Course dashboard
Course overview/navigation; syllabus browser; lecture/reading pages; assignment pages; personal deadlines and schedule; completion tracking; resource library; audit log; basic CSV exports.

**Exit:** imported course can be browsed and managed locally.

## Phase 2 — Document processing and AI
Upload validation; PDF/DOCX/text/image extraction; AI provider abstraction; per-task model configuration; optional grounded summaries; course-aware document Q&A; JSON backup/restore foundation.

**Exit:** user can upload supported materials, request grounded summaries, and ask questions about course documents.

## Phase 3 — Hybrid grading
Submission lifecycle; rubric/solution association; structured per-question evaluation; partial credit/rationale; provisional grades when references are missing; confidence/uncertainty; immutable history and reassessment; CSV grade export.

**Exit:** user submits coursework and receives explainable persisted feedback.

## Phase 4 — Academic intelligence
Grade trends; topic-level performance; recurring error detection; completion analytics; progress reports; schedule insights.

**Exit:** academic history supports useful reporting without presenting speculative AI interpretations as facts.

## Phase 5 — Expansion
Additional open course providers; more formats; isolated programming evaluation; exam/practice mode; revision planning; cross-course analytics; richer reports.

## Delivery policy
Build one tested vertical slice at a time. Do not implement later-phase UI as a substitute for reliable course data, persistence, and import behavior.