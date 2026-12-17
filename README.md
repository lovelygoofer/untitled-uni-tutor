# Open University (working title)

A local-first academic management platform for individually importing MIT OpenCourseWare courses, organizing their materials, managing coursework, and providing explainable AI-assisted grading.

**Requirements baseline:** v0.2.0  
**Current phase:** Phase 0 — foundation and OCW importer  
**First test course:** undecided

## Principles
- Local-first: academic records and files remain on the user's machine.
- Import one user-selected course at a time; never bulk-import the OCW catalog.
- Preserve the official syllabus while allowing a customizable personal schedule.
- Explain grading, partial credit, uncertainty, and feedback.
- Keep AI providers replaceable.
- SQLite is the source of truth; CSV supports portable tabular records; JSON backup/restore is planned for full-fidelity metadata.
- Preserve source URLs, attribution, and resource-level licensing metadata.

## Documentation
- [Product specification](docs/SPEC.md)
- [Architecture](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Agent instructions](AGENTS.md)
- [Decision log](docs/DECISIONS.md)
- [Initial database schema](database/schema.sql)

## Proposed stack
Next.js + React + TypeScript + Tailwind CSS; Python + FastAPI; SQLite + SQLAlchemy; local filesystem storage; provider-independent AI adapters. Validate and pin package versions during setup.

## Phase 0 target
Start locally, search for an individual MIT OCW course, confirm its edition, import syllabus/resource metadata, selectively download permitted resources, and display the course workspace. Reliability comes before visual polish.