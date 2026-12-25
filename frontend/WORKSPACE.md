# Course workspace integration

The workspace is connected to the importer API from issue #31 (see docs/API.md and
`/api/docs` for exact schemas).

| Screen           | Component                                                                            | API                                                                                                                      |
| ---------------- | ------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------ |
| Dashboard        | `CourseLibrary` (`CourseDirectory`), `StudyOverview`                                 | `GET /api/courses`, `GET /api/assignments`                                                                               |
| My Courses       | `CourseLibrary`                                                                      | `GET /api/courses`, `GET /api/imports`                                                                                   |
| Import           | `ImportWizard`                                                                       | `/api/imports/search`, `POST /api/imports`, inventory, selection, retry, cancel                                          |
| Course workspace | `CourseWorkspace` (the six `sections` from `lib/workspace.mjs`)                      | `GET /api/courses/{id}`, `/resources`, `PATCH /api/syllabus-items/{id}`, assignments, submissions                        |
| AI study tools   | `ResourceSummaries` ("AI summary" on each resource), `CourseQuestions` (Ask section) | `GET/POST /api/courses/{id}/resources/{resource_id}/summaries`, `POST /api/courses/{id}/questions`, `GET /api/ai/status` |
| Assignments      | `AssignmentBoard`                                                                    | `GET/POST/PATCH/DELETE` assignment routes                                                                                |

Lectures and Readings are views of the course's resources by category. Progress comes
from the course `progress` object; an unknown value is not shown as zero. Official
syllabus and personal schedule stay separate, solutions stay hidden until revealed,
and source links go through `safeSourceUrl`.

**Syllabus and specifications (#80).** The Syllabus section shows the source's own syllabus page (`official_syllabus` from `GET /api/courses/{id}`) as headings, paragraphs, lists and tables in source order, with a link to the original. It is rendered as text, never as HTML. Below it, _Course pages and your progress_ lists every course page with its completion checkbox and planned date; that personal record is kept separately from the source and survives a refresh. When a course has no syllabus page the section says so and links to the source; course metadata or navigation is never shown in its place. Courses imported before #80 show the syllabus text without headings until they are refreshed. Catalogue facts (course number, term, level, instructors, departments, topics, resource types) are in the _Course specifications_ disclosure in Overview.

Reads use `apiGet` with cancellation; every mutation goes through `apiWrite` (U5),
including submission uploads, which send base64 file content as JSON.

**Search, lectures and uploads (#49).** Each search result says how it matched (exact
number, cross-listed, related, title or address) and lists its other numbers. The last
results stay in memory while the app is open, so leaving the importer and returning does
not repeat a slow search; a reload keeps only the query. Lectures states its total and the
count of each type. Uploads are checked against `GET /api/submissions/limits` before a
file is read, and a failed text extraction is explained separately from the upload.

## AI study tools

Summaries and course Q&A call only the backend (PR #73); the browser never contacts an AI
provider and holds no keys. `GET /api/ai/status` is read once per workspace: when a task is
not ready (`not_configured`, `consent_required`, `missing_credentials`) its button is
disabled with the reason, and the backend still refuses anything it must.

- **Summaries.** Each resource row has an "AI summary" toggle. It lists stored summaries,
  newest first, with the current one shown and earlier ones kept under "Earlier summaries".
  Generating adds a new summary; nothing is replaced. Provenance comes from the response:
  source resource, extraction status and partial flag, size and parts, provider, model,
  prompt version, AI calls and tokens. A resource without a saved file, or whose extraction
  is pending, failed or found no text (`state`, `extraction_outcome`, `extraction_error`
  from the resource list), cannot be summarized and says why.
- **Q&A.** Questions are scoped to the open course. Answers show their citations as links to
  the cited source cards (resource, location label, excerpt, and the saved file when the
  resource belongs to this course). `insufficient_evidence` is shown as "Not enough evidence",
  with the reason, never as an answer. Answers are not stored by the backend, so the thread
  lasts while the workspace is open.
- Requests use a synchronous gate (`createMutationGate`), so a double click sends one
  request. Logic is in `lib/study.mjs` (unit tests: `tests/study.test.mjs`); the browser
  regression `browser/study.mjs` drives the real pages against fixed API responses.

## Verification

Run npm ci, npm test and npm run check from frontend. With the app running on port 3000, `node browser/accessibility.mjs` and `node browser/study.mjs` run the Chromium regressions (Playwright). Tests use Node's built-in
test runner and synthetic unit inputs only.

**Keyboard and layout (#48).** `browser/accessibility.mjs` covers the importer, assignment
board and dashboard; `browser/workspace.mjs` covers the course workspace and submissions.
Both complete the flows with the keyboard only, require a visible focus outline at every
step, and check for overflow at 360, 390, 768, 1024 and 1440 px with a 131-character file
name. The course sections are ordinary buttons in a `nav` (Tab and Enter, with
`aria-current`), not ARIA tabs, so arrow keys do not switch sections.

A control that is disabled while it saves loses keyboard focus. `useKeepFocus`
(components/ui/) gives it back afterwards; use it for any new control that does this.

Limitations: the checks run in Chromium only, and no screen reader has been used. They
check names, roles and live regions, not how these are read out.
