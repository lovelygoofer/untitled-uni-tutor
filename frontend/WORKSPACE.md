# Course workspace integration

The workspace is connected to the importer API from issue #31 (see docs/API.md and
`/api/docs` for exact schemas).

| Screen           | Component                                                       | API                                                                                               |
| ---------------- | --------------------------------------------------------------- | ------------------------------------------------------------------------------------------------- |
| Dashboard        | `CourseLibrary` (`CourseDirectory`), `StudyOverview`            | `GET /api/courses`, `GET /api/assignments`                                                        |
| My Courses       | `CourseLibrary`                                                 | `GET /api/courses`, `GET /api/imports`                                                            |
| Import           | `ImportWizard`                                                  | `/api/imports/search`, `POST /api/imports`, inventory, selection, retry, cancel                   |
| Course workspace | `CourseWorkspace` (the six `sections` from `lib/workspace.mjs`) | `GET /api/courses/{id}`, `/resources`, `PATCH /api/syllabus-items/{id}`, assignments, submissions |
| Assignments      | `AssignmentBoard`                                               | `GET/POST/PATCH/DELETE` assignment routes                                                         |

Lectures and Readings are views of the course's resources by category. Progress comes
from the course `progress` object; an unknown value is not shown as zero. Official
syllabus and personal schedule stay separate, solutions stay hidden until revealed,
and source links go through `safeSourceUrl`.

Reads use `apiGet` with cancellation; every mutation goes through `apiWrite` (U5),
including submission uploads, which send base64 file content as JSON.

## Verification

Run npm ci, npm test and npm run check from frontend. Tests use Node's built-in
test runner and synthetic unit inputs only.
