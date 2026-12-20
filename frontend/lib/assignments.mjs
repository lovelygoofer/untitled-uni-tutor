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
  return time < now ? "Overdue" : "Upcoming";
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
