// Browser regression for resources the source no longer lists (#60): they are separated
// from current material and not counted, saved copies still open, and they cannot be
// chosen for download. The backend is a deterministic fixture.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const APP = "http://localhost:3000";
const widths = [360, 390, 768, 1024, 1440];
const resource = (id, title, extra = {}) => ({
  id,
  title,
  kind: "file",
  category: "lecture_notes",
  learning_resource_types: ["Lecture Notes"],
  original_url: `https://ocw.mit.edu/courses/x/resources/${id}/`,
  source_file_url: null,
  external_urls: {},
  expected_size_bytes: null,
  expected_mime_type: "application/pdf",
  size_bytes: null,
  download_status: "downloaded",
  download_error: null,
  state: "saved",
  rights_class: "open_license",
  rights_source: null,
  license_name: "CC BY-NC-SA",
  license_url: null,
  attribution_text: null,
  file_id: "f-" + id,
  local_file: true,
  syllabus_item_id: "s1",
  assignment_id: null,
  removed_upstream: false,
  metadata_fetched: true,
  proposed_action: "downloaded",
  proposal_reason: null,
  ...extra,
});
const link = { download_status: "link_only", state: "link_only", file_id: null, local_file: false };
const resources = [
  resource("l1", "Lecture 1"),
  resource("l19", "Lecture 19", { removed_upstream: true }),
  resource("l2", "Lecture 2", {
    download_status: "skipped",
    state: "not_selected",
    file_id: null,
    local_file: false,
    proposed_action: "download",
  }),
  resource("r1", "Old Reading", {
    ...link,
    category: "reading",
    removed_upstream: true,
    proposed_action: "link",
    proposal_reason: "No longer listed by the source; kept for reference.",
  }),
];
const run = (status, report) => ({
  id: "run",
  course_id: "c",
  provider_course_uid: "u",
  source_url: "https://ocw.mit.edu/courses/x/",
  mode: "web",
  kind: "refresh",
  status,
  progress: {},
  report,
  error: null,
  started_at: "2026-12-24T00:00:00Z",
  finished_at: null,
});
const course = {
  id: "c",
  provider: "ocw",
  title: "Synthetic Systems",
  course_number: "99.123",
  term: "Fall",
  year: "2025",
  level: null,
  instructors: [],
  description: null,
  original_url: "https://ocw.mit.edu/courses/x/",
  attribution_text: null,
  last_import: null,
  progress: {
    syllabus_total: 1,
    syllabus_completed: 0,
    assignments_total: 0,
    assignments_completed: 0,
    resources_total: 2,
    resources_downloaded: 1,
    resources_removed: 2,
  },
  syllabus: [
    {
      id: "s1",
      parent_id: null,
      title: "Lecture Notes",
      item_type: "page",
      description: null,
      body_text: null,
      sequence_number: 1,
      source_url: null,
      original_deadline: null,
      personal_scheduled_date: null,
      completion_status: "not_started",
      removed_upstream: false,
    },
  ],
  assignments: [],
};

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  const unexpected = [];
  let current = run("awaiting_selection", {});
  await page.route("http://localhost:8000/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const headers = { "access-control-allow-origin": "*", "access-control-allow-headers": "*" };
    if (route.request().method() === "OPTIONS") return route.fulfill({ status: 204, headers });
    const json = {
      "/api/health": {
        status: "ok",
        app: { name: "Tutor", version: "t", environment: "t" },
        database: { status: "ok" },
        checked_at: "2026-12-24T00:00:00Z",
      },
      "/api/ai/status": { ready: false, allow_external: false, tasks: {} },
      "/api/courses": { courses: [course] },
      "/api/courses/c": course,
      "/api/courses/c/resources": { resources },
      "/api/imports": { imports: [] },
      "/api/imports/run": current,
      "/api/imports/run/inventory": { run: current, course, resources },
    }[path];
    if (!json) {
      unexpected.push(path);
      return route.fulfill({ status: 404, headers, json: { error: { code: "x" } } });
    }
    return route.fulfill({ headers, json });
  });
  const section = (title) =>
    page.locator("section").filter({ has: page.getByRole("heading", { name: title }) });
  const titles = async (title) => {
    await section(title).waitFor();
    return section(title)
      .locator("li")
      .evaluateAll((items) =>
        // The title comes first, then " · " and where it can be opened.
        items.map((li) => li.textContent.split(" · ")[0].replace(" (source page)", "").trim()),
      );
  };

  // ---- workspace: current and removed are apart, and only current ones are counted
  await page.goto(APP + "/courses/c?section=resources");
  await section("No longer at the source (2)").waitFor();
  assert.deepEqual(await titles("Lecture notes (2)"), ["Lecture 1", "Lecture 2"]);
  assert.deepEqual(await titles("No longer at the source (2)"), ["Lecture 19", "Old Reading"]);
  const old = section("No longer at the source (2)")
    .locator("li")
    .filter({ hasText: "Lecture 19" });
  await old.getByText("removed from source").waitFor();
  await old.getByText("Saved locally · available offline").waitFor();
  assert.equal(
    await old.getByRole("link", { name: "Lecture 19", exact: true }).getAttribute("href"),
    "http://localhost:8000/api/resources/l19/file",
  );
  assert.equal(await section("Lecture notes (2)").getByText("removed from source").count(), 0);
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth);
    assert.ok(overflow <= width, `overflow at ${width}: ${overflow}`);
  }
  await page.setViewportSize({ width: 1100, height: 900 });

  const nav = page.getByRole("navigation", { name: "Course sections" });
  await nav.getByRole("button", { name: /^Lectures ?2$/ }).click();
  assert.deepEqual(await titles("No longer at the source (1)"), ["Lecture 19"]);
  await nav.getByRole("button", { name: /^Readings ?0$/ }).click();
  await page.getByText("No readings in this course.").waitFor();
  assert.deepEqual(await titles("No longer at the source (1)"), ["Old Reading"]);
  await nav.getByRole("button", { name: /^Overview/ }).click();
  await page.getByText("2 kept in Resources").waitFor();
  await nav.getByRole("button", { name: /^Syllabus/ }).click();
  await page.getByRole("button", { name: /^Lecture Notes ?2 resources$/ }).click();
  assert.equal(await page.getByText("removed from source").count(), 2);

  // ---- import inventory: removed resources are mentioned but cannot be chosen
  await page.goto(APP + "/courses/import?run=run");
  await page.getByText(/^2 resources found: 1 can be downloaded, 0/).waitFor();
  await page.getByText(/2 from an earlier import are no longer at the source/).waitFor();
  assert.equal(await page.getByRole("checkbox", { name: /Download (Lecture 19|Old)/ }).count(), 0);

  // ---- report: counted apart
  current = run("completed", { downloads: { already_downloaded: 1, removed_upstream: 2 } });
  await page.goto(APP + "/courses/import?run=run");
  await page.getByText("No longer at the source (kept)").waitFor();

  assert.deepEqual(unexpected, []);
  console.log("removed resources PASS");
} finally {
  await browser.close();
}
