import type { Submission } from "./api/courses";

export function canSubmitAttempt(draft: Submission | null, typed: string): boolean;
export function writingKey(assignmentId: string): string;
export function readWriting(storage: Storage, assignmentId: string): string;
export function saveWriting(storage: Storage, assignmentId: string, text: string): void;
export function submitLoadedAttempt(
  draft: Submission,
  typed: string,
  submit: (id: string) => Promise<Submission>,
  refresh: () => Promise<void>,
): Promise<Submission>;
