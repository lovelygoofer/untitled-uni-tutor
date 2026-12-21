export function dashboardState(rows, error) {
  if (error !== null) return "error";
  if (rows === null) return "loading";
  return rows.length ? "ready" : "empty";
}

export function deadlineHref(assignment, courses) {
  const id = assignment.course_id;
  if (!id || id === "." || id === ".." || !assignment.id) return null;
  if (courses && !courses.some((course) => course.id === id)) return null;
  return "/courses/" + encodeURIComponent(id) + "?assignment=" + encodeURIComponent(assignment.id);
}

export function deadlineTarget(assignments, id) {
  return id ? (assignments.some((row) => row.id === id) ? "ready" : "missing") : "none";
}
