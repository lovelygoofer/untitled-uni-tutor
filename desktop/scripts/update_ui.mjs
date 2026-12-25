// Drives the update UI inside the installed app's own window (WebView2) over the
// Chrome DevTools Protocol, for desktop/scripts/windows_update_check.py.
//
//   node desktop/scripts/update_ui.mjs CDP_PORT BASE_URL ACTION [TEXT]
//
// Actions:
//   settings TEXT      open Settings; wait until the App updates panel shows TEXT
//   check TEXT         open Settings, click "Check for updates", wait for TEXT
//   no-banner          the update banner is not shown
//   banner TEXT        open the dashboard; wait for the update banner to show TEXT
//   install TEXT       click "Download and install" in the banner; wait for TEXT there
//   postpone           click "Later": the banner goes, Settings still offers the update
//   install-and-exit   click "Download and install" in Settings; the app closes for the installer
//   dismiss            click "Dismiss" on the result banner
//   screenshot FILE    save a screenshot of the app window
import { chromium } from "playwright";

const [port, base, action, text] = process.argv.slice(2);
const TIMEOUT = 90_000;

function fail(message) {
  console.error(`update ui FAIL ${action}: ${message}`);
  process.exit(1);
}

async function connect() {
  const deadline = Date.now() + 60_000;
  let lastError;
  while (Date.now() < deadline) {
    try {
      const browser = await chromium.connectOverCDP(`http://127.0.0.1:${port}`);
      for (const context of browser.contexts()) {
        for (const page of context.pages()) {
          if (page.url().startsWith(base)) return { browser, page };
        }
      }
      await browser.close();
      lastError = new Error("the app page is not open yet");
    } catch (error) {
      lastError = error;
    }
    await new Promise((resolve) => setTimeout(resolve, 1000));
  }
  fail(`could not reach the app window: ${lastError}`);
}

const { browser, page } = await connect();
const banner = page.getByRole("region", { name: "App update", exact: true });
const panel = page.locator("section", {
  has: page.getByRole("heading", { name: "App updates" }),
});

async function open(path) {
  const target = new URL(path, base).href;
  if (page.url() !== target) await page.goto(target);
}

async function waitFor(locator, wanted) {
  try {
    await locator
      .filter({ hasText: wanted })
      .first()
      .waitFor({ timeout: TIMEOUT });
  } catch {
    const shown =
      (await locator.allInnerTexts().catch(() => [])).join(" | ") ||
      "(nothing)";
    fail(`expected "${wanted}", saw: ${shown}`);
  }
}

try {
  switch (action) {
    case "settings":
      await open("/settings");
      await waitFor(panel, text);
      break;
    case "check":
      await open("/settings");
      await panel.getByRole("button", { name: "Check for updates" }).click();
      await waitFor(panel, text);
      break;
    case "no-banner":
      if (await banner.count())
        fail(`banner shown: ${await banner.innerText()}`);
      break;
    case "banner":
      await open("/");
      await waitFor(banner, text);
      break;
    case "install":
      await banner
        .getByRole("button", { name: "Download and install" })
        .click();
      await waitFor(banner, text);
      break;
    case "postpone":
      await banner.getByRole("button", { name: "Later" }).click();
      await banner.waitFor({ state: "detached", timeout: TIMEOUT });
      await open("/settings");
      await waitFor(panel, "available");
      break;
    case "install-and-exit":
      // From Settings: the banner stays hidden after "Later".
      await open("/settings");
      await panel.getByRole("button", { name: "Download and install" }).click();
      // The app closes for the installer; the connection drops.
      await page.waitForEvent("close", { timeout: 300_000 }).catch(() => {});
      break;
    case "dismiss":
      await banner.getByRole("button", { name: "Dismiss" }).click();
      await banner.waitFor({ state: "detached", timeout: TIMEOUT });
      break;
    case "screenshot":
      await page.screenshot({ path: text });
      break;
    default:
      fail("unknown action");
  }
  console.log(`update ui PASS ${action}${text ? ` (${text})` : ""}`);
} finally {
  await browser.close().catch(() => {});
}
