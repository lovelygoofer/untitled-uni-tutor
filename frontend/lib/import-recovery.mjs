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
