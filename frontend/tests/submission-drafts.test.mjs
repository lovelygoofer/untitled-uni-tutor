import assert from "node:assert/strict";
import { test } from "node:test";
import {
  canSubmitAttempt,
  readWriting,
  saveWriting,
  submitLoadedAttempt,
} from "../lib/submission-drafts.mjs";
import { submittedAssignment } from "../lib/coursework.mjs";

test("mixed file and unadded answer cannot submit; explicit add permits exact file list", async () => {
  const draft = { id: "draft", files: [{ id: "upload" }] };
  assert.equal(canSubmitAttempt(null, ""), false);
  await assert.rejects(
    submitLoadedAttempt(
      draft,
      "solution",
      () => assert.fail("omitted answer"),
      () => {},
    ),
    /Add or discard/,
  );
  draft.files.push({ id: "typed" });
  const saved = { ...draft, status: "submitted" };
  const result = await submitLoadedAttempt(
    draft,
    "",
    async (id) => {
      assert.equal(id, draft.id);
      return saved;
    },
    async () => {},
  );
  assert.deepEqual(
    result.files.map((file) => file.id),
    ["upload", "typed"],
  );
});

test("unadded writing survives remount and stays isolated by assignment", () => {
  const data = new Map();
  const storage = {
    getItem: (key) => data.get(key) ?? null,
    setItem: (key, value) => data.set(key, value),
    removeItem: (key) => data.delete(key),
  };
  saveWriting(storage, "a", "solution");
  assert.equal(readWriting(storage, "b"), "");
  assert.equal(readWriting(storage, "a"), "solution");
  saveWriting(storage, "a", "");
  assert.equal(readWriting(storage, "a"), "");
});

test("submission refresh uses skipped status and null timestamp from backend", async () => {
  const row = { id: "a", course_id: "c", completion_status: "skipped", completed_at: null };
  const draft = { id: "d", files: [{ id: "f" }] };
  let refreshed;
  await submitLoadedAttempt(
    draft,
    "",
    async () => ({ ...draft, status: "submitted" }),
    async () => {
      refreshed = await submittedAssignment(row, async () => ({ assignments: [row] }));
    },
  );
  assert.equal(refreshed, row);
});

test("storage failure retains the latest visible text and reports failure", async () => {
  const { initializeWriting, writeEditor } = await import("../lib/submission-drafts.mjs");
  const unavailable = () => {
    throw new Error("blocked");
  };
  const initial = initializeWriting(unavailable, "a");
  assert.equal(initial.initialized, false);
  assert.match(initial.error, /blocked/);
  const failed = writeEditor(unavailable, "a", initial, "keep this");
  assert.equal(failed.text, "keep this");
  assert.match(failed.error, /blocked/);
});

test("assignment initialization reads only its own storage key", async () => {
  const { initializeWriting } = await import("../lib/submission-drafts.mjs");
  const storage = { getItem: (key) => (key.endsWith(":a") ? "A answer" : null) };
  assert.equal(initializeWriting(() => storage, "a").text, "A answer");
  assert.equal(initializeWriting(() => storage, "b").text, "");
});

test("discard reloads authoritative attempts after deletion", async () => {
  const { discardAndReload } = await import("../lib/submission-drafts.mjs");
  let deleted = false;
  const result = await discardAndReload(
    "draft",
    async (id) => {
      assert.equal(id, "draft");
      deleted = true;
    },
    async () => {
      assert.equal(deleted, true);
      return { submissions: [{ id: "submitted" }] };
    },
  );
  assert.deepEqual(result.submissions, [{ id: "submitted" }]);
});

test("polling backs off after failure and waits for in-flight reads", async () => {
  const { pollDelay } = await import("../lib/submission-drafts.mjs");
  assert.equal(pollDelay(true, false, true), 5000);
  assert.equal(pollDelay(true, true, true), null);
  assert.equal(pollDelay(true, false, false), 1500);
  assert.equal(pollDelay(false, false, false), null);
});
