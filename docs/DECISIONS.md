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

## Open decisions
- Specific AI providers/models.
- Detailed CSV schemas and JSON backup format.
- Supported OCW page/resource patterns for initial importer.
