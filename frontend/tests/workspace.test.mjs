import assert from "node:assert/strict";
import { test } from "node:test";

import { courseHref, filterCourses, safeSourceUrl, sections } from "../lib/workspace.mjs";

test("workspace exposes the six MVP sections and course Q&A", () => {
  assert.deepEqual(
    sections.map((section) => section.id),
    ["overview", "syllabus", "lectures", "readings", "assignments", "questions", "resources"],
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

test("workspace navigation restores valid sections and assignment targets", async () => {
  const { workspaceSection, assignmentWorkspaceHref } = await import("../lib/workspace.mjs");
  assert.equal(workspaceSection("resources", null), "resources");
  assert.equal(workspaceSection("bad", "a"), "assignments");
  assert.equal(workspaceSection(null, null), "overview");
  assert.equal(assignmentWorkspaceHref("c/d", "a?b"), "/courses/c%2Fd?assignment=a%3Fb");
  assert.equal(assignmentWorkspaceHref("..", "a"), null);
});

test("caption detection preserves explicit categories and identifies VTT and SRT", async () => {
  const { resourceCategory } = await import("../lib/workspace.mjs");
  assert.equal(
    resourceCategory({ category: "transcript", original_url: "https://x/a.vtt" }),
    "transcript",
  );
  for (const extension of ["vtt", "srt"]) {
    assert.equal(
      resourceCategory({
        category: "lecture_video",
        source_file_url: "https://x/a." + extension + "?v=1",
        expected_mime_type: "application/octet-stream",
      }),
      "captions",
    );
  }
  assert.equal(
    resourceCategory({ category: "lecture_notes", original_url: "https://x/vtt.pdf" }),
    "lecture_notes",
  );
});
