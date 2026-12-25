/**
 * App updates in the desktop app. The desktop shell checks for, verifies and installs
 * updates; this module only turns its status into what the page shows. In a browser
 * (no desktop shell) there is nothing to show.
 *
 * Status fields (from desktop/src-tauri/src/updater.rs): state (`disabled`, `idle`,
 * `checking`, `upToDate`, `available`, `downloading`, `installing`, `error`),
 * currentVersion, availableVersion, notes, published, downloaded, total, error
 * ({stage, message, background}), lastChecked, postponed, outcome ({kind, from, to}).
 */

export const COMMANDS = Object.freeze({
  status: "update_status",
  check: "check_for_updates",
  install: "install_update",
  postpone: "postpone_update",
  dismissOutcome: "dismiss_update_outcome",
});

const BUSY = new Set(["checking", "downloading", "installing"]);

/** The desktop shell's command bridge, or null in a browser. */
export function desktopInvoke(win) {
  const invoke = win?.__TAURI__?.core?.invoke;
  return typeof invoke === "function" ? invoke : null;
}

export function isBusy(status) {
  return Boolean(status && BUSY.has(status.state));
}

/**
 * How often to ask the shell for its status: every second while something is
 * happening, every few seconds until the first automatic check has run, then each minute.
 */
export function pollInterval(status) {
  if (isBusy(status)) return 1000;
  if (!status || status.state === "idle") return 5000;
  return 60000;
}

function megabytes(bytes) {
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

/** Download progress as text and, when the size is known, a whole percentage. */
export function progress(status) {
  const downloaded = status?.downloaded ?? 0;
  const total = status?.total ?? null;
  if (!total) {
    return {
      percent: null,
      label: downloaded ? `${megabytes(downloaded)} downloaded` : "Starting download…",
    };
  }
  const percent = Math.min(100, Math.floor((downloaded / total) * 100));
  return { percent, label: `${megabytes(downloaded)} of ${megabytes(total)} (${percent}%)` };
}

/**
 * The app-wide banner, or null. It appears only for something the user should know
 * about: a new version they haven't postponed, an update in progress, a problem with an
 * update they started, or the result of an update after the restart. Automatic checks
 * that fail never show a banner.
 */
export function bannerFor(status) {
  if (!status || status.state === "disabled") return null;
  const { currentVersion, availableVersion, outcome, error } = status;
  if (status.state === "downloading") {
    return {
      tone: "info",
      title: `Downloading version ${availableVersion}`,
      body: progress(status).label,
      progress: progress(status).percent,
      actions: [],
    };
  }
  if (status.state === "installing") {
    return {
      tone: "info",
      title: `Installing version ${availableVersion}`,
      body: "The app will close and reopen in a moment. Your courses and work stay where they are.",
      progress: null,
      actions: [],
    };
  }
  if (error && !error.background && status.state === "available") {
    return {
      tone: "error",
      title: error.stage === "verify" ? "Update not installed" : "The update didn't finish",
      body: error.message,
      progress: null,
      actions: ["install", "postpone"],
    };
  }
  if (status.state === "available" && !status.postponed) {
    return {
      tone: "info",
      title: "An update is available",
      body: `Version ${availableVersion} is ready to install. You have version ${currentVersion}. Installing closes and reopens the app; your courses and work stay where they are.`,
      progress: null,
      actions: ["install", "postpone"],
    };
  }
  if (outcome?.kind === "updated") {
    return {
      tone: "success",
      title: `Updated to version ${outcome.to}`,
      body: "Your courses and work were kept.",
      progress: null,
      actions: ["dismiss"],
    };
  }
  if (outcome?.kind === "notInstalled") {
    return {
      tone: "error",
      title: `Version ${outcome.to} was not installed`,
      body: `You are still on version ${currentVersion}, and your data is unchanged. You can try again from Settings.`,
      progress: null,
      actions: ["dismiss"],
    };
  }
  return null;
}

function formatChecked(lastChecked, now) {
  if (!lastChecked) return null;
  const minutes = Math.round((now - lastChecked * 1000) / 60000);
  if (minutes < 1) return "Checked just now.";
  if (minutes < 60) return `Checked ${minutes} minute${minutes === 1 ? "" : "s"} ago.`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `Checked ${hours} hour${hours === 1 ? "" : "s"} ago.`;
  return `Checked ${Math.round(hours / 24)} days ago.`;
}

/** The Settings panel: always shows the version and a way to check. */
export function settingsFor(status, now = Date.now()) {
  if (!status) {
    return {
      tone: "neutral",
      label: "Checking…",
      detail: null,
      canCheck: false,
      canInstall: false,
    };
  }
  const checked = formatChecked(status.lastChecked, now);
  const base = { canCheck: !isBusy(status), canInstall: false, problem: false };
  switch (status.state) {
    case "disabled":
      return {
        ...base,
        canCheck: false,
        tone: "neutral",
        label: "Not available",
        detail:
          "This copy of the app was built without update checks (for example, a development build).",
      };
    case "checking":
      return { ...base, tone: "neutral", label: "Checking…", detail: null };
    case "upToDate":
      return { ...base, tone: "ok", label: "Up to date", detail: checked };
    case "available": {
      const failed = Boolean(status.error && !status.error.background);
      return {
        ...base,
        canInstall: true,
        problem: failed,
        tone: "warning",
        label: `Version ${status.availableVersion} available`,
        detail: failed ? status.error.message : checked,
      };
    }
    case "downloading":
      return { ...base, tone: "neutral", label: "Downloading…", detail: progress(status).label };
    case "installing":
      return {
        ...base,
        tone: "neutral",
        label: "Installing…",
        detail: "The app will close and reopen.",
      };
    case "error":
      return {
        ...base,
        problem: true,
        tone: "warning",
        label: "Couldn't check",
        detail:
          status.error?.message ??
          "Couldn't reach the update service. You can keep using the app as normal.",
      };
    default:
      return {
        ...base,
        tone: "neutral",
        label: "Not checked yet",
        detail: "The app checks automatically shortly after it starts.",
      };
  }
}
