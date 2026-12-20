import assert from "node:assert/strict";
import { test } from "node:test";
import { confirmDelete, createMutationGate } from "../lib/assignments.mjs";
import {
  deadlineEdit,
  replaceRecord,
  saveDeadline,
  submittedAssignment,
  updateCoursework,
} from "../lib/coursework.mjs";

for (const collection of ["assignments", "syllabus"]) {
  test(
    collection + " applies both server responses to the current course in reverse order",
    async () => {
      const initial = {
        id: "course",
        [collection]: [{ id: "a" }, { id: "b" }],
        progress: { resources_total: 3 },
      };
      let course = initial;
      const first = Promise.withResolvers();
      const a = { id: "a", completion_status: "completed", title: "server A" };
      const b = { id: "b", completion_status: "completed", title: "server B" };
      const apply = (saved) => updateCoursework(initial.id, collection, replaceRecord(saved));
      const pending = first.promise.then((saved) => {
        course = apply(saved)(course);
      });
      course = apply(b)(course);
      first.resolve(a);
      await pending;
      assert.deepEqual(course[collection], [a, b]);
      assert.deepEqual(course.progress, {
        resources_total: 3,
        [collection + "_total"]: 2,
        [collection + "_completed"]: 2,
      });
      const other = { ...initial, id: "other" };
      assert.equal(apply(a)(other), other);
      assert.equal(apply(a)(null), null);
      assert.equal(
        apply({ ...a, completion_status: "skipped" })(course).progress[collection + "_completed"],
        1,
      );
    },
  );
}

test("failed deadline save keeps the local draft separate from the saved date until retry or revert", async () => {
  const iso = "2026-10-10T12:00:00Z";
  const saved = deadlineEdit(iso, null);
  let draft = "2026-11-10T15:45";
  const reset = () => {
    draft = null;
  };
  const gate = createMutationGate();
  await assert.rejects(
    gate.run(() =>
      saveDeadline(
        draft,
        async () => {
          throw new Error("offline");
        },
        reset,
      ),
    ),
    /offline/,
  );
  assert.equal(gate.isBusy(), false);
  assert.deepEqual(deadlineEdit(iso, draft), {
    persisted: saved.value,
    value: "2026-11-10T15:45",
    dirty: true,
  });
  const expected = new Date(draft).toISOString();
  const response = { personal_deadline: expected, id: "a" };
  const result = await gate.run(() =>
    saveDeadline(
      draft,
      async (body) => {
        assert.deepEqual(body, { personal_deadline: expected });
        return response;
      },
      reset,
    ),
  );
  assert.equal(result.value, response);
  assert.equal(draft, null);
  draft = "";
  assert.equal(deadlineEdit(expected, draft).dirty, true);
  reset();
  assert.deepEqual(deadlineEdit(expected, draft), {
    persisted: "2026-11-10T15:45",
    value: "2026-11-10T15:45",
    dirty: false,
  });
});

test("submission reads back skipped status and server timestamps and can retry a failed read", async () => {
  const row = { id: "a", course_id: "course" };
  await assert.rejects(
    submittedAssignment(row, async () => {
      throw new Error("offline");
    }),
    /offline/,
  );
  for (const completion_status of ["skipped", "completed"]) {
    const saved = {
      ...row,
      completion_status,
      completed_at: completion_status === "completed" ? "2026-01-01T00:00:00Z" : null,
    };
    assert.equal(
      await submittedAssignment(row, async (id) => {
        assert.equal(id, row.course_id);
        return { assignments: [{ id: "other" }, saved] };
      }),
      saved,
    );
  }
});

test("the mutation gate rejects duplicate creates, submissions and removals and releases on either outcome", async () => {
  const gate = createMutationGate();
  for (const action of ["create", "submit", "remove"]) {
    const request = Promise.withResolvers();
    const pending = gate.run(() => request.promise);
    assert.equal(gate.isBusy(), true);
    assert.deepEqual(await gate.run(() => assert.fail("duplicate " + action)), { started: false });
    request.resolve(action);
    assert.deepEqual(await pending, { started: true, value: action });
    await assert.rejects(
      gate.run(async () => {
        throw new Error("failed " + action);
      }),
      /failed/,
    );
    assert.equal(gate.isBusy(), false);
  }
});

test("provider deletion never reaches confirmation and personal deletion warns about submissions", () => {
  assert.equal(
    confirmDelete({ source: "provider" }, () => assert.fail("provider deletion")),
    false,
  );
  assert.equal(
    confirmDelete({ source: "user" }, (message) => {
      assert.match(message, /drafts and submitted attempts/);
      return false;
    }),
    false,
  );
  assert.equal(
    confirmDelete({ source: "user" }, () => true),
    true,
  );
});
