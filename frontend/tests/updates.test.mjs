import assert from "node:assert/strict";
import { test } from "node:test";

import { bannerFor, desktopInvoke, pollInterval, progress, settingsFor } from "../lib/updates.mjs";

const base = {
  state: "idle",
  currentVersion: "1.1.0",
  availableVersion: null,
  notes: null,
  published: null,
  downloaded: 0,
  total: null,
  error: null,
  lastChecked: null,
  postponed: false,
  outcome: null,
};
const status = (fields) => ({ ...base, ...fields });

test("only the desktop shell provides the update bridge", () => {
  assert.equal(desktopInvoke(undefined), null);
  assert.equal(desktopInvoke({}), null);
  assert.equal(desktopInvoke({ __TAURI__: { core: {} } }), null);
  const invoke = () => {};
  assert.equal(desktopInvoke({ __TAURI__: { core: { invoke } } }), invoke);
});

test("nothing interrupts the user when there is no update or no updater", () => {
  for (const state of ["disabled", "idle", "checking", "upToDate"]) {
    assert.equal(bannerFor(status({ state })), null, state);
  }
  assert.equal(bannerFor(null), null);
});

test("a failed automatic check never shows a banner; Settings explains it", () => {
  const failed = status({
    state: "error",
    error: { stage: "check", message: "Couldn't reach the update service.", background: true },
  });
  assert.equal(bannerFor(failed), null);
  const view = settingsFor(failed);
  assert.equal(view.label, "Couldn't check");
  assert.match(view.detail, /Couldn't reach the update service/);
  assert.equal(view.canCheck, true, "the user can try again");
  assert.equal(view.problem, true, "shown as a notice");
});

test("an available update shows both versions and asks before installing", () => {
  const banner = bannerFor(status({ state: "available", availableVersion: "1.2.0" }));
  assert.equal(banner.title, "An update is available");
  assert.match(banner.body, /Version 1\.2\.0/);
  assert.match(banner.body, /version 1\.1\.0/);
  assert.match(banner.body, /courses and work stay/);
  assert.deepEqual(banner.actions, ["install", "postpone"]);
  const settings = settingsFor(status({ state: "available", availableVersion: "1.2.0" }));
  assert.equal(settings.canInstall, true);
  assert.equal(settings.label, "Version 1.2.0 available");
  assert.equal(settings.problem, false, "a plain 'checked' line, not a notice");
  const failed = settingsFor(
    status({
      state: "available",
      availableVersion: "1.2.0",
      error: { stage: "download", message: "interrupted", background: false },
    }),
  );
  assert.equal(failed.problem, true);
  assert.equal(failed.detail, "interrupted");
});

test("'Later' hides the banner but Settings still offers the update", () => {
  const postponed = status({ state: "available", availableVersion: "1.2.0", postponed: true });
  assert.equal(bannerFor(postponed), null);
  assert.equal(settingsFor(postponed).canInstall, true);
});

test("download progress is shown, with a percentage when the size is known", () => {
  assert.deepEqual(progress(status({ downloaded: 0, total: null })), {
    percent: null,
    label: "Starting download…",
  });
  assert.equal(
    progress(status({ downloaded: 3 * 1048576, total: null })).label,
    "3.0 MB downloaded",
  );
  const half = progress(status({ downloaded: 30 * 1048576, total: 60 * 1048576 }));
  assert.equal(half.percent, 50);
  assert.equal(half.label, "30.0 MB of 60.0 MB (50%)");
  const banner = bannerFor(
    status({ state: "downloading", availableVersion: "1.2.0", downloaded: 30, total: 60 }),
  );
  assert.equal(banner.progress, 50);
  assert.deepEqual(banner.actions, [], "no buttons while downloading");
  assert.equal(settingsFor(status({ state: "downloading" })).canCheck, false);
});

test("polls quickly only while something is happening", () => {
  assert.equal(pollInterval(status({ state: "downloading" })), 1000);
  assert.equal(pollInterval(status({ state: "checking" })), 1000);
  assert.equal(pollInterval(status({ state: "available" })), 60000);
  assert.equal(pollInterval(status({ state: "idle" })), 5000, "until the first check runs");
  assert.equal(pollInterval(null), 5000);
  assert.equal(pollInterval(status({ state: "upToDate" })), 60000);
});

test("failed downloads and verification failures are explained and can be retried", () => {
  for (const stage of ["download", "verify", "install"]) {
    const banner = bannerFor(
      status({
        state: "available",
        availableVersion: "1.2.0",
        postponed: true,
        error: { stage, message: `problem at ${stage}`, background: false },
      }),
    );
    assert.equal(banner.tone, "error", stage);
    assert.equal(banner.body, `problem at ${stage}`);
    assert.deepEqual(banner.actions, ["install", "postpone"]);
  }
  const verify = bannerFor(
    status({
      state: "available",
      availableVersion: "1.2.0",
      error: { stage: "verify", message: "x", background: false },
    }),
  );
  assert.equal(verify.title, "Update not installed");
});

test("after the restart the result of the update is reported once", () => {
  const updated = bannerFor(
    status({ currentVersion: "1.2.0", outcome: { kind: "updated", from: "1.1.0", to: "1.2.0" } }),
  );
  assert.equal(updated.tone, "success");
  assert.equal(updated.title, "Updated to version 1.2.0");
  assert.deepEqual(updated.actions, ["dismiss"]);
  const failed = bannerFor(
    status({ outcome: { kind: "notInstalled", from: "1.1.0", to: "1.2.0" } }),
  );
  assert.equal(failed.tone, "error");
  assert.match(failed.body, /still on version 1\.1\.0/);
});

test("a build without update checks says so in Settings and cannot check", () => {
  const view = settingsFor(status({ state: "disabled" }));
  assert.equal(view.label, "Not available");
  assert.equal(view.canCheck, false);
});

test("Settings says when the last check happened", () => {
  const now = Date.UTC(2026, 0, 1, 12);
  const at = (minutesAgo) => (now - minutesAgo * 60000) / 1000;
  assert.equal(
    settingsFor(status({ state: "upToDate", lastChecked: at(0) }), now).detail,
    "Checked just now.",
  );
  assert.equal(
    settingsFor(status({ state: "upToDate", lastChecked: at(5) }), now).detail,
    "Checked 5 minutes ago.",
  );
  assert.equal(
    settingsFor(status({ state: "upToDate", lastChecked: at(120) }), now).detail,
    "Checked 2 hours ago.",
  );
});
