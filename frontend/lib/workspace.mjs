/** Presentation model only. No network routes or persistence are defined here. */
export const sections = [
  { id: "overview", label: "Overview", description: "Course identity, edition and study summary." },
  { id: "syllabus", label: "Syllabus", description: "Official syllabus and source sequence." },
  { id: "lectures", label: "Lectures", description: "Original lectures and associated materials." },
  { id: "readings", label: "Readings", description: "Required and recommended reading materials." },
  { id: "assignments", label: "Assignments", description: "Coursework and personal deadlines." },
  {
    id: "resources",
    label: "Resources",
    description: "Source links, download status and licensing.",
  },
];

export function courseHref(id) {
  if (!id || id === "." || id === "..") return null;
  return "/courses/" + encodeURIComponent(id);
}

export function safeSourceUrl(value) {
  try {
    const url = new URL(value);
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password
      ? url.href
      : null;
  } catch {
    return null;
  }
}

export function filterCourses(courses, query) {
  const needle = query.trim().toLowerCase();
  return courses.filter((course) =>
    [course.title, course.code, course.edition].some((value) =>
      (value ?? "").toLowerCase().includes(needle),
    ),
  );
}
