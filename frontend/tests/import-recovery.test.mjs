import assert from "node:assert/strict";
import { test } from "node:test";
import {
  createActionLock,
  createPollConnection,
  createRequestTracker,
  importAction,
  isNotFound,
  matchLabel,
  recoverableStatuses,
  searchResultsFor,
  visibleImportRuns,
} from "../lib/import-recovery.mjs";

test("recent import history retains all recoverable terminal runs", () => {
  const runs = ["failed", "cancelled", "interrupted", "completed_with_errors", "completed"].map(
    (status) => ({ id: status, status }),
  );
  assert.deepEqual(visibleImportRuns(runs), runs);
  for (const status of runs.slice(0, 4).map((run) => run.status)) {
    assert.equal(recoverableStatuses.has(status), true);
    assert.equal(importAction(status), "View / retry");
  }
  assert.equal(importAction("awaiting_selection"), "Choose downloads");
});

test("restoration distinguishes missing runs from temporary failures", () => {
  assert.equal(isNotFound({ status: 404 }), true);
  assert.equal(isNotFound({ status: 503 }), false);
  assert.equal(isNotFound(new Error("network offline")), false);
});

test("stale restoration or polling responses cannot overwrite a newer result", () => {
  const tracker = createRequestTracker();
  const old = tracker.begin();
  const current = tracker.begin();
  assert.equal(tracker.isCurrent(old), false);
  assert.equal(tracker.isCurrent(current), true);
  tracker.invalidate();
  assert.equal(tracker.isCurrent(current), false);
});

test("cancel, retry and selection actions cannot overlap", async () => {
  const gate = createActionLock();
  let resolve;
  let calls = 0;
  const first = gate.run(
    () =>
      new Promise((next) => {
        calls += 1;
        resolve = next;
      }),
  );
  assert.equal(gate.isLocked(), true);
  assert.deepEqual(
    await gate.run(async () => {
      calls += 1;
    }),
    { started: false },
  );
  assert.equal(calls, 1);
  resolve("cancelled");
  assert.deepEqual(await first, { started: true, value: "cancelled" });
  assert.equal(gate.isLocked(), false);
  await assert.rejects(
    gate.run(async () => {
      throw new Error("failed");
    }),
    /failed/,
  );
  assert.equal(gate.isLocked(), false);
});

test("stale search results are hidden when query changes", () => {
  const entries = [{ provider_course_uid: "a" }];
  assert.equal(searchResultsFor("18.02", "18.01", entries), null);
  assert.equal(searchResultsFor(" 18.01 ", "18.01", entries), entries);
  assert.equal(searchResultsFor("18.01", "18.01", null), null);
});

test("poll failure remains visible and a successful poll clears it", () => {
  const connection = createPollConnection();
  assert.equal(connection.message(), null);
  const warning = connection.fail("Backend unavailable");
  assert.match(warning, /Backend unavailable/);
  assert.match(connection.message(), /progress may be out of date/);
  assert.equal(connection.recover(), null);
  assert.equal(connection.message(), null);
});

test("navigation invalidates an in-flight mutation result", async () => {
  const tracker = createRequestTracker();
  let finish;
  const deferred = new Promise((resolve) => {
    finish = resolve;
  });
  const token = tracker.begin();
  const apply = deferred.then(() => tracker.isCurrent(token));
  tracker.invalidate();
  finish();
  assert.equal(await apply, false);
});

test("search results say how they matched", () => {
  const edition = (match, course_number) => ({ match, course_number });
  for (const query of ["18.01", "18-01", " 18 01 "])
    assert.equal(matchLabel(edition("exact", "18.01"), query), "Exact course number");
  assert.equal(
    matchLabel(edition("exact", "6.042J"), " 18.062J "),
    "Cross-listed: 18.062J is another number for this course",
  );
  assert.equal(matchLabel(edition("related", "18.01SC"), "18.01"), "Related course");
  assert.equal(matchLabel(edition("title", "18.01"), "calculus"), "Title match");
  assert.equal(matchLabel(edition("url", "18.01"), "https://x"), "From the address you entered");
  assert.equal(matchLabel(edition(undefined, "18.01"), "18.01"), null);
});

test("queue groups preserve backend order without mutating the snapshot", async () => {
  const { queueGroups, etaLabel } = await import("../lib/import-recovery.mjs");
  const runs = [
    { id: "late", status: "queued", progress: { queue_order: 2 } },
    { id: "working", status: "cancelling", progress: {} },
    { id: "early", status: "queued", progress: { queue_order: 1 } },
    { id: "done", status: "cancelled", progress: {} },
  ];
  const groups = queueGroups(runs);
  assert.deepEqual(
    groups.queued.map((r) => r.id),
    ["early", "late"],
  );
  assert.deepEqual(
    groups.active.map((r) => r.id),
    ["working"],
  );
  assert.deepEqual(
    groups.history.map((r) => r.id),
    ["done"],
  );
  assert.equal(runs[0].id, "late");
  assert.equal(etaLabel(null), "Calculating estimate…");
  assert.equal(etaLabel(41), "About 40 seconds of download work remaining");
  assert.equal(etaLabel(480, true), "About 8 minutes to download");
});
