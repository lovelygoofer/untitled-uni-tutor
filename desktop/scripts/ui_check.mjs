// Frontend-to-bundled-backend check for the installed desktop app (#54).
// node ui_check.mjs BASE_URL COURSE_ID — marks the synthetic course page done in the
// real UI served by the installed backend, then reloads and expects it kept.
import assert from "node:assert/strict";
import { chromium } from "playwright";

const [base, courseId] = process.argv.slice(2);
const browser = await chromium.launch();
const page = await browser.newPage();
const errors = [];
page.on("console", (m) => m.type() === "error" && errors.push(m.text()));
page.on("pageerror", (e) => errors.push(String(e)));
const failed = [];
page.on(
  "response",
  (r) => r.status() >= 400 && failed.push(`${r.status()} ${r.url()}`),
);
try {
  await page.goto(`${base}/courses`, { waitUntil: "networkidle" });
  await page
    .getByRole("link", { name: /Synthetic Desktop Course/ })
    .first()
    .click();
  await page.waitForURL(new RegExp(`/courses/${courseId}`));
  await page.goto(`${base}/courses/${courseId}?section=syllabus`, {
    waitUntil: "networkidle",
  });
  const box = page.getByRole("checkbox", {
    name: "Mark Desktop Persistence Check done",
  });
  // A controlled checkbox: it turns on once the backend has saved the change.
  await box.click();
  await page
    .getByRole("checkbox", {
      name: "Mark Desktop Persistence Check done",
      checked: true,
    })
    .waitFor();
  await page.reload({ waitUntil: "networkidle" });
  assert.equal(
    await box.isChecked(),
    true,
    "the change is kept after a reload",
  );
  assert.deepEqual(failed, [], "every request succeeds");
  assert.deepEqual(errors, []);
  console.log("ui check PASS");
} finally {
  await browser.close();
}
