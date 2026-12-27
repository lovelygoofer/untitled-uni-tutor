export const recoverableStatuses = new Set([
  "failed",
  "cancelled",
  "interrupted",
  "completed_with_errors",
]);

export function visibleImportRuns(runs) {
  // All recent persisted runs remain discoverable, including terminal errors.
  return runs;
}

export function importAction(status) {
  if (status === "awaiting_selection") return "Choose downloads";
  if (recoverableStatuses.has(status)) return "View / retry";
  return "View details";
}

export function createRequestTracker() {
  let version = 0;
  return {
    begin() {
      return ++version;
    },
    invalidate() {
      version += 1;
    },
    isCurrent(token) {
      return token === version;
    },
  };
}

export function createActionLock() {
  let locked = false;
  return {
    isLocked() {
      return locked;
    },
    async run(action) {
      if (locked) return { started: false };
      locked = true;
      try {
        return { started: true, value: await action() };
      } finally {
        locked = false;
      }
    },
  };
}

export function searchResultsFor(query, resultQuery, results) {
  return query.trim() === resultQuery && results !== null ? results : null;
}

export function isNotFound(error) {
  return error != null && typeof error === "object" && error.status === 404;
}

/** Connection failures stay visible until a successful status response confirms recovery. */
export function createPollConnection() {
  let message = null;
  return {
    fail(reason) {
      message =
        "Connection to the importer was lost: " +
        reason +
        ". The displayed progress may be out of date.";
      return message;
    },
    recover() {
      message = null;
      return message;
    },
    message() {
      return message;
    },
  };
}

/**
 * Why a search result was found, in words (#49). A course number can match exactly, as
 * another department's number for the same course, or only as a related variant.
 */
export function matchLabel(edition, query) {
  const key = (value) =>
    String(value ?? "")
      .toLowerCase()
      .replace(/[^a-z0-9]/g, "");
  if (edition.match === "exact")
    return key(edition.course_number) === key(query)
      ? "Exact course number"
      : `Cross-listed: ${query.trim()} is another number for this course`;
  return (
    { related: "Related course", title: "Title match", url: "From the address you entered" }[
      edition.match
    ] ?? null
  );
}

/** Estimates are deliberately rounded and cover downloading, not processing or queue wait. */
export function etaLabel(seconds, queued = false) {
  if (typeof seconds !== "number" || !Number.isFinite(seconds) || seconds <= 0)
    return "Calculating estimate…";
  const duration =
    seconds < 60
      ? `${Math.max(5, Math.round(seconds / 5) * 5)} seconds`
      : `${Math.round(seconds / 60)} minute${Math.round(seconds / 60) === 1 ? "" : "s"}`;
  return queued ? `About ${duration} to download` : `About ${duration} of download work remaining`;
}

export function queueGroups(runs) {
  return {
    queued: runs
      .filter((r) => r.status === "queued" || r.status === "pending")
      .sort((a, b) => (a.progress.queue_order ?? 0) - (b.progress.queue_order ?? 0)),
    active: runs.filter((r) =>
      ["acquiring", "parsing", "downloading", "cancelling"].includes(r.status),
    ),
    history: runs.filter(
      (r) =>
        !["queued", "pending", "acquiring", "parsing", "downloading", "cancelling"].includes(
          r.status,
        ),
    ),
  };
}
