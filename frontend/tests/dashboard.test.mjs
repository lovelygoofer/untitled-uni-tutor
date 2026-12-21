import assert from "node:assert/strict";
import { test } from "node:test";
import { dashboardState, deadlineHref, deadlineTarget } from "../lib/dashboard.mjs";
import { resourceAccess, safeSourceUrl } from "../lib/workspace.mjs";

test("dashboard states distinguish loading, empty, ready and failure independently", () => {
  assert.equal(dashboardState(null, null), "loading");
  assert.equal(dashboardState([], null), "empty");
  assert.equal(dashboardState([{ id: "c" }], null), "ready");
  assert.equal(dashboardState(null, "offline"), "error");
  assert.equal(dashboardState([], "offline"), "error");
  assert.equal(dashboardState([{ id: "c" }], null), "ready");
});

test("missing and unsafe resource URLs are never clickable", () => {
  for (const original_url of [
    null,
    undefined,
    "",
    "#",
    "bad",
    "https:example.com",
    "javascript:alert(1)",
    "data:text/html,x",
    "file:///tmp/x",
    "https://u:p@example.com",
  ]) {
    assert.equal(safeSourceUrl(original_url), null);
    const access = resourceAccess({ original_url, download_status: "link_only" });
    assert.equal(access.href, null);
    assert.equal(access.kind, "none");
  }
});

test("saved files, unavailable source and link-only restrictions are distinct", () => {
  const original_url = "https://example.com/source";
  const local = resourceAccess({ original_url: null, download_status: "downloaded", file_id: "f" });
  assert.equal(local.kind, "local");
  const missing = resourceAccess({
    original_url,
    download_status: "unavailable",
    download_error: "HTTP 404",
  });
  assert.equal(missing.kind, "unavailable");
  assert.equal(missing.href, original_url);
  assert.match(missing.label, /Unavailable at source.*404/);
  for (const reason of ["restricted", "too large"]) {
    const link = resourceAccess({
      original_url,
      download_status: "link_only",
      download_error: reason,
    });
    assert.equal(link.kind, "external");
    assert.equal(link.href, original_url);
    assert.ok(link.label.includes(reason));
  }
  assert.equal(resourceAccess({ download_status: "downloaded" }).kind, "unavailable");
  assert.equal(resourceAccess({ download_status: "failed", file_id: "stale" }).kind, "unavailable");
});

test("deadline routes encode identifiers and missing targets are explicit", () => {
  const row = { id: "a?b", course_id: "c/d" };
  assert.equal(deadlineHref(row, [{ id: "c/d" }]), "/courses/c%2Fd?assignment=a%3Fb");
  assert.equal(deadlineHref(row, []), null);
  assert.equal(deadlineHref(row, null), "/courses/c%2Fd?assignment=a%3Fb");
  assert.equal(deadlineHref({ ...row, course_id: ".." }, null), null);
  assert.equal(deadlineTarget([row], row.id), "ready");
  assert.equal(deadlineTarget([], row.id), "missing");
  assert.equal(deadlineTarget([], null), "none");
});
