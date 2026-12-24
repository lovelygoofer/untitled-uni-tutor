import assert from "node:assert/strict";
import { test } from "node:test";

import { specificationRows, syllabusSections, syllabusView } from "../lib/syllabus.mjs";

test("syllabus blocks keep source order, group lists and tables and shift headings", () => {
  const sections = syllabusSections([
    { kind: "heading", level: 3, text: "Meeting Times" },
    { kind: "paragraph", text: "Two sessions a week." },
    { kind: "heading", level: 4, text: "Prerequisites" },
    { kind: "list_item", text: "Algebra" },
    { kind: "list_item", text: "Patience" },
    { kind: "table_row", cells: ["Activity", "Share"], header: true },
    { kind: "table_row", cells: ["Exams", "60%"], header: false },
    { kind: "heading", level: 9, text: "Deep" },
    { kind: "paragraph", text: "<b>not html</b>" },
    null,
    { kind: "paragraph", text: "" },
  ]);
  assert.deepEqual(sections, [
    { kind: "heading", level: 3, text: "Meeting Times" },
    { kind: "paragraph", text: "Two sessions a week." },
    { kind: "heading", level: 4, text: "Prerequisites" },
    { kind: "list", items: ["Algebra", "Patience"] },
    {
      kind: "table",
      rows: [
        { cells: ["Activity", "Share"], header: true },
        { cells: ["Exams", "60%"], header: false },
      ],
    },
    { kind: "heading", level: 6, text: "Deep" },
    { kind: "paragraph", text: "<b>not html</b>" },
  ]);
  assert.deepEqual(syllabusSections(null), []);
});

test("the syllabus view never substitutes metadata for a missing syllabus", () => {
  const blocks = [{ kind: "heading", level: 2, text: "Goals" }];
  const view = syllabusView({ status: "available", blocks, source_url: "https://ocw/x/syl/" }, "c");
  assert.equal(view.kind, "structured");
  assert.equal(view.sections[0].level, 3);
  assert.equal(view.sourceUrl, "https://ocw/x/syl/");

  const legacy = syllabusView({
    status: "available",
    blocks: null,
    text: "A\n\nB",
    source_url: null,
  });
  assert.deepEqual([legacy.kind, legacy.paragraphs], ["text", ["A", "B"]]);
  assert.match(legacy.note, /Refresh the course from the source/);

  const missing = syllabusView(
    {
      status: "unavailable",
      reason: "The imported course has no syllabus page.",
      item_id: null,
      source_url: "https://ocw/x/",
    },
    "https://ocw/x/",
  );
  assert.equal(missing.kind, "unavailable");
  assert.match(missing.message, /^The imported course has no syllabus page\. Nothing else/);
  assert.equal(missing.linkLabel, "Look for it on the course site");

  const older = syllabusView(undefined, "https://ocw/course/");
  assert.deepEqual([older.kind, older.sourceUrl], ["unavailable", "https://ocw/course/"]);
});

test("course specifications list only the facts that exist", () => {
  const rows = specificationRows({
    course_number: "99.123",
    extra_course_numbers: [],
    term: "Fall",
    year: "2025",
    level: null,
    instructors: ["Prof. Ada Example"],
    departments: ["99"],
    topics: ["Engineering › Systems"],
    learning_resource_types: ["Lecture Notes", "Exams"],
    license_url: null,
    original_url: null,
  });
  assert.deepEqual(rows, [
    { label: "Course number", value: "99.123" },
    { label: "As taught in", value: "Fall 2025" },
    { label: "Instructors", value: "Prof. Ada Example" },
    { label: "Departments", value: "99" },
    { label: "Topics", value: ["Engineering › Systems"] },
    { label: "Learning resource types", value: "Lecture Notes, Exams" },
  ]);
  assert.deepEqual(specificationRows(undefined), []);
});
