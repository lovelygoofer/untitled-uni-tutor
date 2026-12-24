// Browser regression for #80: the Syllabus tab shows the source syllabus (headings,
// lists, tables, in source order, with a link to the original), course pages and
// progress stay separate, a missing syllabus is explained rather than replaced, and
// course specifications live in an Overview disclosure. Synthetic fixture data only.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const APP = "http://localhost:3000";
const widths = [360, 390, 768, 1024, 1440];
const COURSE_URL = "https://ocw.mit.edu/courses/99-123-synthetic-systems-fall-2025/";
const blocks = [
  { kind: "heading", level: 3, text: "Meeting Times" },
  { kind: "paragraph", text: "Lectures: two sessions a week." },
  { kind: "heading", level: 4, text: "Prerequisites" },
  { kind: "list_item", text: "Invented Algebra: comfort with symbols." },
  { kind: "list_item", text: "Patience." },
  { kind: "heading", level: 3, text: "Grading" },
  { kind: "table_row", cells: ["Activity", "Share"], header: true },
  { kind: "table_row", cells: ["Problem sets", "60%"], header: false },
  { kind: "table_row", cells: ["Final project", "40%"], header: false },
  { kind: "paragraph", text: "<img src=x onerror=alert(1)> stays text" },
];
const pages = [
  ["s1", "Syllabus"],
  ["s2", "Unit 1: Foundations"],
  ["s3", "Calendar"],
].map(([id, title], i) => ({
  id,
  parent_id: null,
  title,
  item_type: i ? "section" : "syllabus",
  description: null,
  body_text: null,
  sequence_number: i + 1,
  source_url: COURSE_URL + "pages/" + id + "/",
  original_deadline: null,
  personal_scheduled_date: i === 0 ? "2026-01-15" : null,
  completion_status: i === 0 ? "completed" : "not_started",
  removed_upstream: false,
}));
const specifications = {
  course_number: "99.123",
  extra_course_numbers: ["99.923"],
  term: "Fall",
  year: "2025",
  level: "Undergraduate",
  instructors: ["Prof. Ada Example"],
  departments: ["99"],
  topics: ["Engineering › Synthetic Systems"],
  learning_resource_types: ["Lecture Notes", "Exams"],
  license_url: "https://creativecommons.org/licenses/by-nc-sa/4.0/",
  original_url: COURSE_URL,
};
const variants = {
  structured: {
    status: "available",
    reason: null,
    item_id: "s1",
    title: "Syllabus",
    source_url: COURSE_URL + "pages/syllabus/",
    blocks,
    text: "flattened",
  },
  legacy: {
    status: "available",
    reason: null,
    item_id: "s1",
    title: "Syllabus",
    source_url: COURSE_URL + "pages/syllabus/",
    blocks: null,
    text: "Meeting Times\nLectures: two sessions a week.",
  },
  missing: {
    status: "unavailable",
    reason: "The imported course has no syllabus page.",
    item_id: null,
    title: null,
    source_url: COURSE_URL,
    blocks: null,
    text: null,
  },
};

const browser = await chromium.launch();

async function open(variant) {
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  const dialogs = [];
  page.on("dialog", (d) => {
    dialogs.push(d.message());
    return d.dismiss();
  });
  const headers = {
    "access-control-allow-origin": "*",
    "access-control-allow-methods": "GET, POST, PATCH, OPTIONS",
    "access-control-allow-headers": "*",
  };
  const unexpected = [];
  await page.route("http://localhost:8000/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });
    let json;
    if (path === "/api/health")
      json = {
        status: "ok",
        app: { name: "Tutor", version: "t", environment: "t" },
        database: { status: "ok" },
        checked_at: new Date().toISOString(),
      };
    else if (path === "/api/ai/status") json = { ready: false, allow_external: false, tasks: {} };
    else if (path === "/api/courses/c")
      json = {
        id: "c",
        provider: "ocw",
        provider_course_uid: "u",
        course_number: "99.123",
        title: "Synthetic Systems",
        term: "Fall",
        year: "2025",
        level: "Undergraduate",
        instructors: ["Prof. Ada Example"],
        description: "An invented course description that is not the syllabus.",
        original_url: COURSE_URL,
        license_url: null,
        attribution_text: null,
        imported_at: "2026-12-01T00:00:00Z",
        updated_at: "2026-12-01T00:00:00Z",
        last_import: null,
        progress: {
          syllabus_total: 3,
          syllabus_completed: 1,
          assignments_total: 0,
          assignments_completed: 0,
          resources_total: 0,
          resources_downloaded: 0,
        },
        syllabus: pages,
        assignments: [],
        official_syllabus: variants[variant],
        specifications: variant === "missing" ? undefined : specifications,
      };
    else if (path === "/api/courses/c/resources") json = { resources: [] };
    else {
      unexpected.push(request.method() + " " + path);
      return route.fulfill({ status: 404, headers, json: { error: { code: "x", message: "x" } } });
    }
    await route.fulfill({ headers, json });
  });
  await page.goto(APP + "/courses/c?section=syllabus");
  await page.getByRole("heading", { name: "Course pages and your progress" }).waitFor();
  return { page, unexpected, dialogs };
}

async function layout(page, name) {
  for (const width of widths) {
    await page.setViewportSize({ width, height: 900 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth);
    assert.ok(overflow <= width, `${name} overflow at ${width}: ${overflow}`);
    console.log(name, width, "PASS");
  }
  await page.setViewportSize({ width: 1100, height: 900 });
}

try {
  // ---- the source syllabus, in order, with structure and a link to the original
  {
    const { page, unexpected, dialogs } = await open("structured");
    const article = page.getByRole("article", { name: "Syllabus from the source" });
    assert.deepEqual(await article.locator("h3, h4").allInnerTexts(), [
      "Meeting Times",
      "Prerequisites",
      "Grading",
    ]);
    assert.equal(await article.locator("h4").innerText(), "Prerequisites", "relative depth kept");
    assert.deepEqual(await article.locator("li").allInnerTexts(), [
      "Invented Algebra: comfort with symbols.",
      "Patience.",
    ]);
    assert.deepEqual(await article.getByRole("columnheader").allInnerTexts(), [
      "Activity",
      "Share",
    ]);
    assert.equal(await article.locator("tbody tr").count(), 2);
    const order = await article.innerText();
    assert.ok(order.indexOf("Meeting Times") < order.indexOf("Grading"));
    await article.getByText("<img src=x onerror=alert(1)> stays text").waitFor();
    assert.equal(await article.locator("img").count(), 0, "source text is never HTML");
    const link = article.getByRole("link", { name: "Open the original syllabus on OCW" });
    assert.equal(await link.getAttribute("href"), COURSE_URL + "pages/syllabus/");
    assert.equal(await article.getByText(/invented course description/).count(), 0);
    assert.equal(await article.getByText("flattened").count(), 0, "blocks win over text");

    // Progress and planning stay in their own panel.
    await page.getByRole("checkbox", { name: "Mark Syllabus done", checked: true }).waitFor();
    assert.equal(await page.getByLabel("Planned date for Syllabus").inputValue(), "2026-01-15");
    await page.getByRole("checkbox", { name: "Mark Calendar done" }).waitFor();
    await layout(page, "syllabus tab");

    // ---- specifications: Overview, keyboard-operable disclosure
    await page.goto(APP + "/courses/c?section=overview");
    const summary = page.locator("summary", { hasText: "Course specifications" });
    await summary.waitFor();
    assert.equal(await page.locator("details").getAttribute("open"), null, "starts closed");
    await summary.focus();
    await page.keyboard.press("Enter");
    const details = page.locator("details[open]");
    await details.getByText("Prof. Ada Example").waitFor();
    for (const text of [
      "99.923",
      "Fall 2025",
      "Engineering › Synthetic Systems",
      "Lecture Notes, Exams",
    ])
      await details.getByText(text).waitFor();
    await page.keyboard.press("Enter");
    assert.equal(await page.locator("details[open]").count(), 0, "closes from the keyboard");
    await layout(page, "overview");
    assert.deepEqual(unexpected, []);
    assert.deepEqual(dialogs, []);
    await page.close();
  }

  // ---- an older import: text without headings, with a way to restore them
  {
    const { page } = await open("legacy");
    const article = page.getByRole("article", { name: "Syllabus from the source" });
    await article.getByText("Lectures: two sessions a week.").waitFor();
    await article.getByText(/Refresh the course from the source to restore them/).waitFor();
    await page.close();
  }

  // ---- no syllabus: explained, linked, and nothing substituted
  {
    const { page } = await open("missing");
    await page
      .getByText(/The imported course has no syllabus page\. Nothing else is shown/)
      .waitFor();
    const link = page.getByRole("link", { name: "Look for it on the course site" });
    assert.equal(await link.getAttribute("href"), COURSE_URL);
    assert.equal(await page.getByRole("article", { name: "Syllabus from the source" }).count(), 0);
    await page.getByRole("checkbox", { name: "Mark Unit 1: Foundations done" }).waitFor();
    await page.goto(APP + "/courses/c?section=overview");
    await page.getByText("Course pages done").waitFor();
    assert.equal(await page.locator("summary", { hasText: "Course specifications" }).count(), 0);
    await page.close();
  }
  console.log("syllabus PASS");
} finally {
  await browser.close();
}
