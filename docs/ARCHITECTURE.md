# Architecture

**Status:** proposed Phase 0 baseline  
**Principle:** modular monolith first; split services only when justified.

## 1. High-level design
Browser UI (Next.js/React/TypeScript) → FastAPI backend → application/service modules:
- Course importer (MIT OCW retrieval/parsing/download)
- Academic services (courses, syllabus, assignments, submissions, records)
- AI orchestration (provider adapters, summarization, retrieval, grading)
- SQLite database and local file store

Avoid premature microservices and multiple autonomous agents.

## 2. Proposed stack
- Frontend: Next.js, React, TypeScript, Tailwind CSS
- Backend: Python + FastAPI
- Persistence: SQLite + SQLAlchemy; Alembic migrations
- Files: content-addressed `FileStore` in an application-managed local directory, shared by importer, uploads and submissions (D-014, F6); layout and recovery in `docs/STORAGE.md`
- PDF: pypdfium2 (permissive licence; PyMuPDF rejected because it is AGPL-3.0; D-014, F2)
- Tier-1 extraction (PDF, DOCX, importer HTML in #30; text, Markdown, code and captions in a follow-up) in a separate parser process; details, limits and licence audit in `docs/EXTRACTION.md`
- DOCX: maintained DOCX parser
- Images: OCR adapter; none enabled by default, RapidOCR optional, vision through the AI layer with per-file consent (D-014, F3)
- AI: provider adapter interface with per-task configuration; official Anthropic and OpenAI SDKs plus a fake provider first (D-016)
- Backend tests: pytest

Validate current package versions during setup and pin dependencies.

## 3. Backend boundaries
`courses`: course/edition records.  
`ocw`: search, retrieval, parsing, resource discovery/download.  
`syllabus`: normalized syllabus structure and provenance.  
`resources`: files, license metadata, storage paths, download state.  
`assignments`: assignment metadata and deadlines.  
`submissions`: upload validation, storage, extraction.  
`grading`: rubrics, solution references, immutable evaluations, reassessment.  
`academic_records`: progress, grade views, audit events, CSV/JSON.  
`ai`: provider interfaces, model routing, prompt/version metadata.  
`common`: configuration, errors, logging, security.

## 4. Importer
Use a provider interface even while OCW is the only provider:
- search_courses(query)
- resolve_course(url_or_identifier)
- fetch_course_metadata(course_ref)
- parse_syllabus(course_page)
- discover_resources(course_ref)
- download_resource(resource_ref, destination)

Pipeline: resolve query → show candidate editions → user confirms → fetch metadata → parse normalized records → show inventory → selectively download permitted resources → persist report.

Do not rely on one brittle selector or assume every course uses the same page structure. Use saved HTML fixtures from representative courses. Prefer stable structured metadata where available; otherwise use resilient parsing with tests. Keep source provenance. Treat retrieved content as untrusted.

## 5. Resource metadata
Track type/title, course and syllabus/assignment relationships, original URL, local relative path, MIME type, size, content hash, download status, retrieval time, attribution/license notice, and source of license notice. Keep course content out of Git by default.

## 6. AI abstraction and cost
Application logic depends on internal interfaces, not vendor SDKs. Configure provider/model per task. Persist provider, model, prompt version, timestamp, and evaluation metadata; never secrets. Use inexpensive models for routine summaries/extraction where quality is adequate and stronger models for ambiguous grading. Allow fallback and user configuration.

## 7. Grading pipeline
Preserve original submission → extract derived text/images/code → associate with questions → load instructions/rubric/solution → evaluate structured per-part scores/rationale/confidence → validate bounds/schema → save immutable evaluation → display result and allow reassessment. Use deterministic tests where appropriate, but isolate all untrusted code execution.

## 8. Storage and portability
SQLite stores normalized entities; filesystem stores source files, uploads, generated artifacts. Store relative paths where practical. CSV schemas should be documented/versioned; CSV import previews and validates before applying. JSON backup/restore covers metadata; file backup includes referenced files and manifest.

## 9. Security and reliability
Keep keys server-side; validate file type/size/path; generate storage filenames; prevent path traversal; treat documents/HTML/OCR as untrusted; never execute uploaded code on host; design isolated runner with threat model/resource limits; use polite OCW request rates/timeouts; atomic file writes and DB transactions; make imports idempotent where practical.

## 10. Repository layout
```
/
├── AGENTS.md
├── README.md
├── .gitignore
├── .env.example          backend configuration template
├── docs/                 SPEC, ARCHITECTURE, ROADMAP, DECISIONS, API
├── database/
│   └── schema.sql        logical schema reference
├── backend/
│   ├── app/
│   │   ├── api/          routes (thin; call services)
│   │   ├── core/         configuration, error handling
│   │   ├── db/           engine, sessions, base model, column types
│   │   ├── models/       SQLAlchemy models
│   │   ├── schemas/      Pydantic models
│   │   ├── services/     application logic
│   │   └── main.py
│   ├── alembic/          migrations (source of truth for the real schema)
│   └── tests/
├── frontend/
│   ├── app/              routes and layout
│   ├── components/
│   └── lib/              API client, hooks, configuration
└── data/                 local database and files (git-ignored)
```
Tests live next to the code they test (`backend/tests/`; frontend checks run through `npm run check`) instead of a root `tests/` folder, so each side can be installed and checked on its own. The backend modules listed in section 3 become sub-packages of `models/`, `schemas/`, `services/` and `api/routes/` as they are implemented.
