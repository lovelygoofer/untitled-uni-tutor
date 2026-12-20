# Course workspace integration

This frontend-only foundation deliberately makes no speculative course HTTP requests.
On base c8d21e2, GET /api/health is the only implemented endpoint. Existing
SystemStatus continues to use the centralized API client.

## Missing contracts (coordinate with issue #31)

The following are required capabilities, not proposed or implemented URL paths.
Confirm exact paths, response schemas, pagination and identifiers from the
importer OpenAPI before connecting them.

| Capability            | Minimum data needed by UI                                                                               |
| --------------------- | ------------------------------------------------------------------------------------------------------- |
| List imported courses | Stable local ID, title, code, edition, source URL; distinguish successful empty list from error         |
| Read one course       | Same identity, description, source attribution; explicit not-found response                             |
| Official syllabus     | Ordered sections/items, source text and URL, original dates                                             |
| Lectures and readings | Stable item IDs, title, sequence, syllabus association, source links and resource references            |
| Assignments           | Stable ID, title, instructions, official deadline and personal deadline separately; solution visibility |
| Resources             | ID, title, type, original URL, license/attribution, download state, permitted local-open mechanism      |
| Upcoming deadlines    | Course/item identity, personal due date, completion status, timezone semantics                          |
| Progress              | Completed and eligible item counts, or documented equivalent; distinguish unknown from zero             |

CourseDirectory accepts explicit unavailable/loading/error/ready states. Its
ready state renders and filters supplied course summaries, with links to the
dynamic workspace route. No production fixture or browser persistence exists.
CourseWorkspace accepts a verified summary once the detail API is wired.
Until then even a manually entered course URL displays unavailable records,
not a fake course or a claimed 404. Section navigation is local UI state only.

Use apiGet with cancellation for reads and apiWrite for approved mutations
(U5). Do not add direct fetch calls or infer endpoints from database models.
Official syllabus and personal schedule remain separate. Do not expose
solutions by default. Source URLs are restricted to HTTP(S), without credentials.

## Verification

Run npm ci, npm test and npm run check from frontend. Tests use Node's built-in
test runner and synthetic unit inputs only. Browser interaction and live
importer integration remain acceptance work once the API lands.
