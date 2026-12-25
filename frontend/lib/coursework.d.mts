import type { Assignment, CourseWorkspace, patchAssignment } from "./api/courses";

export function updateCoursework<K extends "assignments" | "syllabus">(
  courseId: string,
  collection: K,
  update: (rows: CourseWorkspace[K]) => CourseWorkspace[K],
): (course: CourseWorkspace | null) => CourseWorkspace | null;
export function replaceRecord<T extends { id: string }>(saved: T): (rows: T[]) => T[];
export function deadlineEdit(
  iso: string | null,
  draft: string | null,
): { persisted: string; value: string; dirty: boolean };
export function saveDeadline(
  draft: string,
  patch: (body: Parameters<typeof patchAssignment>[1]) => Promise<Assignment>,
  reset: () => void,
): Promise<Assignment>;
export function plannedDatePatch(
  value: string,
): { clear_scheduled_date: true } | { personal_scheduled_date: string };
export function submittedAssignment(
  assignment: Assignment,
  loadCourse: (id: string) => Promise<CourseWorkspace>,
): Promise<Assignment>;
