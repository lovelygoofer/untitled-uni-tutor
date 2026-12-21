import assert from "node:assert/strict";
import { test } from "node:test";
import { canSubmitAttempt, readWriting, saveWriting, submitLoadedAttempt } from "../lib/submission-drafts.mjs";
import { submittedAssignment } from "../lib/coursework.mjs";

test("mixed file and unadded answer cannot submit; explicit add permits exact file list", async () => {
  const draft = { id: "draft", files: [{ id: "upload" }] };
  assert.equal(canSubmitAttempt(null, ""), false);
  await assert.rejects(
    submitLoadedAttempt(draft, "solution", () => assert.fail("omitted answer"), () => {}),
    /Add or discard/,
  );
  draft.files.push({ id: "typed" });
  const saved = { ...draft, status: "submitted" };
  const result = await submitLoadedAttempt(draft, "", async (id) => {
    assert.equal(id, draft.id);
    return saved;
  }, async () => {});
  assert.deepEqual(result.files.map((file) => file.id), ["upload", "typed"]);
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
  await submitLoadedAttempt(draft, "", async () => ({ ...draft, status: "submitted" }), async () => {
    refreshed = await submittedAssignment(row, async () => ({ assignments: [row] }));
  });
  assert.equal(refreshed, row);
});
