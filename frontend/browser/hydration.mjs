// Hydration regression check for #82. Run against the Next.js DEV server: only
// development React reports attribute mismatches ("A tree hydrated but some
// attributes of the server rendered HTML didn't match the client properties").
//
// 1. Self-test: an attribute written into <body> before hydration, as some browser
//    extensions do, must be reported. This proves the check can see the warning.
// 2. Every main route is hard-reloaded in a clean profile, in more than one
//    locale and time zone and with the browser offline. Any hydration message or
//    console error fails the run. The backend is a small synthetic fixture.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const APP = process.env.APP_URL ?? "http://localhost:3001";
const HYDRATION = /hydrat|didn't match|did not match/i;
const IGNORED = /Download the React DevTools|\[HMR\]|\[Fast Refresh\]/;
const course = {
  id: "c",
  provider: "ocw",
  provider_course_uid: "u",
  course_number: "99.123",
  title: "Synthetic Systems",
  term: "Fall",
  year: "2025",
  level: "Undergraduate",
  instructors: ["Prof. Ada Example"],
  description: "An invented course.",
  original_url: "https://ocw.mit.edu/courses/x/",
  license_url: null,
  attribution_text: null,
  imported_at: "2026-12-01T00:00:00Z",
  updated_at: "2026-12-01T00:00:00Z",
  last_import: null,
  progress: {
    syllabus_total: 1,
    syllabus_completed: 0,
    assignments_total: 1,
    assignments_completed: 0,
    resources_total: 0,
    resources_downloaded: 0,
  },
};
const assignment = {
  id: "a",
  course_id: "c",
  course_title: "Synthetic Systems",
  syllabus_item_id: null,
  title: "Problem set 1",
  kind: "problem_set",
  instructions: "Define a feedback loop.",
  sequence_number: 1,
  original_deadline: null,
  personal_deadline: "2027-01-15T17:00:00Z",
  deadline_status: "upcoming",
  problem_resource_id: null,
  solution_resource_id: null,
  pairing_source: null,
  needs_review: false,
  completion_status: "not_started",
  completed_at: null,
  source: "user",
};
const routes = [
  "/",
  "/courses",
  "/courses/c",
  "/courses/c?section=syllabus",
  "/courses/c?section=assignments",
  "/courses/c?section=resources",
  "/courses/import",
  "/assignments",
  "/progress",
  "/settings",
];

function reply(path) {
  if (path === "/api/health")
    return {
      status: "ok",
      app: { name: "Tutor", version: "t", environment: "t" },
      database: { status: "ok" },
      checked_at: "2026-12-24T00:00:00Z",
    };
  if (path === "/api/ai/status") return { ready: false, allow_external: false, tasks: {} };
  if (path === "/api/courses") return { courses: [course] };
  if (path === "/api/imports") return { imports: [] };
  if (path === "/api/assignments") return { assignments: [assignment] };
  if (path === "/api/courses/c")
    return {
      ...course,
      syllabus: [
        {
          id: "s1",
          parent_id: null,
          title: "Syllabus",
          item_type: "syllabus",
          description: null,
          body_text: "Weekly problem sets.",
          sequence_number: 1,
          source_url: null,
          original_deadline: null,
          personal_scheduled_date: null,
          completion_status: "not_started",
          removed_upstream: false,
        },
      ],
      assignments: [assignment],
    };
  if (path === "/api/courses/c/resources") return { resources: [] };
  if (/\/submissions$/.test(path)) return { submissions: [] };
  return null;
}

const browser = await chromium.launch();

async function visit(contextOptions, { offline = false, inject = null } = {}) {
  const context = await browser.newContext(contextOptions);
  if (offline)
    await context.addInitScript(() =>
      Object.defineProperty(Navigator.prototype, "onLine", { get: () => false }),
    );
  if (inject) await context.addInitScript(inject);
  await context.route("http://localhost:8000/**", (route) => {
    const request = route.request();
    const headers = {
      "access-control-allow-origin": "*",
      "access-control-allow-methods": "GET, POST, PATCH, OPTIONS",
      "access-control-allow-headers": "*",
    };
    if (request.method() === "OPTIONS") return route.fulfill({ status: 204, headers });
    const json = reply(new URL(request.url()).pathname);
    if (!json) return route.fulfill({ status: 404, headers, json: { error: { code: "x" } } });
    return route.fulfill({ headers, json });
  });
  return context;
}

async function messagesFor(context, path) {
  const page = await context.newPage();
  const messages = [];
  page.on("console", (m) => {
    const text = m.text();
    if (IGNORED.test(text)) return;
    if (HYDRATION.test(text) || m.type() === "error") messages.push(m.type() + ": " + text);
  });
  page.on("pageerror", (e) => messages.push("pageerror: " + e.message));
  await page.goto(APP + path, { waitUntil: "networkidle" });
  await page.reload({ waitUntil: "networkidle" }); // a hard refresh, as in the report
  await page.waitForTimeout(500);
  await page.close();
  return messages;
}

try {
  // ---- 1. the check can see the warning
  const extension = await visit(
    {},
    {
      inject: () =>
        new MutationObserver((_, observer) => {
          if (!document.body) return;
          document.body.setAttribute("cz-shortcut-listen", "true");
          observer.disconnect();
        }).observe(document, { childList: true, subtree: true }),
    },
  );
  const seen = await messagesFor(extension, "/");
  await extension.close();
  assert.ok(
    seen.some((m) => /attributes of the server rendered HTML didn't match/.test(m)),
    "self-test: an attribute added before hydration must be reported",
  );
  console.log("hydration self-test PASS");

  // ---- 2. the app itself hydrates cleanly
  const profiles = [
    ["default", {}, {}],
    ["de-DE Asia/Tokyo", { locale: "de-DE", timezoneId: "Asia/Tokyo" }, {}],
    ["en-US America/Los_Angeles", { locale: "en-US", timezoneId: "America/Los_Angeles" }, {}],
    ["offline", {}, { offline: true }],
  ];
  const failures = [];
  for (const [name, options, flags] of profiles) {
    const context = await visit(options, flags);
    for (const path of routes) {
      const messages = await messagesFor(context, path);
      if (messages.length) failures.push(`[${name}] ${path}\n  ${messages.join("\n  ")}`);
    }
    await context.close();
    console.log("hydration", name, "PASS");
  }
  assert.deepEqual(failures, [], failures.join("\n"));
  console.log("hydration PASS");
} finally {
  await browser.close();
}
