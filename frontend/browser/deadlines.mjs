// Browser regression for personal deadlines (#47). Deadlines are entered and shown in
// UTC on every page, whatever the browser's time zone, and their labels follow the
// clock while a page stays open. The backend is a deterministic, stateful fixture and
// the browser clock is fixed, so nothing depends on when or where this runs.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const APP = process.env.APP_URL ?? "http://localhost:3000";
const NOW = "2026-12-24T12:00:00Z";
// [browser zone, UTC offset at NOW, local times this zone skips or repeats]
const zones = [
  ["UTC", 0, ["2027-03-14T02:30"]],
  ["America/New_York", 300, ["2027-03-14T02:30", "2027-11-07T01:30"]],
  ["Asia/Kolkata", -330, ["2027-01-01T00:15"]],
  ["Pacific/Auckland", -780, ["2027-09-26T02:30", "2027-04-04T02:30"]],
];

const row = (id, title, personal_deadline, completion_status = "not_started") => ({
  id,
  course_id: "c",
  syllabus_item_id: null,
  title,
  kind: "problem_set",
  instructions: null,
  sequence_number: 1,
  original_deadline: null,
  personal_deadline,
  problem_resource_id: null,
  solution_resource_id: null,
  pairing_source: null,
  needs_review: false,
  completion_status,
  completed_at: null,
  source: "user",
});

const browser = await chromium.launch();

async function open(timezoneId) {
  const context = await browser.newContext({ timezoneId });
  await context.clock.install({ time: new Date(NOW) });
  const page = await context.newPage();
  const state = {
    rows: [
      row("later", "Later work", "2026-12-24T20:00:00+00:00"),
      // 18:00Z: before "Later work" as an instant, after it as text.
      row("sooner", "Sooner work", "2026-12-25T01:00:00+07:00"),
      row("soon", "Due soon", "2026-12-24T12:01:00+00:00"),
      row("past", "Past work", "2026-12-20T04:45:00+00:00"),
      row("none", "No date", null),
      row("done", "Done work", "2026-12-01T00:00:00+00:00", "completed"),
      row("skip", "Skipped work", "2026-12-01T00:00:00+00:00", "skipped"),
    ],
    item: {
      id: "s",
      parent_id: null,
      title: "Week 1",
      item_type: "page",
      source_url: null,
      personal_scheduled_date: null,
      completion_status: "not_started",
      removed_upstream: false,
    },
    failWrites: false,
    writes: [],
    reads: 0,
    unexpected: [],
  };
  const course = () => ({
    id: "c",
    provider: "ocw",
    title: "Synthetic Systems",
    course_number: "99.123",
    term: "Fall",
    year: "2026",
    level: null,
    instructors: [],
    description: null,
    original_url: "https://ocw.mit.edu/courses/x/",
    attribution_text: null,
    last_import: null,
    progress: {
      syllabus_total: 0,
      syllabus_completed: 0,
      assignments_total: state.rows.length,
      assignments_completed: 1,
      resources_total: 0,
      resources_downloaded: 0,
    },
    syllabus: [state.item],
    assignments: state.rows,
  });
  await page.route("http://localhost:8000/**", async (route) => {
    const request = route.request();
    const method = request.method();
    const path = new URL(request.url()).pathname;
    const headers = {
      "access-control-allow-origin": "*",
      "access-control-allow-methods": "GET, POST, PATCH, OPTIONS",
      "access-control-allow-headers": "*",
    };
    if (method === "OPTIONS") return route.fulfill({ status: 204, headers });
    let json = null;
    const target = state.rows.find((r) => path === "/api/assignments/" + r.id);
    if (method === "PATCH" && state.failWrites)
      return route.fulfill({ status: 500, headers, json: { error: { code: "x", message: "x" } } });
    if (method === "PATCH" && path === "/api/syllabus-items/s") {
      const body = request.postDataJSON();
      state.writes.push(body);
      state.item = { ...state.item, personal_scheduled_date: body.personal_scheduled_date ?? null };
      json = state.item;
    } else if (method === "PATCH" && target) {
      const { clear_deadline, ...body } = request.postDataJSON();
      state.writes.push(request.postDataJSON());
      Object.assign(target, body, clear_deadline ? { personal_deadline: null } : {});
      json = target;
    } else if (method === "POST" && path === "/api/courses/c/assignments") {
      const body = request.postDataJSON();
      state.writes.push(body);
      json = row("new", body.title, body.personal_deadline ?? null);
      state.rows = [...state.rows, json];
    } else if (method === "GET") {
      if (path === "/api/assignments") state.reads += 1;
      json = {
        "/api/health": {
          status: "ok",
          app: { name: "Tutor", version: "t", environment: "t" },
          database: { status: "ok" },
          checked_at: NOW,
        },
        "/api/ai/status": { ready: false, allow_external: false, tasks: {} },
        "/api/courses": { courses: [course()] },
        "/api/imports": { imports: [] },
        "/api/assignments": { assignments: state.rows },
        "/api/courses/c": course(),
        "/api/courses/c/resources": { resources: [] },
      }[path];
    }
    if (!json) {
      state.unexpected.push(method + " " + path);
      return route.fulfill({ status: 404, headers, json: { error: { code: "x" } } });
    }
    return route.fulfill({ headers, json });
  });
  return { context, page, state };
}

const panel = (page) => page.locator("section").filter({ hasText: "Personal deadlines" }).last();
/** "2027-03-14T02:30" as the pages write the day: "14 Mar 2027". */
const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const words = (iso) =>
  `${Number(iso.slice(8, 10))} ${months[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;
const compact = (text) => text.replace(/\s+/g, " ").trim();
/** Rows of a "Personal deadlines" panel as "title | state · time". */
async function listed(page, first) {
  await panel(page).getByText(first, { exact: true }).waitFor();
  return panel(page)
    .locator("li")
    .evaluateAll((items) =>
      items.map(
        (li) =>
          (li.querySelector("a") ?? li.firstElementChild).textContent.trim() +
          " | " +
          li.lastElementChild.textContent.replace(/\s+/g, " ").trim(),
      ),
    );
}

try {
  for (const [zone, offset, times] of zones) {
    const { context, page: p, state } = await open(zone);
    const scheduled = (soon) => [
      "Past work | Overdue · 20 Dec 2026, 04:45 UTC",
      `Due soon | ${soon} · 24 Dec 2026, 12:01 UTC`,
      "Sooner work | Upcoming · 24 Dec 2026, 18:00 UTC",
      "Later work | Upcoming · 24 Dec 2026, 20:00 UTC",
    ];

    // ---- dashboard: overdue first, then by instant; closed and undated work left out
    await p.goto(APP + "/");
    assert.equal(await p.evaluate(() => new Date().getTimezoneOffset()), offset, zone);
    assert.deepEqual(await listed(p, "Past work"), scheduled("Upcoming"), zone + " dashboard");

    // ---- the label changes when the deadline passes, with no reload or request
    const reads = state.reads;
    await p.clock.fastForward(90_000);
    await panel(p)
      .getByText(/^Overdue · 24 Dec 2026, 12:01 UTC$/)
      .waitFor();
    assert.deepEqual(await listed(p, "Past work"), scheduled("Overdue"), zone + " after a while");
    assert.equal(state.reads, reads, "labels update without fetching");

    // ---- the course overview and the board show the same state and time
    await p.goto(APP + "/courses/c?section=overview");
    assert.deepEqual(await listed(p, "Past work"), scheduled("Overdue"), zone + " overview");
    await p.goto(APP + "/assignments");
    const card = (title) =>
      p.locator("li").filter({ has: p.getByRole("heading", { name: title, exact: true }) });
    await card("Past work").waitFor();
    for (const entry of scheduled("Overdue")) {
      const [title, rest] = entry.split(" | ");
      const [label, time] = rest.split(" · ");
      const text = compact(await card(title).innerText());
      assert.ok(text.includes(`Personal deadline: ${time} · ${label}`), zone + " board " + title);
    }
    assert.match(compact(await card("Done work").innerText()), /1 Dec 2026, 00:00 UTC · Closed/);
    assert.match(compact(await card("Skipped work").innerText()), /1 Dec 2026, 00:00 UTC · Closed/);
    assert.match(compact(await card("No date").innerText()), /Not set · Unscheduled/);

    // ---- the board keeps overdue, upcoming, undated and closed work apart
    const grouped = async () => {
      const result = {};
      for (const state of ["Overdue", "Upcoming", "Unscheduled", "Closed"])
        result[state] = await p
          .getByRole("region", { name: state + " assignments" })
          .getByRole("heading", { level: 4 })
          .allInnerTexts();
      return result;
    };
    assert.deepEqual(await grouped(), {
      Overdue: ["Past work", "Due soon"],
      Upcoming: ["Sooner work", "Later work"],
      Unscheduled: ["No date"],
      Closed: ["Done work", "Skipped work"],
    });

    // ---- a failed save keeps what was typed, and Revert restores the saved value
    const edited = card("Later work").getByLabel("Personal deadline (UTC; blank clears)");
    state.failWrites = true;
    await edited.fill("2027-02-01T09:00");
    await card("Later work").getByRole("button", { name: "Save changes" }).click();
    await p.getByText(/Change not confirmed/).waitFor();
    assert.equal(await edited.inputValue(), "2027-02-01T09:00");
    await card("Later work").getByRole("button", { name: "Revert" }).click();
    assert.equal(await edited.inputValue(), "2026-12-24T20:00");
    state.failWrites = false;

    // ---- an open board follows the clock too, without losing an unsaved edit
    await edited.fill("2027-02-01T09:00");
    await p.clock.fastForward("08:00:00");
    await card("Later work")
      .getByText(/20:00 UTC · Overdue/)
      .waitFor();
    assert.ok((await grouped()).Overdue.includes("Later work"));
    assert.equal(await edited.inputValue(), "2027-02-01T09:00", "the edit moved with its card");
    await card("Later work").getByRole("button", { name: "Revert" }).click();

    // ---- editing in the course workspace: the typed time is UTC, never shifted
    await p.goto(APP + "/courses/c?section=assignments");
    const item = p.locator("li").filter({ hasText: "No date" }).last();
    for (const time of times) {
      await item.locator('input[type="datetime-local"]').fill(time);
      await item.getByRole("button", { name: "Save / retry" }).click();
      await item.getByText(`Saved: ${words(time)}, ${time.slice(11)} UTC`).waitFor();
      assert.equal(await item.locator('input[type="datetime-local"]').inputValue(), time);
      assert.deepEqual(state.writes.at(-1), { personal_deadline: time + ":00.000Z" }, zone);
    }
    await item.getByText("Upcoming", { exact: true }).waitFor();
    const last = times.at(-1);
    await p.goto(APP + "/");
    assert.ok(
      (await listed(p, "Past work")).includes(
        `No date | Upcoming · ${words(last)}, ${last.slice(11)} UTC`,
      ),
      zone + " dashboard shows the edit",
    );

    // ---- the board edits the same value, and clearing removes it everywhere
    await p.goto(APP + "/assignments");
    const field = card("No date").getByLabel("Personal deadline (UTC; blank clears)");
    assert.equal(await field.inputValue(), last);
    await field.fill("");
    await card("No date").getByRole("button", { name: "Save changes" }).click();
    await card("No date")
      .getByText(/Not set · Unscheduled/)
      .waitFor();
    assert.equal(state.writes.at(-1).clear_deadline, true);
    await p.goto(APP + "/courses/c?section=assignments");
    await item.getByText("Saved: Not set").waitFor();
    // Clearing from the workspace works as well.
    const past = p.locator("li").filter({ hasText: "Past work" }).last();
    await past.locator('input[type="datetime-local"]').fill("");
    await past.getByRole("button", { name: "Save / retry" }).click();
    await past.getByText("Saved: Not set").waitFor();
    assert.deepEqual(state.writes.at(-1), { clear_deadline: true });

    // ---- a planned date is a calendar date: typed by keyboard, saved once, never moved
    await p.goto(APP + "/courses/c?section=syllabus");
    const planned = p.getByLabel("Planned date for Week 1", { exact: true });
    const before = state.writes.length;
    for (const [keys, date] of [
      ["01012027", "2027-01-01"],
      ["12312027", "2027-12-31"],
    ]) {
      await planned.focus();
      await p.keyboard.type(keys, { delay: 20 });
      assert.equal(await planned.inputValue(), date, zone);
      await p.keyboard.press("Enter");
      await p.getByText(`Planned: ${words(date)}`).waitFor();
      assert.deepEqual(state.writes.at(-1), { personal_scheduled_date: date }, zone);
    }
    assert.equal(state.writes.length, before + 2, "nothing is saved while typing");
    await p.reload();
    await p.getByText("Planned: 31 Dec 2027").waitFor();
    assert.equal(await planned.inputValue(), "2027-12-31");
    await planned.fill("");
    await p.getByRole("button", { name: "Revert planned date for Week 1" }).click();
    assert.equal(await planned.inputValue(), "2027-12-31");
    await planned.fill("");
    await p.getByRole("button", { name: "Save planned date for Week 1" }).click();
    await p.getByText("Planned: not set").waitFor();
    assert.deepEqual(state.writes.at(-1), { clear_scheduled_date: true });
    await p.goto(APP + "/courses/c?section=assignments");

    // ---- a new assignment's deadline is UTC as well
    await p.getByLabel("New assignment").fill("New work");
    await p.getByLabel("Deadline (UTC)", { exact: true }).fill(times[0]);
    await p.getByRole("button", { name: "Add", exact: true }).click();
    await p.locator("li").filter({ hasText: "New work" }).last().waitFor();
    assert.deepEqual(
      state.writes.at(-1),
      { title: "New work", personal_deadline: times[0] + ":00.000Z" },
      zone + " create",
    );
    await p.goto(APP + "/");
    const final = await listed(p, "New work");
    assert.ok(
      final.includes(`New work | Upcoming · ${words(times[0])}, ${times[0].slice(11)} UTC`),
    );
    assert.ok(!final.some((r) => /No date|Past work/.test(r)), "cleared deadlines are gone");

    assert.deepEqual(state.unexpected, []);
    await context.close();
    console.log("deadlines", zone, "PASS");
  }
  console.log("deadlines PASS");
} finally {
  await browser.close();
}
