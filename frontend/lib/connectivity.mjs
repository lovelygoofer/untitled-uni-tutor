/**
 * Connectivity awareness (#53). The app itself runs on this computer: courses,
 * files, progress and history come from the local backend (SQLite and the
 * FileStore) and work without internet. Only hosted AI, course import and refresh,
 * and external source links need a connection.
 */

export const OFFLINE_AI =
  "You are offline. This AI feature uses a hosted provider and needs an internet connection; it becomes available again when you reconnect. Your saved courses, files and history still work.";

export const OFFLINE_IMPORT =
  "You are offline. Importing or refreshing a course downloads from OpenCourseWare and needs an internet connection. Courses you already imported still work offline.";

/** The browser's view of connectivity; unknown counts as online. */
export function readOnline(nav) {
  return nav && typeof nav.onLine === "boolean" ? nav.onLine : true;
}

/** Calls `onChange` when the browser goes online or offline; returns an unsubscribe. */
export function subscribeConnectivity(target, onChange) {
  if (!target?.addEventListener) return () => {};
  target.addEventListener("online", onChange);
  target.addEventListener("offline", onChange);
  return () => {
    target.removeEventListener("online", onChange);
    target.removeEventListener("offline", onChange);
  };
}

export function connectivitySummary(online) {
  return online
    ? { label: "Online", detail: "Hosted AI and course import are available." }
    : {
        label: "Offline",
        detail:
          "Saved courses, files, progress and history still work. Hosted AI, course import and external links need internet.",
      };
}

/** The notice for an action that needs internet, or null when online. */
export function offlineNotice(online, notice = OFFLINE_IMPORT) {
  return online ? null : notice;
}
