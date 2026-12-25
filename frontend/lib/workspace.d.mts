export interface CourseSummary {
  id: string;
  title: string;
  code?: string;
  edition?: string;
  sourceUrl?: string;
  /** Optional one-line summary, e.g. progress; not searched. */
  detail?: string;
  /** Counts for progress bars; not searched. */
  progress?: import("./api/courses").CourseProgress;
}

export const sections: readonly { id: string; label: string; description: string }[];
export function courseHref(id: string): string | null;
export function safeSourceUrl(value: string | null | undefined): string | null;
export function filterCourses(courses: readonly CourseSummary[], query: string): CourseSummary[];

export function splitRemoved<T extends { removed_upstream?: boolean }>(
  resources: readonly T[],
): { current: T[]; removed: T[] };
export function resourceAccess(
  resource: import("./api/courses").Resource,
  online?: boolean,
): {
  kind: "local" | "missing" | "not_downloaded" | "external" | "unavailable" | "none";
  href: string | null;
  availableOffline: boolean;
  label: string;
};

export function assignmentWorkspaceHref(courseId: string, assignmentId: string): string | null;
export function workspaceSection(section: string | null, assignmentId: string | null): string;
export function resourceCategory(resource: import("./api/courses").Resource): string;
export function courseIdFromPath(pathname: string | null | undefined): string | null;
