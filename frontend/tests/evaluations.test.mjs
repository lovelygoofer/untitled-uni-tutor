import assert from "node:assert/strict";
import { test } from "node:test";

import {
  challengeableItems,
  comparable,
  compareItems,
  evaluationBody,
  evaluationError,
  failureStillApplies,
  historyByAttempt,
  itemMarks,
  modeLabel,
  paths,
  pendingExtraction,
  readChallengeDraft,
  reasonText,
  REASON_LABELS,
  reviewBody,
  reviewLabel,
  saveChallengeDraft,
  validTotal,
  verdictLabel,
} from "../lib/evaluations.mjs";

const apiError = (code, message, details) =>
  Object.assign(new Error(message), { code, details: details ?? null });

test("paths match the backend routes and encode ids", () => {
  assert.equal(paths.evaluations("s/1"), "/api/submissions/s%2F1/evaluations");
  assert.equal(paths.evaluation("e?1"), "/api/evaluations/e%3F1");
  assert.equal(paths.reviews("s", "e"), "/api/submissions/s/evaluations/e/reviews");
  assert.equal(paths.accepted("a"), "/api/assignments/a/accepted-evaluation");
});

test("rubric-based and provisional evaluations are labelled distinctly", () => {
  assert.deepEqual(modeLabel({ mode: "rubric_based", provisional: false }), {
    mode: "Rubric-based",
    provisional: false,
    text: "Rubric-based",
  });
  assert.equal(
    modeLabel({ mode: "rubric_based", provisional: true }).text,
    "Rubric-based · provisional",
  );
  assert.equal(
    modeLabel({ mode: "provisional", provisional: true }).text,
    "Provisional (no official rubric)",
  );
});

test("totals are shown only when the backend computed a valid one", () => {
  const score = (total_marks, max_marks, available = total_marks != null) => ({
    score: { total_marks, max_marks, available },
  });
  assert.deepEqual(validTotal(score(7.5, 10)), { total: 7.5, max: 10, text: "7.5 / 10" });
  assert.equal(validTotal(score(null, 10)), null, "total_unknown");
  assert.equal(validTotal(score(7, 10, false)), null, "not available");
  assert.equal(validTotal(score(11, 10)), null, "over the maximum");
  assert.equal(validTotal(score(-1, 10)), null, "negative");
  assert.equal(validTotal(score(5, null)), null, "no maximum");
  assert.equal(validTotal(score(Number.NaN, 10)), null);
  assert.equal(validTotal({ total_marks: 3, max_marks: 5 }).text, "3 / 5", "history entries");
  assert.equal(validTotal({ total_marks: null, max_marks: 5 }), null);
  assert.equal(validTotal(null), null);
});

test("partial credit shows marks against the maximum", () => {
  assert.equal(itemMarks({ marks: 2, max_marks: 3 }), "2 / 3");
  assert.equal(itemMarks({ marks: 1.333333, max_marks: 2 }), "1.33 / 2");
  assert.equal(itemMarks({ marks: null, max_marks: 3 }), "– / 3");
  assert.equal(itemMarks({ marks: null, max_marks: null }), null, "verdict-only item");
  assert.equal(verdictLabel("minor_error"), "Minor error");
  assert.equal(verdictLabel("something_new"), "something new");
  assert.equal(verdictLabel(null), null);
});

test("provisional reasons and notes read as sentences with their details", () => {
  assert.equal(
    reasonText({ code: "no_official_rubric", origin: "source" }, REASON_LABELS),
    "No official rubric was used.",
  );
  assert.equal(
    reasonText({ code: "answer_not_found", detail: "Item 2." }, REASON_LABELS),
    "An answer could not be found for at least one item. Item 2.",
  );
  assert.equal(reasonText({ code: "new_code" }, REASON_LABELS), "new code");
});

test("review labels cover every backend review state", () => {
  for (const [state, label] of [
    ["unreviewed", "Unreviewed"],
    ["accepted", "Accepted by you"],
    ["challenged", "Challenged"],
    ["dismissed", "Dismissed"],
  ]) {
    assert.equal(reviewLabel(state), label);
  }
  assert.equal(reviewLabel(undefined), "Review status unknown");
});

test("review bodies follow the backend contract", () => {
  assert.deepEqual(reviewBody("accepted", "  ", {}), { body: { action: "accepted" } });
  assert.deepEqual(reviewBody("dismissed", " not useful ", { 1: "x" }), {
    body: { action: "dismissed", comment: "not useful" },
  });
  assert.deepEqual(reviewBody("challenged", "", { "1.a": " equivalent ", "1.b": "  " }), {
    body: { action: "challenged", item_challenges: [{ item_key: "1.a", argument: "equivalent" }] },
  });
  assert.match(reviewBody("challenged", " ", { "1.a": "" }).error, /comment or argue/);
  assert.match(reviewBody("challenged", "x".repeat(2001), {}).error, /over 2000/);
});

test("evaluation bodies send only documented, non-empty fields", () => {
  assert.deepEqual(evaluationBody(), {});
  assert.deepEqual(evaluationBody({ contextNote: "  " }), {});
  assert.deepEqual(evaluationBody({ contextNote: " Q2 is a proof ", supersedes: null }), {
    context_note: "Q2 is a proof",
  });
  assert.deepEqual(evaluationBody({ supersedes: "e1", reason: " too harsh " }), {
    supersedes_evaluation_id: "e1",
    reassessment_reason: "too harsh",
  });
  assert.deepEqual(evaluationBody({ reason: "ignored without supersedes" }), {});
});

test("challengeable items are graded questions and parts", () => {
  const evaluation = {
    questions: [
      {
        key: "1",
        graded: false,
        marks: 4,
        max_marks: 5,
        parts: [
          { key: "1.a", marks: 2, max_marks: 2 },
          { key: "1.b", marks: 2, max_marks: 3 },
        ],
      },
      { key: "2", graded: true, marks: null, max_marks: null, parts: [] },
    ],
  };
  assert.deepEqual(challengeableItems(evaluation), [
    { key: "1.a", marks: "2 / 2" },
    { key: "1.b", marks: "2 / 3" },
    { key: "2", marks: null },
  ]);
});

test("invalid transitions explain the current state and what is allowed", () => {
  const failure = evaluationError(
    apiError(
      "invalid_review_transition",
      "This evaluation is dismissed; it cannot be challenged now.",
      {
        current_state: "dismissed",
        allowed_actions: ["accepted"],
      },
    ),
  );
  assert.equal(failure.title, "That review action is not allowed now.");
  assert.match(failure.message, /dismissed/);
  assert.deepEqual(failure.items, ["Current status: dismissed. Allowed now: Accept."]);
});

test("backend validation errors list their details", () => {
  const structure = evaluationError(
    apiError("invalid_structure", "The structure is inconsistent.", {
      errors: ["question 1: duplicate key", "part 1.a: negative marks"],
    }),
  );
  assert.deepEqual(structure.items, ["question 1: duplicate key", "part 1.a: negative marks"]);
  const files = evaluationError(
    apiError("submission_unusable", "No usable text.", {
      files: [{ original_filename: "scan.png", reason: "needs_ocr", message: "Looks scanned." }],
    }),
  );
  assert.deepEqual(files.items, ["scan.png: Looks scanned."]);
  const ai = evaluationError(
    apiError("unavailable", "Provider down.", { evaluation_id: "e9", operation_id: "o" }),
  );
  assert.equal(ai.evaluationId, "e9", "a stored failed attempt is named");
  assert.equal(evaluationError(apiError("weird", "Odd.")).title, "The request failed.");
  assert.match(evaluationError(apiError("consent_required", "x")).title, /external AI/);
});

const sub = (id, attempt) => ({ id, attempt_number: attempt, status: "submitted", files: [] });
const entry = (id, submission_id, created_at, state = "completed") => ({
  id,
  submission_id,
  created_at,
  state,
});

test("history is grouped per attempt and nothing is dropped", () => {
  const histories = {
    s1: [entry("e2", "s1", "2026-12-02"), entry("e1", "s1", "2026-12-01", "failed")],
  };
  const groups = historyByAttempt([sub("s1", 1), sub("s2", 2)], histories);
  assert.deepEqual(
    groups.map((g) => [g.submission.attempt_number, g.evaluations?.map((e) => e.id) ?? null]),
    [
      [2, null],
      [1, ["e2", "e1"]],
    ],
  );
});

test("comparison options include completed evaluations across attempts and reassessments", () => {
  const histories = {
    s1: [entry("e2", "s1", "2026-12-02"), entry("e1", "s1", "2026-12-01", "failed")],
    s2: [entry("e3", "s2", "2026-12-03")],
  };
  assert.deepEqual(
    comparable([sub("s1", 1), sub("s2", 2)], histories).map((e) => [e.id, e.attempt_number]),
    [
      ["e3", 2],
      ["e2", 1],
    ],
  );
});

test("item comparison lines up questions and parts", () => {
  const a = {
    questions: [
      {
        key: "1",
        graded: false,
        parts: [{ key: "1.a", marks: 2, max_marks: 2, verdict: "correct" }],
      },
      { key: "2", graded: true, marks: 4, max_marks: 5, verdict: "minor_error", parts: [] },
    ],
  };
  const b = {
    questions: [
      {
        key: "1",
        graded: false,
        parts: [{ key: "1.a", marks: 1.5, max_marks: 2, verdict: "minor_error" }],
      },
      { key: "3", graded: true, marks: null, max_marks: null, verdict: "correct", parts: [] },
    ],
  };
  assert.deepEqual(compareItems(a, b), [
    {
      key: "1.a",
      left: { marks: "2 / 2", verdict: "Correct" },
      right: { marks: "1.5 / 2", verdict: "Minor error" },
      delta: 0.5,
    },
    { key: "2", left: { marks: "4 / 5", verdict: "Minor error" }, right: null, delta: null },
    { key: "3", left: null, right: { marks: null, verdict: "Correct" }, delta: null },
  ]);
});

test("challenge drafts survive in tab storage and never throw", () => {
  const data = new Map();
  const storage = () => ({
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => data.set(k, v),
    removeItem: (k) => data.delete(k),
  });
  assert.deepEqual(readChallengeDraft(storage, "e1"), { comment: "", items: {} });
  assert.equal(
    saveChallengeDraft(storage, "e1", { comment: "too harsh", items: { "1.a": "x" } }),
    true,
  );
  assert.deepEqual(readChallengeDraft(storage, "e1"), {
    comment: "too harsh",
    items: { "1.a": "x" },
  });
  assert.deepEqual(readChallengeDraft(storage, "e2"), { comment: "", items: {} }, "per evaluation");
  saveChallengeDraft(storage, "e1", { comment: "", items: { "1.a": "" } });
  assert.equal(data.size, 0, "an empty draft is removed");
  const broken = () => {
    throw new Error("denied");
  };
  assert.deepEqual(readChallengeDraft(broken, "e1"), { comment: "", items: {} });
  assert.equal(saveChallengeDraft(broken, "e1", { comment: "x", items: {} }), false);
  data.set("uni-tutor:challenge-draft:e3", "{bad json");
  assert.deepEqual(readChallengeDraft(storage, "e3"), { comment: "", items: {} });
});

test("an attempt waits for text extraction before it can be evaluated", () => {
  const file = (name, status) => ({ original_filename: name, extraction_status: status });
  const reading = { files: [file("a.pdf", "succeeded"), file("typed-answer.md", "pending")] };
  const done = { files: [file("a.pdf", "succeeded"), file("typed-answer.md", "succeeded")] };
  const failed = { files: [file("scan.png", "failed")] };
  assert.deepEqual(pendingExtraction(reading), ["typed-answer.md"]);
  assert.deepEqual(pendingExtraction(done), []);
  assert.deepEqual(pendingExtraction(failed), [], "a failed extraction is not waited for");
  assert.deepEqual(pendingExtraction(null), []);
  assert.deepEqual(pendingExtraction({}), []);

  const stale = evaluationError(apiError("extraction_pending", "Still reading."));
  assert.equal(failureStillApplies(stale, reading), true);
  assert.equal(failureStillApplies(stale, done), false, "out of date once extraction finished");
  const other = evaluationError(apiError("submission_unusable", "No text."));
  assert.equal(failureStillApplies(other, done), true, "other failures are kept");
  assert.equal(failureStillApplies(null, done), true);
});
