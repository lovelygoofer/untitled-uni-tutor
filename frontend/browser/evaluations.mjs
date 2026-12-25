// Browser regression for assignment evaluation and the evaluation review lifecycle.
// The backend is a deterministic, stateful fixture served at the browser's network
// boundary (its review transitions copy backend/app/services/grading/reviews.py);
// no AI provider is called.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const APP = "http://localhost:3000";
const widths = [360, 390, 768, 1024, 1440];
const NOT_OFFICIAL = "AI-assisted evaluation. Not an official grade.";
const TRANSITIONS = {
  unreviewed: ["accepted", "challenged", "dismissed"],
  accepted: ["challenged", "dismissed"],
  challenged: ["accepted", "challenged", "dismissed"],
  dismissed: ["accepted"],
};

const course = {
  id: "c",
  title: "Calculus",
  course_number: "18.01",
  term: "Fall",
  year: "2026",
  level: null,
  instructors: [],
  description: null,
  original_url: "https://example.com/c",
  attribution_text: null,
  last_import: null,
  progress: {
    syllabus_total: 0,
    syllabus_completed: 0,
    assignments_total: 1,
    assignments_completed: 0,
    resources_total: 0,
    resources_downloaded: 0,
  },
  syllabus: [],
  assignments: [
    {
      id: "a",
      course_id: "c",
      syllabus_item_id: null,
      title: "Problem set 1",
      kind: "problem_set",
      instructions: "Question 1. Differentiate. Question 2. State the product rule.",
      sequence_number: 1,
      original_deadline: null,
      personal_deadline: null,
      problem_resource_id: null,
      solution_resource_id: null,
      pairing_source: null,
      needs_review: false,
      completion_status: "in_progress",
      completed_at: null,
      source: "user",
    },
  ],
};
const file = (id) => ({
  id,
  sequence: 1,
  original_filename: "answers-" + id + ".pdf",
  size_bytes: 2048,
  detected_kind: "pdf",
  extraction_status: "succeeded",
  extraction_id: null,
  created_at: "2026-12-01T09:00:00+00:00",
});
const submissions = [
  {
    id: "s1aaaaaaaa",
    assignment_id: "a",
    attempt_number: 1,
    status: "submitted",
    notes: null,
    submitted_at: "2026-12-01T09:00:00+00:00",
    created_at: "2026-12-01T09:00:00+00:00",
    files: [file("f1")],
  },
  {
    id: "s2bbbbbbbb",
    assignment_id: "a",
    attempt_number: 2,
    status: "submitted",
    notes: null,
    submitted_at: "2026-12-10T09:00:00+00:00",
    created_at: "2026-12-10T09:00:00+00:00",
    files: [file("f2")],
  },
];

const item = (key) => ({
  id: "i-" + key,
  key,
  question_key: key.split(".")[0],
  part_key: key.includes(".") ? key.split(".")[1] : null,
  level: key.includes(".") ? "part" : "question",
  graded: true,
  verdict: "correct",
  marks: null,
  max_marks: null,
  answer_found: true,
  rationale: null,
  correct_aspects: [],
  issues: [],
  criteria: [],
  solution_comparison: null,
  references: [],
  strengths: [],
  improvements: [],
  confidence: "high",
  uncertainty: null,
  ambiguous_question: false,
  suspected_instructions_in_submission: false,
  alternative_method: false,
  operation_id: "op",
  attempts: 1,
});

function evaluation(id, submission_id, created_at, extra = {}) {
  return {
    id,
    submission_id,
    assignment_id: "a",
    course_id: "c",
    state: "completed",
    mode: "rubric_based",
    official: false,
    label: NOT_OFFICIAL,
    provisional: false,
    provisional_reasons: [],
    notes: [],
    basis: { rubric: true, solution: true, independent: false },
    confidence: { source: "high", model: "high", overall: "high" },
    score: { total_marks: 8, max_marks: 10, available: true },
    total_marks: 8,
    max_marks: 10,
    verdict_summary: { correct: 1, minor_error: 1 },
    error: null,
    summary: NOT_OFFICIAL,
    strengths: [{ item_key: "1.a", text: "Clear use of the power rule." }],
    improvements: [{ item_key: "1.b", text: "State the chain rule step." }],
    questions: [
      {
        ...item("1"),
        graded: false,
        verdict: null,
        marks: 4,
        max_marks: 5,
        parts: [
          { ...item("1.a"), marks: 2, max_marks: 2, rationale: "Correct derivative." },
          {
            ...item("1.b"),
            verdict: "minor_error",
            marks: 2,
            max_marks: 3,
            rationale: "Right answer, but a step is **missing**.",
            correct_aspects: ["Final result is right."],
            issues: [
              {
                description: "The chain rule step is not shown.",
                kind: "omission",
                severity: "minor",
                marks_deducted: 1,
                evidence: { quote: null, missing: true },
                references: ["R1"],
              },
            ],
            criteria: [
              {
                criterion: "Shows the chain rule",
                source: "R1",
                marks_awarded: 0,
                max_marks: 1,
                comment: "Not shown.",
              },
            ],
            references: [
              {
                id: "R1",
                kind: "rubric",
                resource_id: null,
                title: "Marking scheme",
                location: null,
                label: "Marking scheme",
                excerpt: "1 mark for showing the chain rule.",
              },
            ],
            confidence: "medium",
            uncertainty: "Handwriting on line 3 is unclear.",
          },
        ],
      },
      {
        ...item("2"),
        marks: 4,
        max_marks: 5,
        verdict: "minor_error",
        rationale: "Mostly right.",
        parts: [],
      },
    ],
    structure: [],
    structure_source: "user",
    inputs: {},
    packet_hash: "h",
    context_note: null,
    reassessment_reason: null,
    supersedes_evaluation_id: null,
    superseded_by: [],
    is_latest: false,
    prompt_version: "assignment_evaluation.v1",
    provider: "fixture-provider",
    model: "fixture-model",
    operation_ids: ["o1", "o2"],
    usage: { input_tokens: 9000, output_tokens: 1500 },
    validation_errors: null,
    created_at,
    ...extra,
  };
}

const provisionalOne = evaluation("eA111111", "s1aaaaaaaa", "2026-12-02T10:00:00+00:00", {
  mode: "provisional",
  provisional: true,
  provisional_reasons: [{ code: "no_official_rubric", origin: "source", detail: null }],
  notes: [{ code: "total_unknown", detail: "Question 2 has no marks." }],
  basis: { rubric: false, solution: false, independent: true },
  score: { total_marks: null, max_marks: 10, available: false },
  total_marks: null,
});
const failedOne = evaluation("eF111111", "s1aaaaaaaa", "2026-12-01T10:00:00+00:00", {
  state: "failed",
  error: { code: "timeout", message: "The provider did not answer in time." },
  model: null, // a provider that failed may not report a model
  questions: [],
  score: { total_marks: null, max_marks: null, available: false },
  total_marks: null,
  max_marks: null,
});

const aiStatus = (problem) => ({
  ready: !problem,
  allow_external: !problem,
  tasks: Object.fromEntries(
    ["course_summary", "course_qa", "assignment_evaluation", "explanation"].map((task) => [
      task,
      { task, provider: "fixture", model: "m", external: true, ready: !problem, problem },
    ]),
  ),
});

const browser = await chromium.launch();
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function fixture() {
  const page = await browser.newPage();
  page.on("dialog", (dialog) => dialog.accept());
  const state = {
    aiProblem: null,
    evalFail: false,
    reviewFail: false,
    staleTransition: false,
    slowLists: true,
    extracting: true,
    evaluations: [provisionalOne, failedOne],
    reviews: {},
    sequence: 0,
    posts: [],
    unexpected: [],
    created: 0,
  };
  const reviewState = (id) => (state.reviews[id] ?? []).at(-1)?.action ?? "unreviewed";
  const latestCompleted = (sid) =>
    state.evaluations
      .filter((e) => e.submission_id === sid && e.state === "completed")
      .sort((x, y) => y.created_at.localeCompare(x.created_at))[0]?.id;
  const full = (e) => ({
    ...e,
    is_latest: e.id === latestCompleted(e.submission_id),
    superseded_by: state.evaluations
      .filter((x) => x.supersedes_evaluation_id === e.id)
      .map((x) => x.id),
    review_state: reviewState(e.id),
  });
  const summaryOf = (e) => {
    const f = full(e);
    return {
      id: f.id,
      submission_id: f.submission_id,
      state: f.state,
      mode: f.mode,
      official: false,
      label: NOT_OFFICIAL,
      provisional: f.provisional,
      total_marks: f.total_marks,
      max_marks: f.max_marks,
      confidence: f.confidence.overall,
      verdict_summary: f.verdict_summary,
      error: f.error,
      is_latest: f.is_latest,
      supersedes_evaluation_id: f.supersedes_evaluation_id,
      provider: f.provider,
      model: f.model,
      created_at: f.created_at,
      review_state: f.review_state,
    };
  };
  const headers = {
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET, POST, PATCH, OPTIONS",
    "access-control-allow-headers": "*",
  };
  const fail = (status, code, message, details = null) => ({
    status,
    json: { error: { code, message, details } },
  });
  const created = () => {
    state.created += 1;
    return "2026-12-2" + state.created + "T10:00:00+00:00";
  };

  await page.route("http://localhost:8000/**", async (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;
    if (method === "OPTIONS") return route.fulfill({ status: 204, headers });
    const body = method === "POST" ? request.postDataJSON() : null;
    if (method === "POST") state.posts.push({ path, body });
    let reply = null;
    let m;
    if (path === "/api/health")
      reply = {
        json: {
          status: "ok",
          app: { name: "Tutor", version: "t", environment: "t" },
          database: { status: "ok" },
          checked_at: new Date().toISOString(),
        },
      };
    else if (path === "/api/ai/status") reply = { json: aiStatus(state.aiProblem) };
    else if (path === "/api/courses/c") reply = { json: course };
    else if (path === "/api/courses/c/resources") reply = { json: { resources: [] } };
    else if (path === "/api/submissions/limits")
      reply = {
        json: {
          max_file_bytes: 52428800,
          max_file_size_text: "50 MiB",
          max_files_per_submission: 50,
        },
      };
    else if (path === "/api/assignments/a/submissions") {
      // Attempt 2's text is still being extracted until the test says otherwise.
      const pending = (sub) =>
        state.extracting && sub.attempt_number === 2
          ? { ...sub, files: sub.files.map((f) => ({ ...f, extraction_status: "pending" })) }
          : sub;
      reply = { json: { submissions: submissions.map(pending) } };
    } else if ((m = /^\/api\/submissions\/([^/]+)\/evaluations$/.exec(path))) {
      const sid = m[1];
      if (method === "GET") {
        if (state.slowLists) await sleep(600);
        const list = state.evaluations
          .filter((e) => e.submission_id === sid)
          .sort((x, y) => y.created_at.localeCompare(x.created_at))
          .map(summaryOf);
        reply = { json: { evaluations: list } };
      } else {
        await sleep(700);
        if (state.evalFail) {
          const stored = evaluation("eF222222", sid, created(), {
            state: "failed",
            error: { code: "unavailable", message: "The provider is down." },
            questions: [],
            total_marks: null,
            max_marks: null,
            score: { total_marks: null, max_marks: null, available: false },
          });
          state.evaluations.push(stored);
          reply = fail(503, "unavailable", "The provider is down.", {
            evaluation_id: stored.id,
            operation_id: "o",
          });
        } else {
          const id = body.supersedes_evaluation_id ? "eC333333" : "eB222222";
          const made = evaluation(id, sid, created(), {
            supersedes_evaluation_id: body.supersedes_evaluation_id ?? null,
            reassessment_reason: body.reassessment_reason ?? null,
            context_note: body.context_note ?? null,
            ...(body.supersedes_evaluation_id
              ? { score: { total_marks: 9, max_marks: 10, available: true }, total_marks: 9 }
              : {}),
          });
          state.evaluations.push(made);
          reply = { status: 201, json: { ...full(made), review_state: "unreviewed" } };
        }
      }
    } else if ((m = /^\/api\/evaluations\/([^/]+)$/.exec(path))) {
      const e = state.evaluations.find((x) => x.id === m[1]);
      reply = e ? { json: full(e) } : fail(404, "not_found", "Evaluation not found.");
    } else if ((m = /^\/api\/submissions\/([^/]+)\/evaluations\/([^/]+)\/reviews$/.exec(path))) {
      const e = state.evaluations.find((x) => x.id === m[2] && x.submission_id === m[1]);
      if (!e) reply = fail(404, "not_found", "Evaluation not found for this submission.");
      else if (method === "GET") {
        const current = reviewState(e.id);
        reply = {
          json: {
            evaluation_id: e.id,
            review_state: current,
            allowed_actions: e.state === "completed" ? TRANSITIONS[current] : [],
            reviews: state.reviews[e.id] ?? [],
          },
        };
      } else {
        await sleep(400);
        const current = reviewState(e.id);
        if (state.reviewFail) reply = fail(503, "unavailable", "The backend is busy.");
        else if (state.staleTransition)
          reply = fail(
            409,
            "invalid_review_transition",
            "This evaluation is accepted; it cannot be accepted now (allowed: challenged, dismissed).",
            { current_state: "accepted", allowed_actions: ["challenged", "dismissed"] },
          );
        else if (!TRANSITIONS[current].includes(body.action))
          reply = fail(409, "invalid_review_transition", "Not allowed.", {
            current_state: current,
            allowed_actions: TRANSITIONS[current],
          });
        else {
          state.sequence += 1;
          const review = {
            id: "rv" + state.sequence,
            evaluation_id: e.id,
            action: body.action,
            previous_state: current,
            comment: body.comment ?? null,
            item_challenges: body.item_challenges ?? [],
            sequence: state.sequence,
            created_at: "2026-12-23T1" + state.sequence + ":00:00+00:00",
          };
          state.reviews[e.id] = [...(state.reviews[e.id] ?? []), review];
          reply = { status: 201, json: { ...review, review_state: body.action } };
        }
      }
    } else if (path === "/api/assignments/a/accepted-evaluation") {
      const accepted = state.evaluations
        .filter((e) => reviewState(e.id) === "accepted")
        .sort((x, y) => state.reviews[y.id].at(-1).sequence - state.reviews[x.id].at(-1).sequence);
      const attempt = (e) => submissions.find((s) => s.id === e.submission_id).attempt_number;
      const evaluationOf = (e) => ({ ...summaryOf(e), attempt_number: attempt(e) });
      if (accepted.length)
        reply = {
          json: {
            assignment_id: "a",
            evaluations_considered: 0,
            status: "accepted",
            label: "Accepted by you (AI-assisted, not an official grade)",
            evaluation: evaluationOf(accepted[0]),
            accepted_review: state.reviews[accepted[0].id].at(-1),
          },
        };
      else {
        const shown = state.evaluations
          .filter((e) => e.state === "completed" && reviewState(e.id) !== "dismissed")
          .sort((x, y) => y.created_at.localeCompare(x.created_at))[0];
        reply = {
          json: {
            assignment_id: "a",
            evaluations_considered: 0,
            status: shown ? "not_accepted" : "none",
            label: shown ? NOT_OFFICIAL : null,
            evaluation: shown ? evaluationOf(shown) : null,
            accepted_review: null,
          },
        };
      }
    }
    if (!reply) {
      state.unexpected.push(method + " " + path);
      reply = fail(404, "not_found", "Unexpected fixture path.");
    }
    await route.fulfill({ status: reply.status ?? 200, headers, json: reply.json });
  });
  return { page, state };
}

async function layout(page, name) {
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    const result = await page.evaluate(() => ({
      width: document.documentElement.scrollWidth,
      clipped: [...document.querySelectorAll("main button, main textarea, main select")]
        .filter(
          (el) =>
            el.getClientRects().length &&
            (el.getBoundingClientRect().right > innerWidth + 1 ||
              el.getBoundingClientRect().left < -1),
        )
        .map((el) => el.outerHTML.slice(0, 160)),
    }));
    assert.ok(result.width <= width, name + " overflow " + width + ": " + result.width);
    assert.deepEqual(result.clipped, [], name + " clipped controls " + width);
    console.log(name, width, "PASS");
  }
  await page.setViewportSize({ width: 1100, height: 900 });
}

const doubleClick = (locator) =>
  locator.evaluate((el) => {
    el.click();
    el.click();
  });
const posts = (state, suffix) => state.posts.filter((p) => p.path.endsWith(suffix));

async function openPanel(page) {
  await page.goto(APP + "/courses/c?section=assignments");
  await page.getByRole("button", { name: "Submissions and evaluation" }).click();
  return page.getByRole("region", { name: "AI-assisted evaluation" });
}

try {
  const { page: p, state } = await fixture();
  await p.setViewportSize({ width: 1100, height: 900 });
  const panel = await openPanel(p);

  // ---- loading and empty states, history with a failed attempt
  await panel.getByRole("status").filter({ hasText: "Loading evaluations…" }).first().waitFor();
  await panel.getByText("Not evaluated yet.").waitFor();
  await panel.getByText(NOT_OFFICIAL, { exact: false }).first().waitFor();
  const attempt1 = panel.getByRole("region", { name: "Attempt 1 evaluations" });
  await attempt1.getByText("Provisional (no official rubric)").waitFor();
  await attempt1.getByText("Failed").waitFor();
  await attempt1.getByText("The provider did not answer in time.").waitFor();
  await panel
    .getByRole("note", { name: "Assignment result" })
    .getByText(/not accepted/)
    .waitFor();
  state.slowLists = false;

  // ---- an attempt whose text is still being extracted cannot be evaluated yet
  const evaluate2 = panel.getByRole("button", { name: "Evaluate attempt 2", exact: true });
  const attempt2Group = panel.getByRole("region", { name: "Attempt 2 evaluations" });
  const waiting = attempt2Group
    .getByRole("status")
    .filter({ hasText: "Waiting for text extraction (answers-f2.pdf)" });
  await waiting.waitFor();
  assert.equal(await evaluate2.isDisabled(), true, "evaluation waits for text extraction");
  await evaluate2.evaluate((el) => el.click());
  state.extracting = false; // the submission panel polls and picks this up
  await waiting.waitFor({ state: "detached", timeout: 10000 });
  assert.equal(await evaluate2.isDisabled(), false);
  assert.equal(posts(state, "/evaluations").length, 0, "nothing was sent while extracting");

  // ---- evaluation creation: one request despite a double click, in progress, then success
  await panel.getByLabel(/Note for the evaluator/).fill("Question 2 is a proof.");
  await doubleClick(evaluate2);
  await panel.getByRole("status").filter({ hasText: "Evaluating attempt 2…" }).waitFor();
  assert.equal(
    await panel.getByRole("button", { name: "Evaluate attempt 1 again" }).isDisabled(),
    true,
    "other evaluations wait while one runs",
  );
  await panel.getByText("Evaluation eB222222 is ready.").waitFor();
  assert.equal(posts(state, "/s2bbbbbbbb/evaluations").length, 1, "one evaluation request");
  assert.deepEqual(posts(state, "/s2bbbbbbbb/evaluations")[0].body, {
    context_note: "Question 2 is a proof.",
  });

  // ---- retrieval: rubric-based detail, partial credit, deductions, references
  const detail = panel.getByRole("region", { name: "Evaluation eB222222" });
  await detail.getByText("Rubric-based", { exact: true }).waitFor();
  await detail.getByText("8 / 10 marks").waitFor();
  const part = detail.getByRole("region", { name: "Part 1.b evaluation" });
  await part.getByText("2 / 3 marks").waitFor();
  await part.getByText("Minor error").waitFor();
  await part.getByText(/−1 minor omission:/).waitFor();
  await part.getByText("Evidence: missing from the answer").waitFor();
  await part.getByText("Shows the chain rule").waitFor();
  await part.getByText("1 mark for showing the chain rule.").waitFor();
  await part
    .getByText(/AI confidence: medium\. Uncertainty: Handwriting on line 3 is unclear\./)
    .waitFor();
  assert.equal(await part.locator("strong").first().textContent(), "missing");
  await detail.getByText("Clear use of the power rule.").waitFor();
  await detail.getByText("State the chain rule step.").waitFor();
  await detail.getByText(/Evaluation eB222222 of attempt 2/).waitFor();

  // ---- provisional evaluation without a valid total
  await attempt1.getByRole("button", { name: "Open evaluation eA111111" }).click();
  const provisional = panel.getByRole("region", { name: "Evaluation eA111111" });
  await provisional.getByText("Provisional (no official rubric)").waitFor();
  await provisional.getByText("Not available (no valid computed total)").waitFor();
  await provisional.getByText("No official rubric was used.").waitFor();
  await provisional
    .getByText(/A total could not be computed\. Question 2 has no marks\./)
    .waitFor();
  assert.equal(await provisional.getByText("8 / 10 marks").count(), 0);

  // ---- a failed evaluation cannot be reviewed
  await attempt1.getByRole("button", { name: "Open evaluation eF111111" }).click();
  const failed = panel.getByRole("region", { name: "Evaluation eF111111" });
  await failed.getByText(/This evaluation failed and has no result/).waitFor();
  await failed.getByText("Failed", { exact: true }).waitFor();
  assert.equal(
    await failed.getByText(/Provisional|Rubric-based/).count(),
    0,
    "a failed evaluation is not labelled with a grading mode",
  );
  await failed.getByText(/fixture-provider · model unknown/).waitFor();
  await failed.getByText(/cannot be reviewed/).waitFor();
  await layout(p, "failed evaluation");

  // ---- accept (double click → one request), status, history, assignment result
  const attempt2 = panel.getByRole("region", { name: "Attempt 2 evaluations" });
  await attempt2.getByRole("button", { name: "Open evaluation eB222222" }).click();
  const review = detail.getByRole("region", { name: "Your review of this evaluation" });
  await review.getByText("Unreviewed", { exact: true }).waitFor();
  await review.getByText(/The AI evaluation above is never changed/).waitFor();
  await doubleClick(review.getByRole("button", { name: "Accept evaluation" }));
  await review.getByText("Recorded: accepted by you.").waitFor();
  assert.equal(posts(state, "/eB222222/reviews").length, 1, "one review request");
  await review.getByText("Accepted by you", { exact: true }).first().waitFor();
  await review.getByText(/Unreviewed →/).waitFor();
  assert.equal(await review.getByRole("button", { name: "Accept evaluation" }).count(), 0);
  await panel
    .getByRole("note", { name: "Assignment result" })
    .getByText("Accepted by you (AI-assisted, not an official grade)")
    .waitFor();
  await detail.getByText("8 / 10 marks").waitFor(); // the evaluation itself is unchanged

  // ---- challenge: a failed request keeps the typed text (also across a reload)
  await review.getByRole("button", { name: "Challenge evaluation" }).click();
  await review.getByLabel("Why do you disagree? (overall)").fill("Part 1.b deserves full marks.");
  await review.getByText("Challenge specific questions or parts").click();
  await review.getByLabel("Argument for 1.b").fill("The chain rule is on line 2.");
  state.reviewFail = true;
  await review.getByRole("button", { name: "Send challenge" }).click();
  await review
    .getByRole("alert")
    .getByText(/Review not recorded/)
    .waitFor();
  assert.equal(
    await review.getByLabel("Why do you disagree? (overall)").inputValue(),
    "Part 1.b deserves full marks.",
  );
  assert.equal(
    await review.getByLabel("Argument for 1.b").inputValue(),
    "The chain rule is on line 2.",
  );
  await p.reload();
  const panel2 = await (async () => {
    await p.getByRole("button", { name: "Submissions and evaluation" }).click();
    return p.getByRole("region", { name: "AI-assisted evaluation" });
  })();
  const attempt2b = panel2.getByRole("region", { name: "Attempt 2 evaluations" });
  await attempt2b.getByRole("button", { name: "Open evaluation eB222222" }).click();
  const review2 = panel2
    .getByRole("region", { name: "Evaluation eB222222" })
    .getByRole("region", { name: "Your review of this evaluation" });
  await review2.getByRole("button", { name: "Challenge evaluation" }).click();
  assert.equal(
    await review2.getByLabel("Why do you disagree? (overall)").inputValue(),
    "Part 1.b deserves full marks.",
    "the challenge survives a reload in this tab",
  );
  state.reviewFail = false;
  await review2.getByRole("button", { name: "Send challenge" }).click();
  await review2.getByText("Recorded: challenged.").waitFor();
  assert.deepEqual(posts(state, "/eB222222/reviews").at(-1).body, {
    action: "challenged",
    comment: "Part 1.b deserves full marks.",
    item_challenges: [{ item_key: "1.b", argument: "The chain rule is on line 2." }],
  });
  await review2.getByText("1.b: The chain rule is on line 2.").waitFor();
  await review2.getByText(/Accepted by you → Challenged/).waitFor();
  assert.equal(
    await p.evaluate(() => sessionStorage.getItem("uni-tutor:challenge-draft:eB222222")),
    null,
    "a sent challenge clears its draft",
  );

  // ---- dismiss (confirmed), then an invalid transition reported by the backend
  await review2.getByRole("button", { name: "Dismiss evaluation" }).click();
  await review2.getByText("Recorded: dismissed.").waitFor();
  assert.deepEqual(
    await review2.getByRole("button").allTextContents(),
    ["Accept evaluation"],
    "only the backend's allowed actions are offered",
  );
  state.staleTransition = true;
  await review2.getByRole("button", { name: "Accept evaluation" }).click();
  const invalid = review2.getByRole("alert");
  await invalid.getByText("Review not recorded: That review action is not allowed now.").waitFor();
  await invalid.getByText("Current status: accepted. Allowed now: Challenge, Dismiss.").waitFor();
  state.staleTransition = false;

  // ---- reassessment: a new, separate evaluation; the original stays
  const detail2 = panel2.getByRole("region", { name: "Evaluation eB222222" });
  await detail2.getByLabel(/Request a reassessment/).fill("Please look at line 2 again.");
  await detail2.getByRole("button", { name: "Request reassessment" }).click();
  await panel2.getByText("Evaluation eC333333 is ready.").waitFor();
  assert.deepEqual(posts(state, "/s2bbbbbbbb/evaluations").at(-1).body, {
    supersedes_evaluation_id: "eB222222",
    reassessment_reason: "Please look at line 2 again.",
  });
  await attempt2b.getByText("reassessment of eB222222").waitFor();
  await attempt2b.getByRole("button", { name: "Open evaluation eB222222" }).waitFor();
  await panel2
    .getByRole("region", { name: "Evaluation eC333333" })
    .getByText("9 / 10 marks")
    .waitFor();

  // ---- comparison of the latest evaluation with earlier ones
  await panel2.getByText("Compare evaluations").click();
  const table = panel2.getByRole("table", { name: "Evaluation comparison" });
  await table.waitFor();
  const rows = await table.locator("tbody tr").allTextContents();
  assert.ok(
    rows.some((r) => r.startsWith("1.b")),
    rows.join(" | "),
  );
  assert.ok(rows.at(-1).includes("9 / 10") && rows.at(-1).includes("8 / 10"), rows.at(-1));
  await layout(p, "evaluation history and review");

  // ---- evaluation failure: stored failed attempt appears in history
  state.evalFail = true;
  await panel2.getByRole("button", { name: "Evaluate attempt 1 again" }).click();
  const evalFailure = panel2.getByRole("alert").filter({ hasText: /^Evaluation failed:/ });
  await evalFailure
    .getByText(
      "Evaluation failed: The AI provider could not be reached. Check your internet connection.",
    )
    .waitFor();
  await evalFailure.getByText("The provider is down.").waitFor();
  await panel2
    .getByRole("region", { name: "Evaluation eF222222" })
    .getByText(/failed and has no result/)
    .waitFor();
  assert.deepEqual(state.unexpected, []);
  await p.close();

  // ---- consent not given: evaluation is blocked and nothing is sent
  const blocked = await fixture();
  blocked.state.aiProblem = "consent_required";
  blocked.state.slowLists = false;
  blocked.state.extracting = false;
  const bp = await openPanel(blocked.page);
  await bp.getByText(/Evaluation is unavailable: .*external AI provider/).waitFor();
  assert.equal(await bp.getByRole("button", { name: "Evaluate attempt 2" }).isDisabled(), true);
  assert.deepEqual(blocked.state.posts, []);
  await blocked.page.close();
  console.log("evaluation features PASS");
} finally {
  await browser.close();
}
