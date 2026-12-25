# Assignments integration

Targets PR #41 at a437c93c155a51f6468705facce76531b85b379d.
Uses the verified list envelopes, create and patch JSON bodies, and empty
204 deletion response. The API client handles 204 without parsing JSON.
Integrated with PR #41; create, edit, complete/skip and delete were checked live
against a running backend.

Personal deadlines use UTC explicitly for both input and display, avoiding
daylight-saving ambiguity. They are written with the month as a word and the
zone, for example `4 Mar 2027, 17:30 UTC`, the same in every locale. This holds on the dashboard, the assignment board, the
course overview, the course assignment list and both create forms, whatever the
browser's time zone. Work is labelled Overdue (due now or earlier, as in the backend's
`deadline_status`), Upcoming, Unscheduled or Closed in text, not only by colour.
The assignment board groups work under those four headings, so overdue work is never
listed as upcoming. Both editors save only on request, treat a blank field as "clear",
keep what was typed when a save fails, and offer Revert.
`useDeadlineClock` updates those labels every 30 seconds while a page stays open.
`browser/deadlines.mjs` checks this in four time zones.

A **planned date** on a course page is a calendar date (`YYYY-MM-DD`), not an instant. It
is sent and shown as typed, whatever the time zone, and saved only on request: a date
input already has a value (year 0002) while the year is being typed. The browser decides
the field order inside the input, so the saved date is also written in words below it (`4 Mar 2027`). Official deadlines are read-only source strings.
Completion and skipping use the patch endpoint; only source=user exposes
deletion. Successful writes reload server records; no optimistic persistence.
Tests cover pure presentation and request path helpers.

## AI-assisted evaluation and review

"Submissions and evaluation" on an assignment opens the submission panel. Below the
submitted attempts, `AssignmentEvaluations` (components/evaluations/) connects the
evaluation (PR #74) and review (PR #75) APIs. The browser calls only the backend.

| Feature                                                                                                                     | API                                                             |
| --------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| History per attempt, failed attempts included                                                                               | `GET /api/submissions/{id}/evaluations`                         |
| Evaluate an attempt, or request a reassessment (`supersedes_evaluation_id`, `reassessment_reason`); optional `context_note` | `POST /api/submissions/{id}/evaluations`                        |
| Full evaluation (also used to compare two)                                                                                  | `GET /api/evaluations/{id}`                                     |
| Review history, `review_state`, `allowed_actions`                                                                           | `GET /api/submissions/{id}/evaluations/{evaluation_id}/reviews` |
| Accept, challenge (comment and per-item arguments), dismiss                                                                 | `POST` to the same path                                         |
| The assignment's result (latest-accepted rule)                                                                              | `GET /api/assignments/{id}/accepted-evaluation`                 |
| Readiness and consent                                                                                                       | `GET /api/ai/status` (`assignment_evaluation`)                  |

- **Labels.** Rubric-based and provisional evaluations are labelled differently, and a
  rubric-based one that is provisional says so. Every evaluation shows "AI-assisted
  evaluation. Not an official grade."
- **Totals.** A total appears only when `score.available` is true and the numbers are
  valid (0 ≤ total ≤ max).
- **Review actions.** Offered actions come only from the backend's `allowed_actions`. A
  refused transition shows the backend's `current_state` and allowed actions. Dismiss
  asks for confirmation.
- **No overwriting.** Reviews and reassessments never change an evaluation. A
  reassessment is a new history entry linked with "reassessment of …".
- **Challenge drafts.** A challenge being typed is kept in this tab's `sessionStorage`
  until it is sent, so a failed request or a reload does not lose it.
- **One request at a time.** Each evaluate and review action goes through
  `createMutationGate`, so a double click sends one request.
- **Tests.** Logic is in `lib/evaluations.mjs` (`tests/evaluations.test.mjs`). The browser
  regression `browser/evaluations.mjs` uses a deterministic, stateful fixture backend.
