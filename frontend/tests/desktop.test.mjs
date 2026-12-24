import assert from "node:assert/strict";
import { test } from "node:test";

import { courseIdFromPath } from "../lib/workspace.mjs";

test("the course id comes from the URL in the static desktop build", () => {
  assert.equal(courseIdFromPath("/courses/66ce54fc-5590"), "66ce54fc-5590");
  assert.equal(courseIdFromPath("/courses/66ce54fc-5590/"), "66ce54fc-5590");
  assert.equal(courseIdFromPath("/courses/a%20b"), "a b");
  assert.equal(courseIdFromPath("/courses/_"), null, "the export placeholder is not an id");
  assert.equal(courseIdFromPath("/courses/import"), null);
  assert.equal(courseIdFromPath("/courses"), null);
  assert.equal(courseIdFromPath("/courses/a/b"), null);
  assert.equal(courseIdFromPath("/courses/%E0%A4%A"), null, "malformed escapes are rejected");
  assert.equal(courseIdFromPath(null), null);
});
