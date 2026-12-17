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

## Open decisions
- First representative OCW test course.
- Exact package versions.
- Specific AI providers/models.
- Detailed CSV schemas and JSON backup format.
- Supported OCW page/resource patterns for initial importer.
