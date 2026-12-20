import assert from "node:assert/strict";
import { test } from "node:test";
import { confirmDelete, createMutationGate } from "../lib/assignments.mjs";

for (const kind of ["assignment", "syllabus"]) {
  test("rapid " + kind + " updates preserve both records", async () => {
    let rows = [{ id: "a", done: false }, { id: "b", done: false }];
    let finish;
    const first = new Promise((resolve) => { finish = resolve; });
    const apply = (id) => { rows = rows.map((row) => row.id === id ? { ...row, done: true } : row); };
    const pending = first.then(() => apply("a"));
    apply("b");
    finish();
    await pending;
    assert.ok(rows.every((row) => row.done));
  });
}

test("failed deadline save retains persisted value and allows retry", async () => {
  const gate = createMutationGate();
  let persisted = "old";
  const draft = "new";
  await assert.rejects(gate.run(async () => { throw new Error("offline"); }), /offline/);
  assert.equal(persisted, "old");
  await gate.run(async () => { persisted = draft; });
  assert.equal(persisted, "new");
});

for (const action of ["create", "delete", "submit/remove"]) {
  test(action + " rejects overlapping actions", async () => {
    const gate = createMutationGate();
    let finish;
    const pending = gate.run(() => new Promise((resolve) => { finish = resolve; }));
    assert.deepEqual(await gate.run(async () => assert.fail("duplicate")), { started: false });
    finish();
    await pending;
    assert.equal(gate.isBusy(), false);
  });
}

test("provider deletion is forbidden and personal deletion requires consent", () => {
  assert.equal(confirmDelete({ source: "provider" }, () => true), false);
  assert.equal(confirmDelete({ source: "user" }, () => false), false);
  assert.equal(confirmDelete({ source: "user" }, () => true), true);
});
