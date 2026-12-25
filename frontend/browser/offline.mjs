// Browser regression for the offline study experience (#53).
//
// What "offline" means here: the internet is gone, but this computer is not. The
// frontend and backend both run locally, so the browser can still reach localhost.
// The test therefore (1) reports the browser as offline through navigator.onLine and
// the online/offline events, exactly as Chromium does when the network drops, and
// (2) refuses every request to a host other than localhost, recording it. The local
// backend is a deterministic, stateful fixture. No AI provider is called.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const APP = "http://localhost:3000";
const widths = [360, 390, 768, 1024, 1440];

const progress = {
  syllabus_total: 1,
  syllabus_completed: 0,
  assignments_total: 1,
  assignments_completed: 0,
  resources_total: 4,
  resources_downloaded: 2,
};
const assignment = {
  id: "a",
  course_id: "c",
  syllabus_item_id: null,
  title: "Problem set 1",
  kind: "problem_set",
  instructions: "Question 1. Define a feedback loop.",
  sequence_number: 1,
  original_deadline: null,
  personal_deadline: null,
  problem_resource_id: null,
  solution_resource_id: null,
  pairing_source: null,
  needs_review: false,
  completion_status: "not_started",
  completed_at: null,
  source: "user",
};
const syllabusItem = {
  id: "s1",
  parent_id: null,
  title: "Week 1: Feedback",
  item_type: "lecture",
  description: "Loops and stability.",
  body_text: "Read the lecture notes before class.",
  sequence_number: 1,
  source_url: null,
  original_deadline: null,
  personal_scheduled_date: null,
  completion_status: "not_started",
  removed_upstream: false,
};
const resource = (id, title, extra) => ({
  id,
  title,
  kind: "file",
  category: "lecture_notes",
  learning_resource_types: ["Lecture Notes"],
  original_url: "https://ocw.mit.edu/courses/x/resources/" + id + "/",
  source_file_url: null,
  external_urls: {},
  expected_size_bytes: null,
  expected_mime_type: "application/pdf",
  size_bytes: null,
  download_status: "downloaded",
  download_error: null,
  state: "saved",
  extraction_status: "succeeded",
  extraction_outcome: "processed",
  extraction_error: null,
  rights_class: "open_license",
  rights_source: null,
  license_name: "CC BY-NC-SA",
  license_url: null,
  attribution_text: null,
  file_id: "f-" + id,
  local_file: true,
  syllabus_item_id: null,
  assignment_id: null,
  removed_upstream: false,
  metadata_fetched: true,
  ...extra,
});
const resources = [
  resource("saved", "Lecture 1 Notes", {}),
  resource("gone", "Lecture 2 Notes", { local_file: false }),
  resource("video", "Lecture 1 Video", {
    category: "video",
    download_status: "link_only",
    state: "link_only",
    file_id: null,
    local_file: false,
    extraction_status: null,
    extraction_outcome: null,
  }),
  resource("later", "Problem Set 1 Solutions", {
    download_status: "discovered",
    state: "not_selected",
    file_id: null,
    local_file: false,
    extraction_status: null,
    extraction_outcome: null,
  }),
];
const PDF = "%PDF-1.4\n% synthetic lecture notes\n%%EOF\n";

const aiStatus = {
  ready: true,
  allow_external: true,
  tasks: Object.fromEntries(
    ["course_summary", "course_qa", "assignment_evaluation", "explanation"].map((task) => [
      task,
      { task, provider: "fixture", model: "m", external: true, ready: true, problem: null },
    ]),
  ),
};

const browser = await chromium.launch();
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function fixture() {
  const context = await browser.newContext();
  // Connectivity as the page sees it; it survives reloads in this tab like a real outage.
  await context.addInitScript(() => {
    const offline = () => sessionStorage.getItem("test:offline") === "1";
    Object.defineProperty(Navigator.prototype, "onLine", {
      configurable: true,
      get: () => !offline(),
    });
    window.__setOnline = (online) => {
      if (online) sessionStorage.removeItem("test:offline");
      else sessionStorage.setItem("test:offline", "1");
      window.dispatchEvent(new Event(online ? "online" : "offline"));
    };
  });
  const page = await context.newPage();
  const state = {
    assignment: { ...assignment },
    syllabus: { ...syllabusItem },
    patches: [],
    posts: [],
    unexpected: [],
    external: [],
    failCourseOnce: false,
    slowSummary: false,
    summaryOutcome: null,
  };
  // The internet is down: nothing but this computer can be reached.
  await context.route(
    (url) => !["localhost", "127.0.0.1"].includes(url.hostname),
    (route) => {
      state.external.push(route.request().url());
      return route.abort("internetdisconnected");
    },
  );
  const headers = {
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET, POST, PATCH, OPTIONS",
    "access-control-allow-headers": "*",
  };
  const course = () => ({
    id: "c",
    provider: "ocw",
    title: "Synthetic Systems",
    course_number: "99.123",
    term: "Fall",
    year: "2026",
    level: null,
    instructors: ["Prof. Ada Example"],
    description: "An invented course.",
    original_url: "https://ocw.mit.edu/courses/x/",
    attribution_text: null,
    last_import: null,
    progress: {
      ...progress,
      assignments_completed: state.assignment.completion_status === "completed" ? 1 : 0,
      syllabus_completed: state.syllabus.completion_status === "completed" ? 1 : 0,
    },
    syllabus: [state.syllabus],
    assignments: [state.assignment],
  });
  await page.route("http://localhost:8000/**", async (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;
    if (method === "OPTIONS") return route.fulfill({ status: 204, headers });
    const body = ["POST", "PATCH"].includes(method) ? request.postDataJSON() : null;
    if (method === "POST") state.posts.push(path);
    if (method === "PATCH") state.patches.push({ path, body });
    let reply = null;
    if (path === "/api/health")
      reply = {
        json: {
          status: "ok",
          app: { name: "Tutor", version: "t", environment: "t" },
          database: { status: "ok" },
          checked_at: new Date().toISOString(),
        },
      };
    else if (path === "/api/ai/status") reply = { json: aiStatus };
    else if (path === "/api/courses") reply = { json: { courses: [course()] } };
    else if (path === "/api/imports") reply = { json: { imports: [] } };
    else if (path === "/api/assignments")
      reply = {
        json: {
          assignments: [{ ...state.assignment, course_title: "Synthetic Systems" }],
        },
      };
    else if (path === "/api/courses/c") {
      if (state.failCourseOnce) {
        state.failCourseOnce = false;
        return route.abort("connectionreset");
      }
      reply = { json: course() };
    } else if (path === "/api/courses/c/resources") reply = { json: { resources } };
    else if (path === "/api/resources/saved/file")
      return route.fulfill({
        status: 200,
        headers: { ...headers, "content-type": "application/pdf" },
        body: PDF,
      });
    else if (/^\/api\/courses\/c\/resources\/[^/]+\/summaries$/.test(path) && method === "GET")
      reply = { json: { summaries: [] } };
    else if (path === "/api/courses/c/resources/saved/summaries" && method === "POST") {
      // The connection drops while the backend is calling the hosted provider.
      await sleep(800);
      reply = {
        status: 503,
        json: {
          error: {
            code: "unavailable",
            message: "Could not connect to the AI provider.",
            details: null,
          },
        },
      };
    } else if (path === "/api/assignments/a" && method === "PATCH") {
      state.assignment = {
        ...state.assignment,
        ...body,
        completed_at: body.completion_status === "completed" ? "2026-12-23T10:00:00+00:00" : null,
      };
      reply = { json: state.assignment };
    } else if (path === "/api/syllabus-items/s1" && method === "PATCH") {
      state.syllabus = { ...state.syllabus, ...body };
      reply = { json: state.syllabus };
    } else if (path === "/api/submissions/limits")
      reply = {
        json: {
          max_file_bytes: 52428800,
          max_file_size_text: "50 MiB",
          max_files_per_submission: 50,
        },
      };
    else if (path === "/api/assignments/a/submissions") reply = { json: { submissions: [] } };
    if (!reply) {
      state.unexpected.push(method + " " + path);
      reply = { status: 404, json: { error: { code: "not_found", message: "x", details: null } } };
    }
    await route.fulfill({ status: reply.status ?? 200, headers, json: reply.json });
  });
  const setOnline = (online) => page.evaluate((v) => window.__setOnline(v), online);
  return { page, state, context, setOnline };
}

async function layout(page, name) {
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    const result = await page.evaluate(() => ({
      width: document.documentElement.scrollWidth,
      clipped: [
        ...document.querySelectorAll(
          "main button, main input, main select, main textarea, main a, [aria-label^='Connection']",
        ),
      ]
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

const indicator = (page) => page.getByRole("status", { name: /^Connection: / });

try {
  const { page: p, state, setOnline } = await fixture();
  await p.setViewportSize({ width: 1100, height: 900 });

  // ---- going offline: the indicator says so, and says what still works
  await p.goto(APP + "/courses/c?section=resources");
  await p.getByText("Lecture 1 Notes").first().waitFor();
  await indicator(p).getByText("Online").waitFor();
  await setOnline(false);
  await indicator(p).getByText("Offline").waitFor();
  await indicator(p)
    .getByText(/Saved courses, files, progress and history still work/)
    .waitFor();

  // ---- downloaded, missing, external and not-downloaded resources are told apart
  const row = (title) => p.locator("li").filter({ hasText: title }).first();
  await row("Lecture 1 Notes").getByText("Saved locally · available offline").waitFor();
  const local = row("Lecture 1 Notes").getByRole("link", { name: "Lecture 1 Notes", exact: true });
  assert.equal(await local.getAttribute("href"), "http://localhost:8000/api/resources/saved/file");
  await row("Lecture 2 Notes")
    .getByText(/Saved copy missing from this computer · needs internet .*unavailable while offline/)
    .waitFor();
  await row("Lecture 1 Video")
    .getByText("External source · needs internet · unavailable while offline")
    .waitFor();
  await row("Problem Set 1 Solutions")
    .getByText("Not downloaded · needs internet · unavailable while offline")
    .waitFor();
  const offlineLabels = await p.getByText("available offline").count();
  assert.equal(offlineLabels, 1, "only the file stored locally is called available offline");
  // The saved file itself is served by the local backend while offline.
  const opened = await p.evaluate(
    async (href) => {
      const response = await fetch(href);
      return { status: response.status, text: await response.text() };
    },
    await local.getAttribute("href"),
  );
  assert.deepEqual(opened, { status: 200, text: PDF });

  // ---- hosted AI is unavailable offline, explained, and nothing is sent
  await p.getByRole("button", { name: "AI summary of Lecture 1 Notes" }).click();
  await p
    .getByText(/AI summaries are unavailable: You are offline\..*needs an internet connection/)
    .waitFor();
  // Generate is also disabled while history loads; wait so this checks the offline gate.
  await p.getByText("No summaries of this resource yet.").waitFor();
  assert.equal(
    await p
      .getByRole("button", { name: /Generate (a new )?summary/ })
      .first()
      .isDisabled(),
    true,
  );
  await p.getByRole("button", { name: "Ask" }).first().click();
  await p.getByText(/Course Q&A is unavailable: You are offline/).waitFor();
  await p.getByLabel(/answered only from this course/).fill("What is a feedback loop?");
  assert.equal(await p.getByRole("button", { name: "Ask", exact: true }).last().isDisabled(), true);
  await layout(p, "offline workspace");

  // ---- remote-only actions are disabled with the reason
  assert.equal(await p.getByRole("button", { name: "Refresh from source" }).isDisabled(), true);
  await p
    .getByText(/Importing or refreshing a course downloads from OpenCourseWare/)
    .first()
    .waitFor();
  await p.getByRole("link", { name: "Course on OCW (needs internet)" }).waitFor();

  // ---- syllabus and assignments are readable, and editable, offline
  await p.getByRole("button", { name: /^Syllabus/ }).click();
  await p.getByRole("checkbox", { name: "Mark Week 1: Feedback done" }).click();
  await p.getByRole("checkbox", { name: "Mark Week 1: Feedback done", checked: true }).waitFor();
  await p.getByRole("button", { name: /^Assignments/ }).click();
  await p.getByText("Problem set 1").first().waitFor();
  await p.getByLabel("Status for Problem set 1").selectOption("completed");
  await p.getByText("Saved: Not set (UTC)").waitFor();
  await p.locator('input[type="datetime-local"]').first().fill("2027-01-15T17:00");
  await p.getByRole("button", { name: "Save / retry" }).click();
  await p.getByText(/^Saved: (?!Not set)/).waitFor();
  assert.equal(state.assignment.completion_status, "completed");
  assert.equal(state.assignment.personal_deadline, "2027-01-15T17:00:00.000Z");
  assert.equal(state.syllabus.completion_status, "completed");
  const editsOffline = state.patches.length;
  assert.equal(editsOffline, 3, "one request per edit");

  // ---- the evaluation panel is gated too
  await p.getByRole("button", { name: "Submissions and evaluation" }).click();
  await p.getByText("Submit your work").waitFor();

  // ---- reload and navigate while still offline: everything comes from the local backend
  await p.reload();
  await indicator(p).getByText("Offline").waitFor();
  await p.getByText("Problem set 1").first().waitFor();
  assert.equal(await p.getByLabel("Status for Problem set 1").inputValue(), "completed");
  await p.getByText(/^Saved: (?!Not set)/).waitFor();
  for (const [path, text] of [
    ["/", "Synthetic Systems"],
    ["/courses", "Synthetic Systems"],
    ["/assignments", "Problem set 1"],
    ["/progress", "Assignments done"],
  ]) {
    await p.goto(APP + path);
    await p.getByText(text).first().waitFor();
    await indicator(p).getByText("Offline").waitFor();
  }
  await p.goto(APP + "/courses/import");
  await p.getByText(/Importing or refreshing a course downloads from OpenCourseWare/).waitFor();
  await p.locator("#ocw-query").fill("18.01");
  assert.equal(await p.getByRole("button", { name: "Search" }).isDisabled(), true);

  // ---- a failed request during ordinary browsing is reported and recoverable
  state.failCourseOnce = true;
  await p.goto(APP + "/courses/c?section=overview");
  await p.getByRole("button", { name: "Retry loading course" }).click();
  await p.getByRole("heading", { name: "Synthetic Systems" }).waitFor();

  // ---- reconnecting: AI comes back, local edits stay, nothing is replayed
  await setOnline(true);
  await indicator(p).getByText("Online").waitFor();
  assert.equal(await p.getByRole("button", { name: "Refresh from source" }).isDisabled(), false);
  await p.getByRole("button", { name: /^Resources/ }).click();
  await p.getByRole("button", { name: "AI summary of Lecture 1 Notes" }).click();
  const generate = p.getByRole("button", { name: /Generate (a new )?summary/ }).first();
  // Generate stays disabled until saved history has loaded, so wait for that first.
  await p.getByText("No summaries of this resource yet.").waitFor();
  await generate.and(p.locator("button:enabled")).waitFor();
  assert.equal(await generate.isDisabled(), false, "AI is available again online");
  assert.equal(await p.getByText(/You are offline/).count(), 0);
  await p.getByRole("button", { name: /^Assignments/ }).click();
  assert.equal(await p.getByLabel("Status for Problem set 1").inputValue(), "completed");
  await sleep(500);
  assert.equal(state.patches.length, editsOffline, "reconnecting replays nothing");
  assert.deepEqual(state.posts, [], "nothing was sent to an AI or import endpoint");

  // ---- the connection drops during an AI request: a clear failure, not a hang
  await p.getByRole("button", { name: /^Resources/ }).click();
  await p.getByRole("button", { name: "AI summary of Lecture 1 Notes" }).click();
  await p
    .getByRole("button", { name: /Generate (a new )?summary/ })
    .first()
    .click();
  await setOnline(false);
  await p.getByText(/could not be reached\. Check your internet connection/).waitFor();
  await p.getByText(/AI summaries are unavailable: You are offline/).waitFor();
  assert.equal(state.posts.length, 1, "one request, not retried automatically");

  // ---- reconnecting with the panel still open: AI comes back without a reload
  await p.evaluate(() => (window.__sameDocument = true));
  assert.equal(await generate.isDisabled(), true, "AI is unavailable offline");
  await setOnline(true);
  await generate.and(p.locator("button:enabled")).waitFor();
  assert.equal(await p.getByText(/You are offline/).count(), 0);
  assert.equal(await p.evaluate(() => window.__sameDocument), true, "no page reload");
  assert.equal(state.posts.length, 1, "reconnecting does not resend the request");

  assert.deepEqual(state.unexpected, []);
  assert.deepEqual(state.external, [], "no request left this computer");
  await p.close();
  console.log("offline study PASS");
} finally {
  await browser.close();
}
