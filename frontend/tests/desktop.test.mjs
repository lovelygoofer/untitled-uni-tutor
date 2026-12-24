import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";

import { courseIdFromPath } from "../lib/workspace.mjs";
import { flattenSegments } from "../scripts/flatten-segments.mjs";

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

test("prefetch files written as folders (Next on Windows) become the flat names", () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "uut-export-"));
  const write = (relative, text) => {
    fs.mkdirSync(path.dirname(path.join(root, relative)), { recursive: true });
    fs.writeFileSync(path.join(root, relative), text);
  };
  write("courses.html", "page");
  write("courses/__next._tree.txt", "tree");
  write("courses/__next.courses/__PAGE__.txt", "courses segment");
  write("courses/_/__next.courses/$d$courseId/__PAGE__.txt", "course segment");
  write("__next.__PAGE__.txt", "already flat");

  assert.deepEqual(flattenSegments(root), [
    "courses/_/__next.courses.$d$courseId.__PAGE__.txt",
    "courses/__next.courses.__PAGE__.txt",
  ]);
  const read = (relative) => fs.readFileSync(path.join(root, relative), "utf8");
  assert.equal(read("courses/__next.courses.__PAGE__.txt"), "courses segment");
  assert.equal(read("courses/_/__next.courses.$d$courseId.__PAGE__.txt"), "course segment");
  assert.equal(read("__next.__PAGE__.txt"), "already flat");
  assert.equal(fs.existsSync(path.join(root, "courses/__next.courses")), false);
  assert.deepEqual(flattenSegments(root), [], "a flat export is left as it is");
  fs.rmSync(root, { recursive: true });
});
