// Browser regression for AI summaries and course Q&A in the course workspace.
// Every API response is a deterministic fixture served at the browser's network
// boundary; no AI provider is called.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const APP = "http://localhost:3000";
const widths = [360, 390, 768, 1024, 1440];
const long = "Lecture " + "recursion-".repeat(12) + "notes";
const progress = {
  syllabus_total: 0,
  syllabus_completed: 0,
  assignments_total: 0,
  assignments_completed: 0,
  resources_total: 5,
  resources_downloaded: 3,
};
const course = (id, title) => ({
  id,
  title,
  course_number: id === "c" ? "6.0001" : "18.01",
  term: "Fall",
  year: "2016",
  level: null,
  instructors: [],
  description: null,
  original_url: "https://example.com/" + id,
  attribution_text: null,
  last_import: null,
  progress,
  syllabus: [],
  assignments: [],
});
const resource = (id, title, extra) => ({
  id,
  title,
  kind: "file",
  category: "lecture_notes",
  learning_resource_types: [],
  original_url: "https://example.com/" + id,
  source_file_url: null,
  external_urls: {},
  download_status: "downloaded",
  download_error: null,
  state: "saved",
  file_id: "f-" + id,
  extraction_status: "succeeded",
  extraction_outcome: "processed",
  extraction_error: null,
  rights_class: "open_license",
  license_name: "CC BY-NC-SA",
  ...extra,
});
const resources = {
  c: [
    resource("r1", long),
    resource("r2", "Scanned handout", {
      extraction_status: "failed",
      extraction_outcome: "failed",
      extraction_error: { code: "extraction_failed", message: "Parser crashed on page 2." },
    }),
    resource("r3", "External reading", {
      download_status: "link_only",
      state: "link_only",
      file_id: null,
      extraction_status: null,
      extraction_outcome: null,
    }),
    resource("r4", "Problem notes"),
  ],
  c2: [resource("x1", "Calculus notes")],
};
const summary = (id, text, created) => ({
  id,
  course_id: "c",
  resource_id: "r1",
  resource_title: long,
  is_latest: true,
  text,
  source: {
    extraction_id: "e1",
    extraction_status: "succeeded",
    partial: false,
    char_count: 18234,
    chunk_count: 2,
  },
  provider: "fixture-provider",
  model: "fixture-model",
  prompt_version: "course_summary.v1",
  operation_ids: ["o1", "o2", "o3"],
  usage: { input_tokens: 6120, output_tokens: 980 },
  created_at: created,
});
const longText =
  "# Overview\nRecursion solves a problem through smaller instances of itself.\n\n" +
  Array.from(
    { length: 40 },
    (_, i) => "- Point " + (i + 1) + ": a **key** idea about recursion.",
  ).join("\n");
const answered = {
  status: "answered",
  reason: null,
  answer: "A base case stops the recursion [S1]. Each call shrinks the input [S1, S2].",
  sources: [
    {
      id: "S1",
      resource_id: "r1",
      resource_title: long,
      location: { start: { page: 3 }, end: { page: 4 }, label: "pp. 3–4" },
      excerpt: "Every recursive function needs a base case that stops the recursion.",
    },
    {
      id: "S2",
      resource_id: "r4",
      resource_title: "Problem notes",
      location: { start: {}, end: {}, label: null },
      excerpt: "Make the problem smaller on every call.",
    },
  ],
  removed_citations: 1,
  prompt_version: "course_qa.v1",
  resources_searched: 3,
  resources_without_text: 1,
  operation_id: "op",
  provider: "fixture-provider",
  model: "fixture-model",
  usage: { input_tokens: 2400, output_tokens: 120 },
};
const insufficient = {
  status: "insufficient_evidence",
  reason: "no_relevant_material",
  answer: null,
  sources: [],
  removed_citations: 0,
  prompt_version: "course_qa.v1",
  resources_searched: 3,
  resources_without_text: 1,
  operation_id: null,
  provider: null,
  model: null,
  usage: null,
};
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
  const state = {
    aiProblem: null,
    history: [summary("s1", "An earlier summary of recursion.", "2026-12-01T10:00:00+00:00")],
    posts: [],
    unexpected: [],
  };
  const headers = {
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET, POST, PATCH, OPTIONS",
    "access-control-allow-headers": "*",
  };
  const error = (status, code, message, details = null) => ({
    status,
    json: { error: { code, message, details } },
  });
  await page.route("http://localhost:8000/**", async (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;
    if (method === "OPTIONS") return route.fulfill({ status: 204, headers });
    if (method === "POST") state.posts.push({ path, body: request.postDataJSON() });
    let reply = null;
    let m;
    if (path === "/api/health") {
      reply = {
        json: {
          status: "ok",
          app: { name: "Tutor", version: "test", environment: "test" },
          database: { status: "ok" },
          checked_at: new Date().toISOString(),
        },
      };
    } else if (path === "/api/ai/status") reply = { json: aiStatus(state.aiProblem) };
    else if ((m = /^\/api\/courses\/(c2?)$/.exec(path)))
      reply = { json: course(m[1], m[1] === "c" ? "Intro to Programming" : "Calculus") };
    else if ((m = /^\/api\/courses\/(c2?)\/resources$/.exec(path)))
      reply = { json: { resources: resources[m[1]] } };
    else if (path === "/api/courses/c/resources/r1/summaries" && method === "GET")
      reply = { json: { summaries: state.history } };
    else if (path === "/api/courses/c/resources/r1/summaries" && method === "POST") {
      await sleep(700);
      const created = summary("s2", longText, "2026-12-23T09:00:00+00:00");
      state.history = [created, ...state.history.map((s) => ({ ...s, is_latest: false }))];
      reply = { status: 201, json: created };
    } else if (/^\/api\/courses\/c2?\/resources\/[^/]+\/summaries$/.exec(path) && method === "GET")
      reply = { json: { summaries: [] } };
    else if (path === "/api/courses/c/resources/r4/summaries" && method === "POST") {
      await sleep(300);
      reply = error(
        422,
        "extraction_unavailable",
        "No usable text is available: the file was replaced.",
        { extraction_status: "failed", extraction_outcome: "failed", reason: "failed" },
      );
    } else if ((m = /^\/api\/courses\/(c2?)\/questions$/.exec(path))) {
      await sleep(700);
      const question = request.postDataJSON().question;
      if (/fail/i.test(question)) reply = error(503, "unavailable", "The provider is down.");
      else if (/nothing/i.test(question)) reply = { json: insufficient };
      else reply = { json: answered };
    }
    if (!reply) {
      state.unexpected.push(method + " " + path);
      return route.fulfill({ status: 404, headers, json: error(404, "not_found", "x").json });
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
      clipped: [...document.querySelectorAll("main button, main textarea, main summary")]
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
  await page.setViewportSize({ width: 1024, height: 900 });
}

/** Two activations in the same task, before React can re-render the disabled state. */
const doubleClick = (locator) =>
  locator.evaluate((el) => {
    el.click();
    el.click();
  });

try {
  // ---- summaries: history, generation, duplicate prevention, provenance
  const s = await fixture();
  const p = s.page;
  await p.goto(APP + "/courses/c?section=resources");
  const toggle = p.getByRole("button", { name: "AI summary of " + long });
  await toggle.click();
  await p.getByText("An earlier summary of recursion.").waitFor();
  await p.getByText("No summaries of this resource yet.").waitFor({ state: "detached" });
  const generate = p.getByRole("button", { name: "Generate a new summary" });
  await doubleClick(generate);
  await p
    .getByRole("status")
    .filter({ hasText: "Summarizing " + long })
    .waitFor();
  assert.equal(await p.getByRole("button", { name: "Summarizing…" }).isDisabled(), true);
  await p.getByRole("heading", { name: "Overview" }).waitFor();
  const summaryPosts = s.state.posts.filter((x) => x.path.endsWith("/r1/summaries"));
  assert.equal(summaryPosts.length, 1, "one summary request despite a double click");
  const current = p.getByRole("region", { name: "Current summary of " + long });
  await current.getByText("fixture-provider · fixture-model").waitFor();
  await current.getByText(/18,234 characters in 2 parts/).waitFor();
  await current.getByText(/3 AI calls · 6,120 in · 980 out tokens/).waitFor();
  assert.equal(await current.locator("li").count(), 40, "bullets render as a list");
  assert.equal(await current.locator("strong").first().textContent(), "key");
  const expand = current.getByRole("button", { name: "Show the full summary" });
  await expand.click();
  await current.getByRole("button", { name: "Show less" }).waitFor();
  const earlier = p.getByText("Earlier summaries (1)");
  await earlier.click();
  await p.getByText("An earlier summary of recursion.").waitFor();
  await layout(p, "resource summaries");

  // ---- summaries: failed extraction, no saved file, API error
  await p.getByRole("button", { name: "AI summary of Scanned handout" }).click();
  await p
    .getByText("Cannot summarize: Text extraction failed for this file. Parser crashed on page 2.")
    .waitFor();
  await p.getByRole("button", { name: "AI summary of External reading" }).click();
  await p.getByText(/Cannot summarize: This resource has no saved file/).waitFor();
  const disabled = p.getByRole("button", { name: "Generate summary", disabled: true });
  assert.equal(await disabled.count(), 2, "ineligible resources cannot be summarized");
  await p.getByRole("button", { name: "AI summary of Problem notes" }).click();
  const r4 = p.locator("#summaries-r4");
  await r4.getByRole("button", { name: "Generate summary" }).click();
  const alert = r4.getByRole("alert");
  await alert
    .getByText("Summary not created: No usable text could be extracted from this file.")
    .waitFor();
  await alert.getByText("No usable text is available: the file was replaced.").waitFor();
  assert.equal(await r4.getByText("No summaries of this resource yet.").count(), 1);
  assert.deepEqual(s.state.unexpected, []);

  // ---- Q&A: answer with citations, duplicate prevention, insufficient evidence, errors
  await p.getByRole("button", { name: "Ask", exact: true }).first().click();
  const field = p.getByLabel(/answered only from this course/);
  await field.fill("What is a base case?");
  const ask = p.getByRole("button", { name: "Ask", exact: true }).last();
  await doubleClick(ask);
  await p.getByText("Searching this course's materials and drafting an answer…").waitFor();
  await p.getByText("Answer from course materials").waitFor();
  const qaPosts = s.state.posts.filter((x) => x.path === "/api/courses/c/questions");
  assert.equal(qaPosts.length, 1, "one question request despite a double click");
  assert.deepEqual(qaPosts[0].body, { question: "What is a base case?" });
  const cite = p.getByRole("link", { name: "Source S1" }).first();
  assert.equal(await cite.getAttribute("href"), "#qa-1-S1");
  assert.equal(await p.getByRole("link", { name: /Source S\d/ }).count(), 3);
  const sources = p.getByRole("list", { name: "Cited course sources" });
  await sources.getByText("pp. 3–4").waitFor();
  await sources.getByText("Make the problem smaller on every call.").waitFor();
  assert.match(
    await sources.getByRole("link", { name: long }).getAttribute("href"),
    /\/api\/resources\/r1\/file$/,
    "citation traces to the saved course file",
  );
  await p.getByText(/Searched 3 resources with text \(1 without usable text\)/).waitFor();
  await p.getByText(/1 invalid citation removed/).waitFor();
  await cite.click();
  assert.equal(new URL(p.url()).hash, "#qa-1-S1");
  assert.equal(await field.inputValue(), "", "the field clears after an answer");

  await field.fill("Tell me nothing relevant");
  await ask.click();
  await p.getByText("Not enough evidence in this course to answer.").waitFor();
  await p.getByText(/Nothing in this course's materials matched the question/).waitFor();
  const insufficientEntry = p.locator("li", { hasText: "Tell me nothing relevant" });
  assert.equal(await insufficientEntry.getByText("Answer from course materials").count(), 0);
  await insufficientEntry.getByText(/no AI call/).waitFor();

  await field.fill("This will fail");
  await ask.click();
  const failure = p.getByRole("alert").filter({ hasText: "No answer" });
  await failure
    .getByText(
      "No answer: The AI provider could not be reached. Check your internet connection, then try again.",
    )
    .waitFor();
  await failure.getByText("The provider is down.").waitFor();
  assert.equal(await field.inputValue(), "This will fail", "a failed question stays editable");
  await layout(p, "course questions");

  // the thread survives switching sections within the course
  await p.getByRole("button", { name: "Overview" }).click();
  await p.getByRole("button", { name: "Ask", exact: true }).first().click();
  assert.equal(await p.getByText("What is a base case?").count(), 1);
  assert.deepEqual(s.state.unexpected, []);
  await p.close();

  // ---- course context: another course starts empty and asks only about itself
  const other = await fixture();
  const o = other.page;
  await o.goto(APP + "/courses/c2?section=questions");
  await o.getByText("No questions yet.", { exact: false }).waitFor();
  assert.equal(await o.getByText("What is a base case?").count(), 0);
  await o.getByLabel(/answered only from this course/).fill("Limits?");
  await o.getByRole("button", { name: "Ask", exact: true }).last().click();
  await o.getByText("Answer from course materials").waitFor();
  assert.deepEqual(
    other.state.posts.map((x) => x.path),
    ["/api/courses/c2/questions"],
  );
  // A cited resource that is not in this course is shown by title only, never linked.
  const foreign = o.getByRole("list", { name: "Cited course sources" });
  assert.equal(await foreign.getByRole("link").count(), 0);
  assert.deepEqual(other.state.unexpected, []);
  await o.close();

  // ---- AI not ready: consent missing blocks both features with an explanation
  const blocked = await fixture();
  blocked.state.aiProblem = "consent_required";
  const b = blocked.page;
  await b.goto(APP + "/courses/c?section=questions");
  await b.getByText(/Course Q&A is unavailable: .*external AI provider/).waitFor();
  await b.getByLabel(/answered only from this course/).fill("What is a base case?");
  assert.equal(await b.getByRole("button", { name: "Ask", exact: true }).last().isDisabled(), true);
  await b.getByRole("button", { name: "Resources" }).click();
  await b.getByRole("button", { name: "AI summary of " + long }).click();
  await b.getByText(/AI summaries are unavailable: .*external AI provider/).waitFor();
  assert.equal(await b.getByRole("button", { name: "Generate a new summary" }).isDisabled(), true);
  await b.getByText("An earlier summary of recursion.").waitFor();
  assert.deepEqual(blocked.state.posts, [], "nothing is sent while AI is not ready");
  await b.close();
  console.log("study features PASS");
} finally {
  await browser.close();
}
