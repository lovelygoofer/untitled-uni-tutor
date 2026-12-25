import assert from "node:assert/strict";
import { test } from "node:test";
import { confirmDelete, createMutationGate } from "../lib/assignments.mjs";
import {
  deadlineEdit,
  replaceRecord,
  saveDeadline,
  submittedAssignment,
  updateCoursework,
  plannedDatePatch,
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
  const expected = new Date(draft + "Z").toISOString();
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

test("syllabus date and status edits preserve active totals and historical rows across reload", () => {
  const syllabus = [
    { id: "a", removed_upstream: false, completion_status: "completed" },
    { id: "b", removed_upstream: false, completion_status: "not_started" },
    { id: "c", removed_upstream: false, completion_status: "skipped" },
    { id: "d", removed_upstream: true, completion_status: "completed" },
    { id: "e", removed_upstream: true, completion_status: "not_started" },
  ];
  const initial = {
    id: "course",
    syllabus,
    progress: {
      syllabus_total: 3,
      syllabus_completed: 1,
      assignments_total: 2,
      assignments_completed: 1,
      resources_total: 5,
      resources_downloaded: 4,
    },
  };
  let course = initial;
  function edit(id, patch, expectedCompleted) {
    const saved = { ...course.syllabus.find((row) => row.id === id), ...patch };
    course = updateCoursework("course", "syllabus", replaceRecord(saved))(course);
    // Expected progress from a fresh API response, including unrelated counters.
    const reloaded = {
      ...course,
      progress: { ...initial.progress, syllabus_completed: expectedCompleted },
    };
    assert.deepEqual(course.progress, reloaded.progress);
    assert.deepEqual(
      course.syllabus.map((row) => row.id),
      ["a", "b", "c", "d", "e"],
    );
    assert.equal(
      course.syllabus.find((row) => row.id === id),
      saved,
    );
    course = JSON.parse(JSON.stringify(reloaded));
  }
  edit("a", { personal_scheduled_date: "2027-01-02" }, 1);
  edit("b", { personal_scheduled_date: "2027-01-03" }, 1);
  edit("d", { personal_scheduled_date: "2027-01-04" }, 1);
  edit("e", { personal_scheduled_date: "2027-01-05" }, 1);
  edit("b", { completion_status: "completed" }, 2);
  edit("a", { completion_status: "not_started" }, 1);
  edit("d", { completion_status: "not_started" }, 1);
  edit("e", { completion_status: "completed" }, 1);
  assert.deepEqual(
    course.syllabus.filter((row) => row.removed_upstream).map((row) => row.id),
    ["d", "e"],
  );
});

test("all historical syllabus rows remain accessible with zero active progress", () => {
  const row = { id: "old", removed_upstream: true, completion_status: "completed" };
  const course = { id: "course", syllabus: [row], progress: {} };
  const updated = updateCoursework("course", "syllabus", replaceRecord(row))(course);
  assert.deepEqual(updated.syllabus, [row]);
  assert.deepEqual(updated.progress, { syllabus_total: 0, syllabus_completed: 0 });
});

test("assignment progress still counts every assignment", () => {
  const row = { id: "a", completion_status: "completed" };
  const course = { id: "course", assignments: [row], progress: { syllabus_total: 3 } };
  const updated = updateCoursework("course", "assignments", replaceRecord(row))(course);
  assert.deepEqual(updated.progress, {
    syllabus_total: 3,
    assignments_total: 1,
    assignments_completed: 1,
  });
});

test("workspace deadline uses UTC across offsets and daylight saving transitions", async (t) => {
  const original = process.env.TZ;
  t.after(() => {
    if (original === undefined) delete process.env.TZ;
    else process.env.TZ = original;
  });
  // [zone, offset on 2027-01-01, local times that zone skips or repeats]
  const zones = [
    ["UTC", 0, []],
    ["America/New_York", 300, ["2027-03-14T02:30", "2027-11-07T01:30"]],
    ["Europe/Berlin", -60, ["2027-03-28T02:30", "2027-10-31T02:30"]],
    ["Asia/Kolkata", -330, []],
    ["Pacific/Auckland", -780, ["2027-09-26T02:30", "2027-04-04T02:30"]],
  ];
  for (const [zone, offset, transitions] of zones) {
    process.env.TZ = zone;
    assert.equal(new Date("2027-01-01T00:00:00Z").getTimezoneOffset(), offset, zone);
    assert.equal(deadlineEdit("2027-01-01T23:45:00-05:00", null).value, "2027-01-02T04:45");
    for (const typed of ["2027-03-14T02:30", "2027-12-31T23:59", ...transitions]) {
      const saved = await saveDeadline(
        typed,
        async (body) => body,
        () => {},
      );
      assert.deepEqual(saved, { personal_deadline: typed + ":00.000Z" }, zone);
      assert.equal(deadlineEdit(saved.personal_deadline, null).value, typed, zone);
    }
  }
});

test("a planned date is sent as typed, and half-typed years are refused", () => {
  assert.deepEqual(plannedDatePatch("2027-01-01"), { personal_scheduled_date: "2027-01-01" });
  assert.deepEqual(plannedDatePatch(""), { clear_scheduled_date: true });
  for (const partial of ["0002-03-14", "0202-03-14", "2027-3-14"])
    assert.throws(() => plannedDatePatch(partial), /4-digit year/);
});
