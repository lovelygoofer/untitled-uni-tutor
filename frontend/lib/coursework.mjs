import { deadlinePatch, displayDeadline } from "./assignments.mjs";

// React calls these updaters with the latest workspace, even for out-of-order responses.
export function updateCoursework(courseId, collection, update) {
  return (course) => {
    if (course?.id !== courseId) return course;
    const rows = update(course[collection]);
    // Match the API progress query without removing historical syllabus rows.
    const active = collection === "syllabus" ? rows.filter((row) => !row.removed_upstream) : rows;
    return {
      ...course,
      [collection]: rows,
      progress: {
        ...course.progress,
        [collection + "_total"]: active.length,
        [collection + "_completed"]: active.filter((row) => row.completion_status === "completed")
          .length,
      },
    };
  };
}

export function replaceRecord(saved) {
  return (rows) => rows.map((row) => (row.id === saved.id ? saved : row));
}

export function deadlineEdit(iso, draft) {
  const value = displayDeadline(iso);
  const persisted = value.endsWith("Z") ? value.slice(0, 16) : "";
  return { persisted, value: draft ?? persisted, dirty: draft !== null && draft !== persisted };
}

export async function saveDeadline(draft, patch, reset) {
  const saved = await patch(deadlinePatch(draft));
  reset();
  return saved;
}

export async function submittedAssignment(assignment, loadCourse) {
  const course = await loadCourse(assignment.course_id);
  const saved = course.assignments.find((row) => row.id === assignment.id);
  if (!saved) throw new Error("Assignment no longer available.");
  return saved;
}

/**
 * A planned date is a calendar date, not an instant: it stays the text YYYY-MM-DD and
 * never goes through Date, so no time zone can move it to another day (#47).
 */
export function plannedDatePatch(value) {
  if (!value) return { clear_scheduled_date: true };
  // Date inputs report years such as 0002 while a year is still being typed.
  if (!/^[12]\d{3}-\d{2}-\d{2}$/.test(value)) throw new Error("Enter a date with a 4-digit year.");
  return { personal_scheduled_date: value };
}
