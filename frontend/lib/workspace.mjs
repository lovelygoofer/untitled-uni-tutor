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

/** Separate current resources from those the source no longer lists (#60), in order. */
export function splitRemoved(resources) {
  return {
    current: resources.filter((r) => !r.removed_upstream),
    removed: resources.filter((r) => r.removed_upstream),
  };
}

/**
 * How a resource can be opened, and whether that works offline (#53).
 *
 * Only a file whose bytes the backend found in local storage (`local_file`) is
 * "available offline". Everything else needs an internet connection: an external
 * source, a file that was never downloaded, or a saved record whose bytes are gone.
 * `online` only changes the wording; the link stays visible either way.
 */
export function resourceAccess(resource, online = true) {
  const href = safeSourceUrl(resource.original_url);
  const reason = resource.download_error || resource.proposal_reason;
  const status = resource.download_status;
  const why = reason ? ": " + reason : "";
  const offline = online ? "" : " · unavailable while offline";
  if (status === "downloaded" && resource.file_id) {
    if (resource.local_file === false) {
      return {
        kind: "missing",
        href,
        availableOffline: false,
        label: resource.removed_upstream
          ? "Saved copy missing from this computer"
          : "Saved copy missing from this computer · needs internet to download again" + offline,
      };
    }
    return {
      kind: "local",
      href: null,
      availableOffline: resource.local_file === true,
      label: resource.local_file === true ? "Saved locally · available offline" : "Saved locally",
    };
  }
  if (status === "unavailable" || status === "failed" || status === "downloaded") {
    return {
      kind: "unavailable",
      href,
      availableOffline: false,
      label:
        (status === "unavailable" ? "Unavailable at source" : "Local file unavailable") +
        why +
        offline,
    };
  }
  if (!href)
    return {
      kind: "none",
      href: null,
      availableOffline: false,
      label: "No usable source URL" + why,
    };
  if (["discovered", "skipped", "selected", "downloading"].includes(status)) {
    return {
      kind: "not_downloaded",
      href,
      availableOffline: false,
      label: "Not downloaded · needs internet" + why + offline,
    };
  }
  return {
    kind: "external",
    href,
    availableOffline: false,
    label: "External source · needs internet" + why + offline,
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

/**
 * The course id in a `/courses/{id}` path, or null (#54). The placeholder `_` of
 * the static desktop build and the `/courses/import` page are not course ids.
 */
export function courseIdFromPath(pathname) {
  const match = /^\/courses\/([^/?#]+)\/?$/.exec(pathname ?? "");
  if (!match) return null;
  let id;
  try {
    id = decodeURIComponent(match[1]);
  } catch {
    return null;
  }
  return id === "_" || id === "import" ? null : id;
}
