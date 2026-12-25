import assert from "node:assert/strict";
import { test } from "node:test";

import {
  connectivitySummary,
  OFFLINE_AI,
  OFFLINE_IMPORT,
  offlineNotice,
  readOnline,
  subscribeConnectivity,
} from "../lib/connectivity.mjs";
import { aiTaskNotice } from "../lib/study.mjs";
import { resourceAccess, splitRemoved } from "../lib/workspace.mjs";

test("connectivity follows the browser and unknown counts as online", () => {
  assert.equal(readOnline({ onLine: false }), false);
  assert.equal(readOnline({ onLine: true }), true);
  assert.equal(readOnline({}), true);
  assert.equal(readOnline(null), true);

  const target = new EventTarget();
  let calls = 0;
  const stop = subscribeConnectivity(target, () => (calls += 1));
  target.dispatchEvent(new Event("offline"));
  target.dispatchEvent(new Event("online"));
  stop();
  target.dispatchEvent(new Event("offline"));
  assert.equal(calls, 2, "listens to both events and unsubscribes");
  assert.doesNotThrow(() => subscribeConnectivity(null, () => {})());

  assert.equal(connectivitySummary(true).label, "Online");
  const off = connectivitySummary(false);
  assert.equal(off.label, "Offline");
  assert.match(off.detail, /Saved courses, files, progress and history still work/);
  assert.equal(offlineNotice(true), null);
  assert.equal(offlineNotice(false), OFFLINE_IMPORT);
});

test("hosted AI is unavailable offline and comes back online; local providers are unaffected", () => {
  const status = (entry) => ({ ready: true, allow_external: true, tasks: { course_qa: entry } });
  const hosted = status({ task: "course_qa", external: true, ready: true, problem: null });
  assert.equal(aiTaskNotice(hosted, "course_qa", true), null);
  assert.equal(aiTaskNotice(hosted, "course_qa", false), OFFLINE_AI);
  assert.match(OFFLINE_AI, /needs an internet connection/);
  assert.match(OFFLINE_AI, /available again when you reconnect/);
  assert.equal(aiTaskNotice(hosted, "course_qa"), null, "online by default");

  const local = status({ task: "course_qa", external: false, ready: true, problem: null });
  assert.equal(aiTaskNotice(local, "course_qa", false), null);

  // Configuration and consent problems are still reported when online.
  const blocked = status({
    task: "course_qa",
    external: true,
    ready: false,
    problem: "consent_required",
  });
  assert.match(aiTaskNotice(blocked, "course_qa", true), /not allowed yet/);
  assert.equal(aiTaskNotice(blocked, "course_qa", false), OFFLINE_AI);
  // Status not loaded (yet): assume a hosted provider while offline.
  assert.equal(aiTaskNotice(null, "course_qa", false), OFFLINE_AI);
  assert.equal(aiTaskNotice(null, "course_qa", true), null);
});

test("only files whose bytes are stored locally are available offline", () => {
  const base = { original_url: "https://ocw.mit.edu/courses/x/resources/r/" };
  const saved = { ...base, download_status: "downloaded", file_id: "f", local_file: true };
  const local = resourceAccess(saved, false);
  assert.deepEqual(
    [local.kind, local.availableOffline, local.label, local.href],
    ["local", true, "Saved locally · available offline", null],
  );

  const gone = resourceAccess({ ...saved, local_file: false }, true);
  assert.equal(gone.kind, "missing");
  assert.equal(gone.availableOffline, false);
  assert.equal(gone.href, base.original_url, "the source stays reachable online");
  assert.match(gone.label, /Saved copy missing from this computer · needs internet/);

  const unchecked = resourceAccess({ ...saved, local_file: undefined });
  assert.equal(unchecked.availableOffline, false, "never claimed without the backend's check");
  assert.equal(unchecked.label, "Saved locally");

  const link = resourceAccess({ ...base, download_status: "link_only" }, true);
  assert.deepEqual([link.kind, link.availableOffline], ["external", false]);
  assert.equal(link.label, "External source · needs internet");
  assert.equal(
    resourceAccess({ ...base, download_status: "link_only" }, false).label,
    "External source · needs internet · unavailable while offline",
  );

  for (const status of ["discovered", "skipped", "selected"]) {
    const later = resourceAccess({ ...base, download_status: status }, false);
    assert.equal(later.kind, "not_downloaded", status);
    assert.equal(later.label, "Not downloaded · needs internet · unavailable while offline");
  }
  const missing = resourceAccess(
    { ...base, download_status: "unavailable", download_error: "HTTP 404" },
    false,
  );
  assert.equal(missing.kind, "unavailable");
  assert.match(missing.label, /^Unavailable at source: HTTP 404 · unavailable while offline$/);
});

test("resources removed at the source are separated in order and keep their saved copy", () => {
  const saved = { id: "b", removed_upstream: true, download_status: "downloaded", file_id: "f" };
  const rows = [{ id: "a", removed_upstream: false }, saved, { id: "c" }];
  const { current, removed } = splitRemoved(rows);
  assert.deepEqual([current.map((r) => r.id), removed.map((r) => r.id)], [["a", "c"], ["b"]]);
  assert.equal(resourceAccess({ ...saved, local_file: true }, false).kind, "local");
  // Nothing can be downloaded again once the source has dropped it.
  assert.equal(
    resourceAccess({ ...saved, local_file: false }, true).label,
    "Saved copy missing from this computer",
  );
});
