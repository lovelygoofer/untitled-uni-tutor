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
export function formatDay(value: string | null | undefined): string;
export function formatDeadline(value: string | null): string;
export function recentWork<T extends { completion_status: Status; completed_at: string | null }>(
  rows: T[],
  limit?: number,
): T[];
export function filterAssignments(rows: Assignment[], course: string, status: string): Assignment[];
export function deadlineState(
  row: Pick<Assignment, "personal_deadline" | "completion_status">,
  now: number,
): "Closed" | "Unscheduled" | "Overdue" | "Upcoming";
export function scheduledAssignments<
  T extends Pick<Assignment, "personal_deadline" | "completion_status">,
>(rows: T[], now: number): T[];
export function groupByDeadline<
  T extends Pick<Assignment, "personal_deadline" | "completion_status">,
>(rows: T[], now: number): ["Overdue" | "Upcoming" | "Unscheduled" | "Closed", T[]][];
export function deadlinePatch(
  value: string,
): { clear_deadline: true } | { personal_deadline: string };
export function createDeadline(value: string): { personal_deadline?: string };
export function assignmentPath(id: string): string;
export function createPath(id: string): string;
export function canDelete(row: Assignment): boolean;

export function createMutationGate(): {
  isBusy(): boolean;
  run<T>(action: () => Promise<T>): Promise<{ started: true; value: T } | { started: false }>;
};
export function createRequestVersion(): {
  next(): number;
  invalidate(): void;
  isCurrent(token: number): boolean;
};
export function persistedEditValues(
  row: Pick<Assignment, "personal_deadline" | "completion_status">,
): { deadline: string; status: Status };
export function confirmDelete(row: Assignment, confirm: (message: string) => boolean): boolean;
