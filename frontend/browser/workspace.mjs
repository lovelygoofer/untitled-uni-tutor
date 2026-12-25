// Browser regression for keyboard use and layout of the course workspace and its
// submissions (#48): every step is done with the keyboard, focus stays visible and is
// not lost while saving, and long names fit at five widths. The backend is a
// deterministic, stateful fixture.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const APP = "http://localhost:3000";
const widths = [360, 390, 768, 1024, 1440];
const long = "integration-" + "x".repeat(115) + ".txt";
const file = (id, name, extra = {}) => ({
  id,
  sequence: 1,
  original_filename: name,
  size_bytes: 12,
  detected_kind: "text",
  extraction_status: "succeeded",
  extraction_id: "x-" + id,
  created_at: "2026-12-24T00:00:00Z",
  ...extra,
});
const attempt = (id, n, status, files) => ({
  id,
  assignment_id: "a",
  attempt_number: n,
  status,
  notes: null,
  submitted_at: status === "draft" ? null : "2026-12-24T00:00:00Z",
  created_at: "2026-12-24T00:00:00Z",
  files,
});
const page_ = (i) => ({
  id: "s" + i,
  parent_id: i ? "s" + (i - 1) : null,
  title: i === 6 ? long : "Level " + i,
  item_type: "page",
  description: null,
  body_text: long,
  source_url: "https://ocw.mit.edu/courses/x/",
  personal_scheduled_date: null,
  completion_status: "not_started",
  removed_upstream: false,
});
const resource = {
  id: "r",
  title: long,
  kind: "file",
  category: "lecture_notes",
  original_url: "https://ocw.mit.edu/courses/x/resources/" + long,
  external_urls: {},
  download_status: "downloaded",
  state: "saved",
  file_id: "f",
  local_file: true,
  rights_class: "open_license",
  license_name: "CC BY-NC-SA",
  syllabus_item_id: "s6",
  removed_upstream: false,
};

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  const unexpected = [];
  const state = {
    reads: 0,
    assignment: {
      id: "a",
      course_id: "c",
      title: long,
      kind: "problem_set",
      source: "user",
      instructions: long,
      original_deadline: null,
      personal_deadline: null,
      completion_status: "not_started",
      needs_review: false,
      problem_resource_id: "r",
      solution_resource_id: null,
    },
    syllabus: [0, 1, 2, 3, 4, 5, 6].map(page_),
    submissions: [
      attempt("two", 2, "draft", [file("draft", long)]),
      attempt("one", 1, "submitted", [file("sent", long)]),
    ],
  };
  await page.route("http://localhost:8000/**", async (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;
    const headers = {
      "access-control-allow-origin": "*",
      "access-control-allow-methods": "*",
      "access-control-allow-headers": "*",
    };
    if (method === "OPTIONS") return route.fulfill({ status: 204, headers });
    // Slow enough for a save to be seen in progress.
    if (method !== "GET") await new Promise((resolve) => setTimeout(resolve, 150));
    const draft = () => state.submissions.find((s) => s.status === "draft");
    if (path === "/api/assignments/a/submissions") {
      state.reads += 1;
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    let json = null;
    if (method === "PATCH" && path === "/api/assignments/a")
      json = state.assignment = { ...state.assignment, ...request.postDataJSON() };
    else if (method === "PATCH" && path.startsWith("/api/syllabus-items/")) {
      const id = path.split("/").at(-1);
      state.syllabus = state.syllabus.map((s) =>
        s.id === id ? { ...s, ...request.postDataJSON() } : s,
      );
      json = state.syllabus.find((s) => s.id === id);
    } else if (method === "POST" && path === "/api/submissions/two/files") {
      json = file("new", request.postDataJSON().filename);
      draft().files = [...draft().files, json];
    } else if (method === "POST" && path === "/api/submissions/two/text") {
      json = file("typed", "answer.md");
      draft().files = [...draft().files, json];
    } else if (method === "POST" && path === "/api/submissions/two/submit") {
      json = Object.assign(draft(), {
        status: "submitted",
        submitted_at: "2026-12-24T01:00:00Z",
      });
      state.assignment = { ...state.assignment, completion_status: "completed" };
    } else if (method === "GET")
      json = {
        "/api/health": {
          status: "ok",
          app: { name: "Tutor", version: "t", environment: "t" },
          database: { status: "ok" },
          checked_at: "2026-12-24T00:00:00Z",
        },
        "/api/ai/status": { ready: false, allow_external: false, tasks: {} },
        "/api/courses/c": {
          id: "c",
          provider: "ocw",
          title: "Course " + long,
          course_number: "99.123",
          term: "Fall",
          year: "2025",
          instructors: ["Prof. " + long],
          description: null,
          original_url: "https://ocw.mit.edu/courses/x/",
          attribution_text: long,
          last_import: null,
          progress: {
            syllabus_total: 7,
            syllabus_completed: 0,
            assignments_total: 1,
            assignments_completed: 0,
            resources_total: 1,
            resources_downloaded: 1,
          },
          syllabus: state.syllabus,
          assignments: [state.assignment],
        },
        "/api/courses/c/resources": { resources: [resource] },
        "/api/assignments/a/submissions": { submissions: state.submissions },
        "/api/submissions/limits": {
          max_file_bytes: 52428800,
          max_file_size_text: "50 MiB",
          max_files_per_submission: 50,
        },
        "/api/assignments/a/accepted-evaluation": { evaluation: null },
        "/api/submissions/one/evaluations": { evaluations: [] },
        "/api/submissions/two/evaluations": { evaluations: [] },
      }[path];
    if (!json) {
      unexpected.push(method + " " + path);
      return route.fulfill({ status: 404, headers, json: { error: { code: "x", message: "x" } } });
    }
    return route.fulfill({ headers, json });
  });

  /** What has focus and whether the page itself has it, for failure messages. */
  const active = () =>
    page.evaluate(
      () => `active: ${document.activeElement?.outerHTML.slice(0, 200)}; ${document.hasFocus()}`,
    );
  const focused = (target) => target.evaluate((el) => el === document.activeElement);
  /** Tab until the target has focus; `shown` is the element that must draw the outline. */
  async function tabTo(target, shown = target) {
    await target.waitFor({ state: "attached" });
    for (let i = 0; i < 120; i++) {
      if (await focused(target)) {
        const outline = await shown.evaluate((el) => {
          const style = getComputedStyle(el);
          return style.outlineStyle !== "none" && parseFloat(style.outlineWidth) > 0;
        });
        assert.ok(outline, "No visible focus: " + (await shown.evaluate((el) => el.outerHTML)));
        return;
      }
      await page.keyboard.press("Tab");
    }
    throw new Error("Not keyboard reachable: " + target);
  }
  async function keepsFocus(target, name) {
    await page
      .waitForFunction(() => document.activeElement !== document.body, null, {
        timeout: 5000,
      })
      .catch(() => assert.fail(name + ": focus was lost after saving"));
    assert.ok(await focused(target), name + ": focus moved elsewhere after saving");
  }
  async function layout(name) {
    for (const width of widths) {
      await page.setViewportSize({ width, height: 900 });
      const found = await page.evaluate(() => ({
        width: document.documentElement.scrollWidth,
        outside: [...document.querySelectorAll("main button, main input, main select, main a")]
          .filter((el) => el.getClientRects().length && !el.closest(".sr-only, pre"))
          .filter((el) => !el.classList.contains("sr-only"))
          .filter((el) => {
            const box = el.getBoundingClientRect();
            return box.right > innerWidth + 1 || box.left < -1;
          })
          .map((el) => el.outerHTML.slice(0, 160)),
      }));
      assert.ok(found.width <= width, `${name} overflows at ${width}: ${found.width}`);
      assert.deepEqual(found.outside, [], `${name} has controls outside the page at ${width}`);
    }
    await page.setViewportSize({ width: 1100, height: 900 });
    console.log(name, "layout PASS");
  }
  const nav = page.getByRole("navigation", { name: "Course sections" });
  const section = (name) => nav.getByRole("button", { name });

  // ---- sections: ordinary buttons, one Tab stop each, kept in the URL
  await page.goto(APP + "/courses/c");
  await tabTo(section(/^Overview/));
  await page.keyboard.press("Tab");
  assert.ok(await focused(section(/^Syllabus/)), "Tab moves to the next section button");
  await page.keyboard.press("Enter");
  await page.getByRole("heading", { name: "Course pages and your progress" }).waitFor();
  assert.equal(await section(/^Syllabus/).getAttribute("aria-current"), "page");
  assert.match(page.url(), /section=syllabus/);

  // ---- syllabus: deeply nested rows, and marking a page done keeps focus
  const row = page.getByRole("button", { name: new RegExp("^" + long) });
  await tabTo(row);
  await page.keyboard.press("Enter");
  assert.equal(await row.getAttribute("aria-expanded"), "true");
  await layout("nested syllabus row");
  const done = page.getByRole("checkbox", { name: `Mark ${long} done` });
  await page.keyboard.press("Shift+Tab");
  assert.ok(await focused(done));
  await page.keyboard.press("Space");
  await page
    .waitForFunction(() => document.activeElement?.checked === true, null, {
      timeout: 5000,
    })
    .catch(async () =>
      assert.fail("syllabus checkbox: focus was lost after saving; " + (await active())),
    );
  await keepsFocus(done, "syllabus checkbox");
  for (const name of ["Lectures", "Resources", "Ask", "Overview"]) {
    await section(new RegExp("^" + name)).click();
    await layout(name);
  }

  // ---- assignments: the status list can be stepped through with the arrow keys
  await tabTo(section(/^Assignments/));
  await page.keyboard.press("Enter");
  const status = page.getByLabel("Status for " + long);
  await tabTo(status);
  for (const value of ["in_progress", "completed"]) {
    await page.keyboard.press("ArrowDown");
    await page
      .waitForFunction(
        ([el, v]) => el.value === v && !el.disabled,
        [await status.elementHandle(), value],
        { timeout: 5000 },
      )
      .catch(() => assert.fail("status list: arrow key did not reach " + value));
    await keepsFocus(status, "status list");
  }

  // ---- submissions: long names in draft and submitted rows, then a whole attempt
  const toggle = page.getByRole("button", { name: "Submissions and evaluation" });
  await tabTo(toggle);
  await page.keyboard.press("Enter");
  await page.getByText("Attempt 2 (draft)").waitFor();
  assert.equal((await page.getByText(long, { exact: true }).count()) >= 3, true);
  await layout("submissions");
  const upload = page.locator('input[type="file"]');
  await tabTo(upload, page.locator("label").filter({ has: upload }));
  const chooser = page.waitForEvent("filechooser", { timeout: 5000 });
  await page.keyboard.press("Space");
  await (
    await chooser
  ).setFiles({ name: "work.txt", mimeType: "text/plain", buffer: Buffer.from("x") });
  await page.getByText("work.txt", { exact: true }).waitFor();
  await keepsFocus(upload, "file upload");
  const answer = page.getByLabel(/Or type your answer/);
  await tabTo(answer);
  await page.keyboard.type("x = 1");
  // Waiting for text extraction reloads the list every 1.5 s; typing goes on regardless.
  state.submissions[0].files[0].extraction_status = "pending";
  await page.getByRole("button", { name: "Refresh submissions and extraction" }).click();
  await page.getByText(/reading text/).waitFor();
  await answer.focus();
  const typing = "a longer answer typed while text is being read ".repeat(2);
  await page.keyboard.press("End");
  await page.keyboard.type(typing, { delay: 35 });
  assert.equal(await answer.inputValue(), "x = 1" + typing);
  assert.ok(state.reads > 3, "the list was reloaded while typing");
  state.submissions[0].files[0].extraction_status = "succeeded";
  await page.getByText(/reading text/).waitFor({ state: "detached" });
  await tabTo(page.getByRole("button", { name: "Add typed answer" }));
  await page.keyboard.press("Enter");
  await page.getByText("answer.md", { exact: true }).waitFor();
  const messages = page.getByRole("status");
  await messages.filter({ hasText: "Answer added" }).waitFor();
  await tabTo(page.getByRole("button", { name: "Submit attempt 2" }));
  await page.keyboard.press("Enter");
  await messages.filter({ hasText: "Attempt 2 submitted" }).waitFor();
  // The button is gone, so focus goes to the panel rather than back to the page's start.
  await keepsFocus(page.getByRole("group", { name: "Submissions" }), "submit");

  assert.deepEqual(unexpected, []);
  console.log("workspace keyboard PASS");
} finally {
  await browser.close();
}
