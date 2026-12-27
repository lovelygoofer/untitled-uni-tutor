import assert from "node:assert/strict";
import { chromium } from "playwright";

const browser = await chromium.launch();
const widths = [360, 390, 768, 1024, 1440];
const long = "integration-" + "x".repeat(115) + ".txt";
const progress = {
  syllabus_total: 2,
  syllabus_completed: 1,
  assignments_total: 1,
  assignments_completed: 0,
  resources_total: 1,
  resources_downloaded: 0,
};
const course = {
  id: "c",
  title: "Course " + long,
  course_number: "18.01",
  instructors: [],
  progress,
  original_url: "https://example.com",
};
const assignment = {
  id: "a",
  course_id: "c",
  title: long,
  kind: "other",
  source: "user",
  instructions: long,
  completion_status: "not_started",
  personal_deadline: "2099-01-01T12:00:00Z",
};
const edition = {
  ...course,
  provider: "ocw",
  provider_course_uid: "edition",
  source_url: "https://ocw.mit.edu/courses/" + long,
  resource_types: ["notes"],
  download_available: true,
};
const resource = {
  id: "r",
  title: long,
  category: "lecture_notes",
  original_url: "https://example.com/" + long,
  external_urls: {},
  proposed_action: "download",
  download_status: "available",
  rights_class: "open_license",
};
const run = {
  id: "run",
  course_id: "c",
  source_url: edition.source_url,
  status: "awaiting_selection",
  report: {},
  progress: {},
};
async function fixture(queueRuns = []) {
  const page = await browser.newPage();
  let mode = "ready";
  let saved = { ...assignment };
  let selected = null;
  await page.route("http://localhost:8000/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const headers = {
      "access-control-allow-origin": "*",
      "access-control-allow-methods": "GET, POST, PATCH, OPTIONS",
      "access-control-allow-headers": "*",
    };
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });
    if (mode === "error" && ["/api/courses", "/api/assignments"].includes(path)) {
      return route.fulfill({ status: 500, json: { detail: "Fixture failure" }, headers });
    }
    if (mode === "loading") await new Promise((resolve) => setTimeout(resolve, 1000));
    let data;
    if (path === "/api/courses") data = { courses: mode === "empty" ? [] : [course] };
    else if (path === "/api/assignments") data = { assignments: mode === "empty" ? [] : [saved] };
    else if (path === "/api/assignments/a" && request.method() === "PATCH") {
      saved = { ...saved, ...request.postDataJSON() };
      data = saved;
    } else if (path === "/api/providers/ocw/search") data = { candidates: [edition] };
    else if (path === "/api/imports" && request.method() === "POST") data = run;
    else if (path === "/api/imports") data = { imports: queueRuns };
    else if (/^\/api\/imports\/[^/]+\/(move|cancel)$/.test(path)) {
      const [, , , id, action] = path.split("/");
      const target = queueRuns.find((r) => r.id === id);
      if (action === "cancel")
        target.status = target.status === "queued" ? "cancelled" : "cancelling";
      else {
        const direction = new URL(request.url()).searchParams.get("direction");
        const queued = queueRuns
          .filter((r) => r.status === "queued")
          .sort((a, b) => a.progress.queue_order - b.progress.queue_order);
        const index = queued.indexOf(target);
        const neighbor = queued[index + (direction === "up" ? -1 : 1)];
        [target.progress.queue_order, neighbor.progress.queue_order] = [
          neighbor.progress.queue_order,
          target.progress.queue_order,
        ];
      }
      data = target;
    } else if (path === "/api/imports/run/inventory") data = { run, course, resources: [resource] };
    else if (path === "/api/imports/run/selection") {
      selected = request.postDataJSON().resource_ids;
      data = {
        ...run,
        status: "downloading",
        progress: { phase: "downloading", done: 1, total: 2 },
      };
    } else if (path === "/api/imports/run") {
      data = selected
        ? { ...run, status: "downloading", progress: { phase: "downloading", done: 1, total: 2 } }
        : run;
    } else if (path === "/api/health") {
      data = {
        status: "ok",
        app: { name: "Tutor", version: "test", environment: "test" },
        database: { status: "ok" },
        checked_at: new Date().toISOString(),
      };
    } else if (path === "/api/ai/status") {
      if (mode === "error")
        return route.fulfill({ status: 500, json: { detail: "Fixture failure" }, headers });
      const task = { provider: "p", model: long, external: true, ready: false };
      data = {
        ready: false,
        allow_external: false,
        tasks: { course_qa: { ...task, problem: "consent_required" } },
      };
    } else throw new Error("Unexpected fixture API: " + path);
    await route.fulfill({ json: data, headers });
  });
  return { page, mode: (value) => (mode = value), saved: () => saved, selected: () => selected };
}

async function tabTo(page, target) {
  await target.waitFor();
  for (let i = 0; i < 100; i++) {
    await page.keyboard.press("Tab");
    if (await target.evaluate((el) => el === document.activeElement)) {
      const visible = await target.evaluate((el) => {
        const style = getComputedStyle(el);
        return (
          (style.outlineStyle !== "none" && parseFloat(style.outlineWidth) > 0) ||
          style.boxShadow !== "none"
        );
      });
      assert.ok(visible, "Missing visible focus: " + (await target.evaluate((el) => el.outerHTML)));
      return;
    }
  }
  throw new Error("Not keyboard reachable: " + target);
}

async function layout(page, name) {
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    const result = await page.evaluate(() => ({
      width: document.documentElement.scrollWidth,
      clipped: [
        ...document.querySelectorAll(
          "main button, main input, main select, main textarea, main summary",
        ),
      ]
        .filter(
          (el) =>
            el.getClientRects().length &&
            (el.getBoundingClientRect().right > innerWidth + 1 ||
              el.getBoundingClientRect().left < -1),
        )
        .map((el) => el.outerHTML.slice(0, 180)),
    }));
    assert.ok(result.width <= width, name + " overflow " + width + ": " + result.width);
    assert.deepEqual(result.clipped, [], name + " clipped controls " + width);
    console.log(name, width, "PASS");
  }
  await page.setViewportSize({ width: 360, height: 900 });
}

try {
  const importer = await fixture();
  const p = importer.page;
  await p.goto("http://localhost:3000/courses/import");
  const query = p.getByRole("textbox", { name: /Course number/ });
  await tabTo(p, query);
  await p.keyboard.type("18.01");
  await p.keyboard.press("Enter");
  const choose = p.getByRole("button", { name: "Choose this edition" });
  await choose.waitFor();
  await layout(p, "import search");
  await tabTo(p, choose);
  await p.keyboard.press("Enter");
  const confirm = p.getByRole("button", { name: "Confirm and read course" });
  await confirm.waitFor();
  await layout(p, "import confirmation");
  await tabTo(p, confirm);
  await p.keyboard.press("Enter");
  const checkbox = p.getByRole("checkbox", { name: "Download " + long });
  await checkbox.waitFor();
  await layout(p, "import inventory");
  await tabTo(p, checkbox);
  if (!(await checkbox.isChecked())) await p.keyboard.press("Space");
  const download = p.getByRole("button", { name: "Download 1 file" });
  await tabTo(p, download);
  await p.keyboard.press("Enter");
  const bar = p.getByRole("progressbar", { name: "Import progress: Downloading files" });
  await bar.waitFor();
  assert.equal(await bar.getAttribute("aria-valuenow"), "50");
  assert.deepEqual(importer.selected(), ["r"]);
  await layout(p, "import progress");
  await p.close();

  const board = await fixture();
  const a = board.page;
  await a.goto("http://localhost:3000/assignments");
  const instructions = a.getByText("Assignment instructions", { exact: true });
  await instructions.waitFor();
  await tabTo(a, instructions);
  await a.keyboard.press("Enter");
  await layout(a, "assignment board");
  const deadline = a.getByLabel("Personal deadline (UTC; blank clears)");
  await tabTo(a, deadline);
  const status = a.getByLabel("Completion status", { exact: true }).last();
  await tabTo(a, status);
  await a.keyboard.press("ArrowDown");
  const save = a.getByRole("button", { name: "Save changes" });
  await tabTo(a, save);
  await a.keyboard.press("Enter");
  await a.getByText("Saved and refreshed from the backend.").waitFor();
  assert.equal(board.saved().completion_status, "in_progress");
  await a.close();

  for (const path of ["/", "/progress"]) {
    const dashboard = await fixture();
    const d = dashboard.page;
    dashboard.mode("loading");
    await d.goto("http://localhost:3000" + path);
    await d.getByRole("status").filter({ hasText: "Loading deadlines" }).waitFor();
    const link = d.getByRole("link", { name: long, exact: true });
    await link.waitFor();
    await layout(d, "dashboard " + path);
    await tabTo(d, link);
    assert.match(await link.getAttribute("href"), /assignment=a/);
    dashboard.mode("empty");
    await d.reload();
    await d.getByText("Nothing scheduled").waitFor();
    await d.getByText("No progress yet").waitFor();
    dashboard.mode("error");
    await d.reload();
    const retry = d.getByRole("button", { name: "Retry deadlines" });
    await retry.waitFor();
    await d.getByRole("alert").first().waitFor();
    dashboard.mode("ready");
    await tabTo(d, retry);
    await d.keyboard.press("Enter");
    await link.waitFor();
    const retryProgress = d.getByRole("button", { name: "Retry progress" });
    await tabTo(d, retryProgress);
    await d.keyboard.press("Enter");
    await d.getByText("1 of 2", { exact: true }).waitFor();
    await d.close();
  }

  // Settings shows how AI is configured, and Resources leads into each course.
  const settings = await fixture();
  const s = settings.page;
  settings.mode("error");
  await s.goto("http://localhost:3000/settings");
  await s.getByText(/AI configuration could not be read/).waitFor();
  settings.mode("ready");
  await tabTo(s, s.getByRole("button", { name: "Retry", exact: true }));
  await s.keyboard.press("Enter");
  await s.getByText("Not ready").waitFor();
  await s.getByText(/external AI provider, which is not allowed yet/).waitFor();
  await layout(s, "settings");
  settings.mode("error");
  await s.goto("http://localhost:3000/resources");
  const retryCourses = s.getByRole("button", { name: "Retry loading courses" });
  await retryCourses.waitFor();
  settings.mode("ready");
  await tabTo(s, retryCourses);
  await s.keyboard.press("Enter");
  const all = s.getByRole("link", { name: "All resources of Course " + long });
  await all.waitFor();
  assert.equal(await all.getAttribute("href"), "/courses/c?section=resources");
  await layout(s, "resources");
  settings.mode("empty");
  await s.reload();
  await s.getByText("No course materials yet").waitFor();
  await s.close();

  // Download manager: server ordering, cancel/remove, and persistence on navigation.
  const queueRuns = [
    {
      ...run,
      id: "active",
      status: "downloading",
      progress: {
        title: "Active course",
        phase: "downloading",
        total: 3,
        done: 1,
        downloaded: 1,
        eta_seconds: 40,
      },
    },
    {
      ...run,
      id: "q1",
      status: "queued",
      progress: { title: "First waiting", queue_order: 1, queue_phase: "download" },
    },
    {
      ...run,
      id: "q2",
      status: "queued",
      progress: { title: "Second waiting", queue_order: 2, queue_phase: "metadata" },
    },
  ];
  const downloads = await fixture(queueRuns);
  const q = downloads.page;
  await q.goto("http://localhost:3000/courses");
  await q.getByText("About 40 seconds of download work remaining", { exact: false }).waitFor();
  const secondWaiting = q.getByRole("listitem").filter({ hasText: "Second waiting" });
  await secondWaiting.getByRole("button", { name: "Move up" }).click();
  await q.getByRole("link", { name: "1. Second waiting" }).waitFor();
  await q.reload();
  await q.getByRole("link", { name: "1. Second waiting" }).waitFor();
  await secondWaiting.getByRole("button", { name: "Remove" }).click();
  await q.getByRole("link", { name: "1. First waiting" }).waitFor();
  await q
    .getByRole("listitem")
    .filter({ hasText: "Active course" })
    .getByRole("button", { name: "Cancel" })
    .click();
  await q.getByText("Cancelling", { exact: true }).waitFor();
  assert.equal(queueRuns.find((r) => r.id === "q2").status, "cancelled");
  await q.close();
} finally {
  await browser.close();
}
