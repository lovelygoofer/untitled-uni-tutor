// Browser regression for import search, lecture counts and uploads (#49). The backend
// is a deterministic, stateful fixture with a small configured upload limit.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const APP = "http://localhost:3000";
const edition = (id, course_number, match, extra = []) => ({
  provider: "ocw",
  provider_course_uid: id,
  course_number,
  title: "Edition " + id,
  term: "Fall",
  year: "2025",
  level: null,
  instructors: [],
  resource_types: [],
  download_available: true,
  source_url: `https://ocw.mit.edu/courses/${id}/`,
  match,
  extra_course_numbers: extra,
  description: null,
  license_url: null,
  note: null,
});
const resource = (id, title, category) => ({
  id,
  title,
  kind: "file",
  category,
  original_url: `https://ocw.mit.edu/courses/x/resources/${id}/`,
  external_urls: {},
  download_status: "link_only",
  rights_class: "open_license",
  license_name: "CC",
  syllabus_item_id: null,
  removed_upstream: false,
});
const failed = {
  id: "bad",
  sequence: 1,
  original_filename: "scan.pdf",
  size_bytes: 10,
  detected_kind: "pdf",
  extraction_status: "failed",
  extraction_error: { code: "encrypted", message: "The PDF is password-protected." },
  extraction_retryable: false,
  extraction_id: null,
  created_at: "2026-12-24T00:00:00Z",
};
const course = {
  id: "c",
  provider: "ocw",
  title: "Synthetic Systems",
  course_number: "99.123",
  term: "Fall",
  year: "2025",
  instructors: [],
  description: null,
  original_url: "https://ocw.mit.edu/courses/x/",
  attribution_text: null,
  last_import: null,
  progress: {
    syllabus_total: 0,
    syllabus_completed: 0,
    assignments_total: 1,
    assignments_completed: 0,
    resources_total: 4,
    resources_downloaded: 0,
  },
  syllabus: [],
  assignments: [
    {
      id: "a",
      course_id: "c",
      title: "Problem set 1",
      kind: "problem_set",
      source: "user",
      instructions: null,
      original_deadline: null,
      personal_deadline: null,
      completion_status: "not_started",
      needs_review: false,
    },
  ],
};

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
  const unexpected = [];
  let searches = 0;
  let limitsAvailable = true;
  const uploads = [];
  const draft = {
    id: "d",
    assignment_id: "a",
    attempt_number: 1,
    status: "draft",
    notes: null,
    submitted_at: null,
    created_at: "2026-12-24T00:00:00Z",
    files: [failed],
  };
  await page.route("http://localhost:8000/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const headers = {
      "access-control-allow-origin": "*",
      "access-control-allow-methods": "*",
      "access-control-allow-headers": "*",
    };
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });
    let json = {
      "/api/health": {
        status: "ok",
        app: { name: "Tutor", version: "t", environment: "t" },
        database: { status: "ok" },
        checked_at: "2026-12-24T00:00:00Z",
      },
      "/api/ai/status": { ready: false, allow_external: false, tasks: {} },
      "/api/courses": { courses: [course] },
      "/api/imports": { imports: [] },
      "/api/courses/c": course,
      "/api/courses/c/resources": {
        resources: [
          resource("n1", "Notes 1", "lecture_notes"),
          resource("v1", "Video 1", "lecture_video"),
          resource("v2", "Video 2", "lecture_video"),
          resource("cap", "Captions 1", "captions"),
        ],
      },
      "/api/assignments": { assignments: course.assignments },
      "/api/assignments/a/submissions": { submissions: [draft] },
      "/api/assignments/a/accepted-evaluation": { evaluation: null },
      "/api/submissions/limits": limitsAvailable && {
        max_file_bytes: 1024,
        max_file_size_text: "1 KiB",
        max_files_per_submission: 3,
      },
    }[path];
    if (path === "/api/providers/ocw/search") {
      searches += 1;
      json = {
        candidates: [
          edition("one", "18.062J", "exact", ["6.042J"]),
          edition("two", "6.042J", "exact", ["18.062J"]),
          edition("three", "18.062SC", "related"),
        ],
      };
    } else if (request.method() === "POST" && path === "/api/submissions/d/files") {
      const body = request.postDataJSON();
      uploads.push(body.filename);
      json = {
        ...failed,
        id: "f" + uploads.length,
        original_filename: body.filename,
        extraction_status: "succeeded",
        extraction_error: null,
      };
      draft.files = [...draft.files, json];
    }
    if (!json) {
      if (path !== "/api/submissions/limits") unexpected.push(request.method() + " " + path);
      return route.fulfill({ status: 404, headers, json: { error: { code: "x", message: "x" } } });
    }
    return route.fulfill({ headers, json });
  });

  // ---- search results say how they matched
  await page.goto(APP + "/courses/import");
  await page.getByRole("textbox", { name: /Course number/ }).fill("18.062J");
  await page.keyboard.press("Enter");
  const result = (id) => page.locator("li").filter({ hasText: "Edition " + id });
  await result("one").getByText("Exact course number · also listed as 6.042J").waitFor();
  await result("two").getByText("Cross-listed: 18.062J is another number").waitFor();
  await result("three").getByText("Related course", { exact: true }).waitFor();

  // ---- they survive leaving the importer and coming back, without a new search
  await page.getByRole("link", { name: "Assignments", exact: true }).first().click();
  await page.waitForURL(/\/assignments/);
  await page.getByRole("heading", { name: "Problem set 1" }).waitFor();
  await page.goBack();
  await result("three").waitFor();
  assert.equal(searches, 1);
  // Another query never shows the earlier results.
  await page.getByRole("textbox", { name: /Course number/ }).fill("18.0");
  await result("three").waitFor({ state: "detached" });

  // ---- lectures: the total is not mistaken for the number of notes
  await page.goto(APP + "/courses/c?section=lectures");
  await page
    .getByText("Lecture materials: 3 in total (Lecture notes 1, Lecture videos 2).")
    .waitFor();
  await page.goto(APP + "/courses/c?section=resources");
  await page.getByRole("heading", { name: "Captions (1)" }).waitFor();

  // ---- uploads: the configured limit is shown and checked before anything is sent
  const open = async () => {
    await page.goto(APP + "/courses/c?section=assignments");
    await page.getByRole("button", { name: "Submissions and evaluation" }).click();
    await page.getByText("Attempt 1 (draft)").waitFor();
  };
  const choose = (...files) =>
    page.locator('input[type="file"]').setInputFiles(
      files.map(([name, size]) => ({
        name,
        mimeType: "text/plain",
        buffer: Buffer.alloc(size, "x"),
      })),
    );
  await open();
  await page.getByText("Up to 1 KiB per file and 3 files per attempt.").waitFor();
  await choose(["fits.txt", 1024], ["big.txt", 1025]);
  await page.getByRole("alert").filter({ hasText: "Too large to upload: big.txt" }).waitFor();
  assert.deepEqual(uploads, [], "nothing is sent when one file is too large");
  await choose(["a.txt", 1], ["b.txt", 1], ["c.txt", 1]);
  await page.getByRole("alert").filter({ hasText: "can hold 3 files and has 1" }).waitFor();
  await choose(["fits.txt", 1024]);
  await page.getByText("fits.txt", { exact: true }).waitFor();
  assert.deepEqual(uploads, ["fits.txt"]);
  assert.equal(await page.getByText("Submission action failed").count(), 0);

  // ---- a text extraction problem is explained apart from the upload
  const row = page.locator("li").filter({ hasText: "scan.pdf" }).last();
  await row.getByText("The file is saved.").waitFor();
  await row.getByText("The PDF is password-protected.").waitFor();
  assert.equal(await row.getByRole("button", { name: /Retry extraction/ }).count(), 0);

  // ---- without the limits the backend still decides
  limitsAvailable = false;
  await open();
  await page.getByText(/Upload limits could not be loaded/).waitFor();
  await choose(["c.txt", 2000]);
  await page.getByText("c.txt", { exact: true }).waitFor();

  assert.deepEqual(unexpected, []);
  console.log("coursework PASS");
} finally {
  await browser.close();
}
