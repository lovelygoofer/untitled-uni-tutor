export const statuses = ["not_started", "in_progress", "completed", "skipped"];
export const kinds = ["problem_set", "exam", "project", "other"];

export function deadlineTime(value) {
  if (!value || !/(Z|[+-]\d{2}:\d{2})$/i.test(value)) return null;
  const time = Date.parse(value);
  return Number.isFinite(time) ? time : null;
}

export function displayDeadline(value) {
  const time = deadlineTime(value);
  return time === null ? (value ? "Invalid deadline" : "Not set") : new Date(time).toISOString();
}

const MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(" ");

/**
 * A calendar date (YYYY-MM-DD) in words, e.g. "4 Mar 2027". The month is a word so day
 * and month cannot be confused, and the text is the same in every locale and time zone.
 */
export function formatDay(value) {
  const [, year, month, day] = /^(\d{4})-(\d{2})-(\d{2})/.exec(value ?? "") ?? [];
  const name = MONTHS[Number(month) - 1];
  return name ? `${Number(day)} ${name} ${year}` : (value ?? "");
}

/** An instant for reading, always in UTC: "4 Mar 2027, 17:30 UTC" (#47). */
export function formatDeadline(value) {
  const iso = displayDeadline(value);
  return iso.endsWith("Z") ? `${formatDay(iso)}, ${iso.slice(11, 16)} UTC` : iso;
}

export function filterAssignments(rows, course, status) {
  return rows
    .filter(
      (row) =>
        (!course || row.course_id === course) && (!status || row.completion_status === status),
    )
    .sort(
      (a, b) =>
        (deadlineTime(a.personal_deadline) ?? Infinity) -
        (deadlineTime(b.personal_deadline) ?? Infinity),
    );
}

export function deadlineState(row, now) {
  if (["completed", "skipped"].includes(row.completion_status)) return "Closed";
  const time = deadlineTime(row.personal_deadline);
  if (time === null) return "Unscheduled";
  // Same boundary as the backend's deadline_status: due exactly now is overdue.
  return time <= now ? "Overdue" : "Upcoming";
}

/** Open work that has a personal deadline, earliest instant first (so overdue leads). */
export function scheduledAssignments(rows, now) {
  return rows
    .filter((row) => ["Overdue", "Upcoming"].includes(deadlineState(row, now)))
    .sort((a, b) => deadlineTime(a.personal_deadline) - deadlineTime(b.personal_deadline));
}

/**
 * Work to come back to: started first, then the most recently finished. Built only from
 * the status and completion time the backend records.
 */
export function recentWork(rows, limit = 5) {
  const started = rows.filter((row) => row.completion_status === "in_progress");
  const finished = rows
    .filter((row) => row.completion_status === "completed" && deadlineTime(row.completed_at))
    .sort((a, b) => deadlineTime(b.completed_at) - deadlineTime(a.completed_at));
  return [...started, ...finished].slice(0, limit);
}

/** Assignments by deadline state, in this order; empty groups are left out (#47). */
export function groupByDeadline(rows, now) {
  return ["Overdue", "Upcoming", "Unscheduled", "Closed"]
    .map((state) => [state, rows.filter((row) => deadlineState(row, now) === state)])
    .filter(([, items]) => items.length);
}

export function deadlinePatch(value) {
  if (!value) return { clear_deadline: true };
  const time = deadlineTime(value + "Z");
  if (time === null) throw new Error("Enter a valid UTC deadline.");
  return { personal_deadline: new Date(time).toISOString() };
}

export function createDeadline(value) {
  return value ? deadlinePatch(value) : {};
}

export function assignmentPath(id) {
  return "/api/assignments/" + encodeURIComponent(id);
}

export function createPath(id) {
  return "/api/courses/" + encodeURIComponent(id) + "/assignments";
}

export function canDelete(row) {
  return row.source === "user";
}

/** A synchronous admission gate: a second action never starts while one is pending. */
export function createMutationGate() {
  let busy = false;
  return {
    isBusy() {
      return busy;
    },
    async run(action) {
      if (busy) return { started: false };
      busy = true;
      try {
        return { started: true, value: await action() };
      } finally {
        busy = false;
      }
    },
  };
}

/** Invalidate old reads before applying a newer response or starting a write. */
export function createRequestVersion() {
  let version = 0;
  return {
    next() {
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

/** Input values always derive from the last server-confirmed assignment. */
export function persistedEditValues(row) {
  const value = displayDeadline(row.personal_deadline);
  return {
    deadline: value.endsWith("Z") ? value.slice(0, 16) : "",
    status: row.completion_status,
  };
}

/** The confirmation step is only reachable for records created by the user. */
export function confirmDelete(row, confirm) {
  return (
    canDelete(row) &&
    confirm(
      "Delete this personal assignment and all its drafts and submitted attempts? This cannot be undone.",
    )
  );
}
