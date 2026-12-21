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

export type WritingState = { text: string; initialized: boolean; error: string | null };
export function initializeWriting(storage: () => Storage, assignmentId: string): WritingState;
export function writeEditor(
  storage: () => Storage,
  assignmentId: string,
  previous: WritingState,
  text: string,
): WritingState;
export function pollDelay(pending: boolean, busy: boolean, failed: boolean): number | null;
export function discardAndReload(
  id: string,
  discard: (id: string) => Promise<unknown>,
  reload: () => Promise<{ submissions: Submission[] }>,
): Promise<{ submissions: Submission[] }>;
