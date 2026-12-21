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
  const date = iso && new Date(iso);
  const persisted = date
    ? new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
    : "";
  return { persisted, value: draft ?? persisted, dirty: draft !== null && draft !== persisted };
}

export async function saveDeadline(draft, patch, reset) {
  const saved = await patch(
    draft ? { personal_deadline: new Date(draft).toISOString() } : { clear_deadline: true },
  );
  reset();
  return saved;
}

export async function submittedAssignment(assignment, loadCourse) {
  const course = await loadCourse(assignment.course_id);
  const saved = course.assignments.find((row) => row.id === assignment.id);
  if (!saved) throw new Error("Assignment no longer available.");
  return saved;
}
