export type Status = "not_started" | "in_progress" | "completed" | "skipped";
export type Kind = "problem_set" | "exam" | "project" | "other";

export interface Course {
  id: string;
  title: string;
  course_number: string | null;
}

export interface Assignment {
  id: string;
  course_id: string;
  title: string;
  kind: string;
  instructions: string | null;
  original_deadline: string | null;
  personal_deadline: string | null;
  completion_status: Status;
  needs_review: boolean;
  source: string;
  course?: Course;
}

export const statuses: Status[];
export const kinds: Kind[];
export function deadlineTime(value: string | null): number | null;
export function displayDeadline(value: string | null): string;
export function filterAssignments(rows: Assignment[], course: string, status: string): Assignment[];
export function deadlineState(row: Assignment, now: number): string;
export function deadlinePatch(
  value: string,
): { clear_deadline: true } | { personal_deadline: string };
export function createDeadline(value: string): { personal_deadline?: string };
export function assignmentPath(id: string): string;
export function createPath(id: string): string;
export function canDelete(row: Assignment): boolean;
