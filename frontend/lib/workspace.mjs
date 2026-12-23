/** Presentation model only. No network routes or persistence are defined here. */
export const sections = [
  { id: "overview", label: "Overview", description: "Course identity, edition and study summary." },
  { id: "syllabus", label: "Syllabus", description: "Official syllabus and source sequence." },
  { id: "lectures", label: "Lectures", description: "Original lectures and associated materials." },
  { id: "readings", label: "Readings", description: "Required and recommended reading materials." },
  { id: "assignments", label: "Assignments", description: "Coursework and personal deadlines." },
  {
    id: "questions",
    label: "Ask",
    description: "Questions answered from this course's materials, with citations.",
  },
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
  if (typeof value !== "string" || !/^https?:\/\//i.test(value)) return null;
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

export function resourceAccess(resource) {
  if (resource.download_status === "downloaded" && resource.file_id) {
    return { kind: "local", href: null, label: "Saved locally" };
  }
  const href = safeSourceUrl(resource.original_url);
  const reason = resource.download_error || resource.proposal_reason;
  const status = resource.download_status;
  if (status === "unavailable" || status === "failed" || status === "downloaded") {
    return {
      kind: "unavailable",
      href,
      label:
        (status === "unavailable" ? "Unavailable at source" : "Local file unavailable") +
        (reason ? ": " + reason : ""),
    };
  }
  if (!href)
    return {
      kind: "none",
      href: null,
      label: "No usable source URL" + (reason ? ": " + reason : ""),
    };
  return {
    kind: "external",
    href,
    label: "External source · not saved locally" + (reason ? ": " + reason : ""),
  };
}

export function assignmentWorkspaceHref(courseId, assignmentId) {
  const href = courseHref(courseId);
  return href && assignmentId ? href + "?assignment=" + encodeURIComponent(assignmentId) : null;
}

export function workspaceSection(section, assignmentId) {
  return sections.some((item) => item.id === section)
    ? section
    : assignmentId
      ? "assignments"
      : "overview";
}

export function resourceCategory(resource) {
  if (["captions", "transcript"].includes(resource.category)) return resource.category;
  const urls = [resource.source_file_url, resource.original_url];
  if (
    resource.expected_mime_type === "text/vtt" ||
    urls.some((url) => typeof url === "string" && /\.(vtt|srt)(?:[?#]|$)/i.test(url))
  )
    return "captions";
  return resource.category;
}
