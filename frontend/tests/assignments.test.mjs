import assert from "node:assert/strict";
import { test } from "node:test";

import {
  assignmentPath,
  canDelete,
  confirmDelete,
  createPath,
  createDeadline,
  createMutationGate,
  createRequestVersion,
  persistedEditValues,
  deadlinePatch,
  deadlineState,
  displayDeadline,
  formatDay,
  formatDeadline,
  recentWork,
  filterAssignments,
  groupByDeadline,
  scheduledAssignments,
} from "../lib/assignments.mjs";

test("filter and sort personal deadlines without changing input", () => {
  const rows = [
    { course_id: "a", completion_status: "completed", personal_deadline: null },
    { course_id: "a", completion_status: "not_started", personal_deadline: "2026-12-31T12:00:00Z" },
    { course_id: "b", completion_status: "skipped", personal_deadline: null },
  ];
  assert.deepEqual(filterAssignments(rows, "a", ""), [rows[1], rows[0]]);
  assert.deepEqual(filterAssignments(rows, "", "skipped"), [rows[2]]);
});

test("UTC display and explicit deadline clearing", () => {
  assert.equal(displayDeadline("2026-12-31T12:00:00+07:00"), "2026-12-31T05:00:00.000Z");
  assert.equal(displayDeadline(null), "Not set");
  assert.deepEqual(deadlinePatch(""), { clear_deadline: true });
  assert.deepEqual(deadlinePatch("2026-12-31T12:00"), {
    personal_deadline: "2026-12-31T12:00:00.000Z",
  });
});

test("missing dates are never overdue and terminal states are closed", () => {
  const row = { completion_status: "not_started", personal_deadline: null };
  assert.equal(deadlineState(row, Date.now()), "Unscheduled");
  assert.equal(deadlineState({ ...row, completion_status: "skipped" }, Date.now()), "Closed");
  assert.equal(deadlineState({ ...row, completion_status: "completed" }, Date.now()), "Closed");
});

test("API paths and deletion policy match PR 41", () => {
  assert.equal(assignmentPath("a/b"), "/api/assignments/a%2Fb");
  assert.equal(createPath("a/b"), "/api/courses/a%2Fb/assignments");
  assert.equal(canDelete({ source: "provider" }), false);
  assert.equal(canDelete({ source: "user" }), true);
});

test("create omits blank deadline while patch clears it", () => {
  assert.deepEqual(createDeadline(""), {});
  assert.deepEqual(createDeadline("2026-12-31T12:00"), {
    personal_deadline: "2026-12-31T12:00:00.000Z",
  });
  assert.deepEqual(deadlinePatch(""), { clear_deadline: true });
});

test("overlapping writes are rejected synchronously and the gate releases afterwards", async () => {
  const gate = createMutationGate();
  let complete;
  let calls = 0;
  const first = gate.run(
    () =>
      new Promise((resolve) => {
        calls += 1;
        complete = resolve;
      }),
  );
  assert.equal(gate.isBusy(), true);
  assert.deepEqual(
    await gate.run(async () => {
      calls += 1;
    }),
    { started: false },
  );
  assert.equal(calls, 1);
  complete("saved");
  assert.deepEqual(await first, { started: true, value: "saved" });
  assert.equal(gate.isBusy(), false);
  assert.deepEqual(await gate.run(async () => "next"), { started: true, value: "next" });
});

test("failed write releases the lock, and saved values stay available to revert to", async () => {
  const gate = createMutationGate();
  await assert.rejects(
    gate.run(async () => {
      throw new Error("backend rejected deadline");
    }),
    /backend rejected deadline/,
  );
  assert.equal(gate.isBusy(), false);
  const server = { personal_deadline: "2026-12-30T08:00:00Z", completion_status: "not_started" };
  assert.deepEqual(persistedEditValues(server), {
    deadline: "2026-12-30T08:00",
    status: "not_started",
  });
});

test("work is grouped by deadline state, never overdue under upcoming", () => {
  const now = Date.parse("2026-12-24T12:00:00Z");
  const row = (id, personal_deadline, completion_status = "not_started") => ({
    id,
    personal_deadline,
    completion_status,
  });
  const ids = (rows) => groupByDeadline(rows, now).map(([s, r]) => [s, r.map((x) => x.id)]);
  assert.deepEqual(
    ids([
      row("done", "2026-12-01T00:00:00Z", "completed"),
      row("past", "2026-12-24T12:00:00Z"),
      row("next", "2026-12-24T12:00:01Z"),
      row("none", null),
      row("skipped", null, "skipped"),
    ]),
    [
      ["Overdue", ["past"]],
      ["Upcoming", ["next"]],
      ["Unscheduled", ["none"]],
      ["Closed", ["done", "skipped"]],
    ],
  );
  assert.deepEqual(ids([]), []);
});

test("stale refresh responses cannot replace newer server state", () => {
  const requests = createRequestVersion();
  const earlier = requests.next();
  const latest = requests.next();
  assert.equal(requests.isCurrent(earlier), false);
  assert.equal(requests.isCurrent(latest), true);
  requests.invalidate();
  assert.equal(requests.isCurrent(latest), false);
});

test("deletion requires user origin and an affirmative confirmation", () => {
  let prompts = 0;
  const decline = () => {
    prompts += 1;
    return false;
  };
  assert.equal(confirmDelete({ source: "provider" }, decline), false);
  assert.equal(prompts, 0);
  assert.equal(confirmDelete({ source: "user" }, decline), false);
  assert.equal(prompts, 1);
  assert.equal(
    confirmDelete({ source: "user" }, (message) => {
      assert.match(message, /cannot be undone/);
      return true;
    }),
    true,
  );
});

test("a deadline is overdue from its exact instant, as in the backend", () => {
  const at = Date.parse("2027-01-15T17:00:00Z");
  const row = { completion_status: "not_started", personal_deadline: "2027-01-15T12:00:00-05:00" };
  assert.equal(deadlineState(row, at - 1), "Upcoming");
  assert.equal(deadlineState(row, at), "Overdue");
  assert.equal(deadlineState(row, at + 1), "Overdue");
});

test("scheduled work is open, dated and sorted by instant rather than by text", () => {
  const row = (id, personal_deadline, completion_status = "not_started") => ({
    id,
    personal_deadline,
    completion_status,
  });
  const rows = [
    row("later", "2026-12-24T20:00:00Z"),
    row("sooner", "2026-12-25T01:00:00+07:00"), // 18:00Z, but sorts last as text
    row("overdue", "2026-12-20T00:00:00Z", "in_progress"),
    row("none", null),
    row("invalid", "2026-12-24T20:00"),
    row("done", "2026-12-01T00:00:00Z", "completed"),
    row("skipped", "2027-12-01T00:00:00Z", "skipped"),
  ];
  const before = [...rows];
  const now = Date.parse("2026-12-24T12:00:00Z");
  assert.deepEqual(
    scheduledAssignments(rows, now).map((r) => r.id),
    ["overdue", "sooner", "later"],
  );
  assert.deepEqual(rows, before);
});

test("deadlines are written in words, in UTC, whatever offset they were stored with", () => {
  assert.equal(formatDeadline("2026-12-31T23:30:00-02:00"), "1 Jan 2027, 01:30 UTC");
  assert.equal(formatDeadline("2027-03-04T05:06:59.999Z"), "4 Mar 2027, 05:06 UTC");
  assert.equal(formatDeadline(null), "Not set");
  assert.equal(formatDeadline("2026-12-31T23:30"), "Invalid deadline");
  assert.equal(formatDay("2027-02-01"), "1 Feb 2027");
  assert.equal(formatDay(null), "");
  assert.equal(formatDay("2027-13-01"), "2027-13-01", "never invents a month");
});

test("recent work lists started work, then the latest finished, and nothing else", () => {
  const row = (id, completion_status, completed_at = null) => ({
    id,
    completion_status,
    completed_at,
  });
  const rows = [
    row("new", "not_started"),
    row("old", "completed", "2026-12-01T00:00:00Z"),
    row("latest", "completed", "2026-12-20T00:00:00+07:00"),
    row("undated", "completed"),
    row("started", "in_progress"),
    row("skipped", "skipped"),
  ];
  assert.deepEqual(
    recentWork(rows).map((r) => r.id),
    ["started", "latest", "old"],
  );
  assert.equal(recentWork(rows, 1).length, 1);
});
