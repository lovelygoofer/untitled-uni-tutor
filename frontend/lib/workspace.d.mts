export interface CourseSummary {
  id: string;
  title: string;
  code?: string;
  edition?: string;
  sourceUrl?: string;
  /** Optional one-line summary, e.g. progress; not searched. */
  detail?: string;
}

export const sections: readonly { id: string; label: string; description: string }[];
export function courseHref(id: string): string | null;
export function safeSourceUrl(value: string): string | null;
export function filterCourses(courses: readonly CourseSummary[], query: string): CourseSummary[];
