import assert from "node:assert/strict";
import { test } from "node:test";

import { courseHref, filterCourses, safeSourceUrl, sections } from "../lib/workspace.mjs";

test("workspace exposes all six MVP sections", () => {
  assert.deepEqual(
    sections.map((section) => section.id),
    ["overview", "syllabus", "lectures", "readings", "assignments", "resources"],
  );
});

test("course links encode identifiers as a single path segment", () => {
  assert.equal(courseHref("a/b?c"), "/courses/a%2Fb%3Fc");
  for (const id of ["", ".", ".."]) {
    assert.equal(courseHref(id), null);
  }
});

test("source links reject executable URLs and embedded credentials", () => {
  for (const value of ["javascript:alert(1)", "file:///tmp/a", "https://a:b@example.com", "bad"]) {
    assert.equal(safeSourceUrl(value), null);
  }
  assert.equal(safeSourceUrl("https://ocw.mit.edu/"), "https://ocw.mit.edu/");
});

test("directory searches title, code and edition without mutating input", () => {
  const courses = [{ id: "test", title: "Calculus", code: "18.01", edition: "Fall" }];
  for (const query of [" calculus ", "18.01", "FALL", ""]) {
    assert.deepEqual(filterCourses(courses, query), courses);
  }
  assert.deepEqual(filterCourses(courses, "physics"), []);
});
