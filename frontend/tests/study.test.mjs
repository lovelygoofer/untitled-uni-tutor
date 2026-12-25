import assert from "node:assert/strict";
import { test } from "node:test";

import {
  addSummary,
  aiTaskNotice,
  aiTaskRows,
  citationSegments,
  classifyAnswer,
  inlineSpans,
  questionsPath,
  studyError,
  summariesPath,
  summaryEligibility,
  summaryMatches,
  textBlocks,
} from "../lib/study.mjs";

const saved = (extra) => ({ id: "r", state: "saved", file_id: "f", ...extra });

test("study paths encode ids as single path segments", () => {
  assert.equal(summariesPath("c/1", "r?2"), "/api/courses/c%2F1/resources/r%3F2/summaries");
  assert.equal(questionsPath("../c"), "/api/courses/..%2Fc/questions");
});

test("summaries are offered only for resources with usable extracted text", () => {
  assert.deepEqual(summaryEligibility(saved({ extraction_outcome: "processed" })), {
    eligible: true,
    kind: "ready",
    message: null,
  });
  const partial = summaryEligibility(
    saved({ extraction_outcome: "partial", extraction_error: { message: "Page 4 unreadable." } }),
  );
  assert.equal(partial.eligible, true);
  assert.match(partial.message, /Only part.*Page 4 unreadable/);
});

test("missing files and failed or unfinished extraction explain why", () => {
  const cases = [
    [{ id: "r", state: "link_only", file_id: null }, "no_file", /no saved file/],
    [{ id: "r", state: "failed", file_id: null }, "no_file", /no saved file/],
    [saved({ extraction_outcome: "pending" }), "pending", /still running/],
    [
      saved({
        extraction_outcome: "no_text",
        extraction_error: { code: "needs_ocr", message: "It looks scanned." },
      }),
      "no_text",
      /No usable text.*It looks scanned/,
    ],
    [
      saved({ extraction_outcome: "failed", extraction_error: { message: "Parser crashed." } }),
      "failed",
      /extraction failed.*Parser crashed/,
    ],
    [saved({ extraction_outcome: null }), "not_extracted", /not been processed/],
    [saved({ extraction_outcome: "not_requested" }), "not_extracted", /not been processed/],
  ];
  for (const [resource, kind, message] of cases) {
    const result = summaryEligibility(resource);
    assert.equal(result.eligible, false, kind);
    assert.equal(result.kind, kind);
    assert.match(result.message, message);
  }
});

test("a new summary is added on top and earlier ones are kept", () => {
  const old = [
    { id: "s2", is_latest: true, text: "b" },
    { id: "s1", is_latest: false, text: "a" },
  ];
  const next = addSummary(old, { id: "s3", is_latest: true, text: "c" });
  assert.deepEqual(
    next.map((s) => [s.id, s.is_latest]),
    [
      ["s3", true],
      ["s2", false],
      ["s1", false],
    ],
  );
  assert.equal(old[0].is_latest, true, "input is not mutated");
  assert.deepEqual(
    addSummary(next, { id: "s3", is_latest: true }).map((s) => s.id),
    ["s3", "s2", "s1"],
  );
});

test("summaries from another course or resource are never accepted", () => {
  const s = { course_id: "c1", resource_id: "r1" };
  assert.equal(summaryMatches(s, "c1", "r1"), true);
  assert.equal(summaryMatches(s, "c2", "r1"), false);
  assert.equal(summaryMatches(s, "c1", "r2"), false);
  assert.equal(summaryMatches(null, "c1", "r1"), false);
});

test("AI readiness from /api/ai/status blocks only tasks that are not ready", () => {
  const status = {
    tasks: {
      course_summary: { ready: true, problem: null },
      course_qa: { ready: false, problem: "consent_required" },
      explanation: { ready: false, problem: "something_new" },
    },
  };
  assert.equal(aiTaskNotice(status, "course_summary"), null);
  assert.match(aiTaskNotice(status, "course_qa"), /external AI/);
  assert.match(aiTaskNotice(status, "explanation"), /not ready/);
  assert.equal(aiTaskNotice(null, "course_qa"), null);
});

test("API errors keep the backend message and add a fixed title", () => {
  const error = Object.assign(new Error("No usable text is available: scanned."), {
    code: "extraction_unavailable",
  });
  assert.deepEqual(studyError(error), {
    code: "extraction_unavailable",
    title: "No usable text could be extracted from this file.",
    message: "No usable text is available: scanned.",
  });
  const consent = Object.assign(new Error("External AI is off."), { code: "consent_required" });
  assert.match(studyError(consent).title, /external AI provider/);
  const unknown = Object.assign(new Error("Odd."), { code: "weird" });
  assert.deepEqual(studyError(unknown), {
    code: "weird",
    title: "The request failed.",
    message: "Odd.",
  });
  assert.equal(studyError("x").message, "Something went wrong.");
});

const source = (id) => ({ id, resource_id: "r", resource_title: "L1", location: {}, excerpt: "" });

test("answered responses need an answer and cited sources", () => {
  assert.equal(
    classifyAnswer({ status: "answered", answer: "Yes [S1].", sources: [source("S1")] }).kind,
    "answered",
  );
  assert.equal(classifyAnswer({ status: "answered", answer: "Yes.", sources: [] }).kind, "invalid");
  assert.equal(classifyAnswer({ status: "answered", answer: null, sources: [] }).kind, "invalid");
  assert.equal(classifyAnswer(undefined).kind, "invalid");
});

test("insufficient evidence is never presented as an answer", () => {
  for (const reason of [
    "no_extracted_materials",
    "no_relevant_material",
    "model_found_insufficient",
    "uncited_answer",
    "future_reason",
  ]) {
    const verdict = classifyAnswer({
      status: "insufficient_evidence",
      reason,
      answer: null,
      sources: [],
    });
    assert.equal(verdict.kind, "insufficient");
    assert.ok(verdict.message.length > 10, reason);
  }
  assert.match(
    classifyAnswer({ status: "insufficient_evidence", reason: "no_relevant_material" }).message,
    /No AI request was made/,
  );
});

test("citations link only to sources the response returned", () => {
  const segments = citationSegments("Base case [S1]. Both [S1, S2]. Bogus [S9]. Text [x].", [
    source("S1"),
    source("S2"),
  ]);
  assert.deepEqual(segments, [
    { type: "text", text: "Base case " },
    { type: "cite", ids: ["S1"] },
    { type: "text", text: ". Both " },
    { type: "cite", ids: ["S1", "S2"] },
    { type: "text", text: ". Bogus [S9]. Text [x]." },
  ]);
  assert.deepEqual(citationSegments("", []), []);
});

test("AI text becomes headings, lists and paragraphs, never HTML", () => {
  const blocks = textBlocks(
    "# Recursion\nA function that calls\nitself.\n\n- base case\n- step\n1. first\n2) second\n<b>x</b>",
  );
  assert.deepEqual(blocks, [
    { type: "heading", text: "Recursion" },
    { type: "paragraph", text: "A function that calls itself." },
    { type: "list", ordered: false, items: ["base case", "step"] },
    { type: "list", ordered: true, items: ["first", "second"] },
    { type: "paragraph", text: "<b>x</b>" },
  ]);
  assert.deepEqual(inlineSpans("a **b** c"), [
    { strong: false, text: "a " },
    { strong: true, text: "b" },
    { strong: false, text: " c" },
  ]);
});

test("a timed-out AI request advises checking history before retrying", () => {
  const error = Object.assign(new Error("Timed out"), { code: "timeout" });
  assert.match(studyError(error).title, /Check saved history/);
});

test("the AI settings list shows only configured facts from the backend", () => {
  assert.deepEqual(aiTaskRows(null), []);
  const rows = aiTaskRows({
    ready: false,
    allow_external: false,
    tasks: {
      course_qa: { provider: "p", model: "m", external: true, ready: true, problem: null },
      course_summary: {
        provider: null,
        model: null,
        external: false,
        ready: false,
        problem: "not_configured",
      },
      internal_task: { provider: "p", model: "m", external: false, ready: true, problem: null },
    },
  });
  assert.deepEqual(
    rows.map((r) => [r.label, r.ready, r.model, r.where]),
    [
      ["Resource summaries", false, "No provider chosen", null],
      ["Course questions", true, "p · m", "Sends text to an external AI provider"],
    ],
  );
  assert.match(rows[0].problem, /No AI provider is configured/);
  assert.equal(rows[1].problem, null);
});
