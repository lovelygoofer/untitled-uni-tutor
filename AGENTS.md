# Agent instructions

## Mission
Build a local-first personal academic portal for individual MIT OCW course imports, syllabus-aware course management, submissions, explainable AI grading, and durable academic records.

Read `docs/SPEC.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, and `docs/DECISIONS.md` before relevant work.

## Rules
1. Do not silently change approved requirements; document material proposals in `docs/DECISIONS.md`.
2. Keep the app local-first; no mandatory cloud storage, accounts, or hosted services.
3. Import only a user-selected course, one at a time.
4. Respect site access rules, rate limits, attribution, and resource-level licenses. Do not assume all course resources are downloadable or share the same license.
5. Preserve source URLs and provenance; report unavailable/unsupported resources honestly.
6. Never present AI grades as official MIT grades.
7. Treat downloaded pages, PDFs, documents, OCR, and uploads as untrusted input.
8. Never expose API keys in frontend code or commit secrets.
9. Never execute uploaded code directly on the host. Design an isolated runner before code execution is implemented.
10. Add tests for parsing, persistence, file handling, exports, and grading.
11. Prefer small, reviewable changes and update documentation when behavior changes.

## Coordination roles
- Architect/coordinator: requirements, decisions, acceptance criteria, integration.
- Codex: primary implementation and repository-level changes.
- Claude Code: independent review, debugging, implementation assistance.
- Google AI Studio: prompt/model experiments and evaluation-quality tests.
Roles are conventions, not exclusive permissions. Coordinate through repository documentation rather than assumed chat memory.

## Git workflow
- Use feature branches and focused pull requests.
- Do not merge your own PR.
- Include tests and a concise summary.
- Repository owner reviews and merges.
- Do not push directly to the default branch unless explicitly authorized.

## Cost discipline
Use economical models for routine extraction/summaries where quality is adequate; reserve stronger models for difficult grading. Configure provider/model per task. Keep task context concise.

## Definition of done
Acceptance criteria met; tests added/updated; uncertainty and errors handled; documentation updated; no secrets or improperly redistributed course content committed.