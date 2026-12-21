import type { Assignment, Course } from "./api/courses";
export function dashboardState(
  rows: readonly unknown[] | null,
  error: string | null,
): "error" | "loading" | "ready" | "empty";
export function deadlineHref(assignment: Assignment, courses: Course[] | null): string | null;
export function deadlineTarget(
  assignments: Assignment[],
  id: string | null,
): "ready" | "missing" | "none";
